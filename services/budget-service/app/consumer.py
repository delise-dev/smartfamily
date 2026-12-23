"""Receiving events from other services through RabbitMQ (see docs/EVENTS.md).

budget-service has its own durable queue, `budget-service.events`, bound to the shared
`smartfamily.events` exchange for the events in HANDLERS. Durable means events sent
while this service is down wait in RabbitMQ and are handled when it starts again.

One background thread owns the connection (pika connections are not thread-safe;
the publisher in app/events.py has its own) and handles one message at a time:

- handled            -> ack: RabbitMQ forgets the message
- unknown event      -> ack: nothing to do
- broken message     -> reject: RabbitMQ moves it to `budget-service.dead`, for a
                        developer to look at, instead of retrying it forever
- database is down   -> no ack, disconnect, wait, reconnect: RabbitMQ delivers it again
- unexpected error   -> reject, logged with the traceback

A message is acknowledged only after the database change is committed, so a crash
in the middle means it is delivered again ("at least once"). Every handler must
therefore be safe to run twice for the same event.

Without RABBITMQ_HOST the consumer is disabled, like the publisher.
"""
import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pika
from pika.exceptions import AMQPError
from prometheus_client import Counter, Gauge
from pydantic import AwareDatetime, BaseModel, ValidationError
from sqlalchemy.exc import InterfaceError, OperationalError

from app.config import settings
from app.database import SessionLocal
from app.services.families import delete_family_budgets, record_departure

log = logging.getLogger(__name__)

QUEUE = "budget-service.events"
DEAD_QUEUE = "budget-service.dead"
MAX_RETRY_PAUSE = 30  # seconds


# --- Handlers -----------------------------------------------------------------

class Envelope(BaseModel):
    """The common shape of every event (see docs/EVENTS.md)."""

    event: str
    occurred_at: AwareDatetime  # with a timezone; user-service sends UTC
    data: dict[str, Any]


class FamilyLeft(BaseModel):
    """`family_left` from user-service: a member left or was removed."""

    family_id: UUID
    user_id: UUID
    family_deleted: bool  # true if it was the last member: the family no longer exists


def on_family_left(data: dict[str, Any], occurred_at: datetime) -> None:
    event = FamilyLeft.model_validate(data)
    with SessionLocal() as db:
        # Tokens issued before this moment stop working for this family (app/auth.py).
        record_departure(db, event.user_id, event.family_id, occurred_at)
        deleted = 0
        if event.family_deleted:  # the last member left: nobody can use its budgets again
            deleted = delete_family_budgets(db, event.family_id, event.user_id)
        db.commit()  # one transaction: both changes, or neither (then the event is retried)
    log.info("Member %s left family %s%s", event.user_id, event.family_id,
             f"; family deleted, removed {deleted} budget(s)" if event.family_deleted else "")


# Event name (= routing key) -> handler(data, occurred_at). The queue is bound to exactly these keys.
HANDLERS: dict[str, Callable[[dict[str, Any], datetime], None]] = {
    "family_left": on_family_left,
}

# Outcomes of handle_message(), also the `result` label of the metric.
OK, IGNORED, INVALID, RETRY, FAILED = "ok", "ignored", "invalid", "retry", "failed"

EVENTS_CONSUMED = Counter(
    "budget_events_consumed_total",
    "Events received from RabbitMQ, by result (ok, ignored, invalid, retry, failed).",
    ["event", "result"],
)
CONSUMER_CONNECTED = Gauge(
    "budget_events_consumer_connected", "1 while the consumer is connected to RabbitMQ."
)
for _event in HANDLERS:
    for _result in (OK, INVALID, RETRY, FAILED):
        EVENTS_CONSUMED.labels(_event, _result)


def handle_message(event: str, body: bytes) -> str:
    """Runs the handler for one message and says what to do with it (one of the outcomes)."""
    handler = HANDLERS.get(event)
    if handler is None:
        return IGNORED
    try:
        envelope = Envelope.model_validate_json(body)
        handler(envelope.data, envelope.occurred_at.astimezone(UTC))
    except (ValueError, KeyError, TypeError, ValidationError) as exc:  # bad JSON or bad fields
        log.error("Invalid %s message, moved to %s: %s", event, DEAD_QUEUE, exc)
        return INVALID
    except (OperationalError, InterfaceError) as exc:  # the database is unreachable
        log.warning("Database unavailable while handling %s, will retry: %s", event, exc)
        return RETRY
    except Exception:
        log.exception("Failed to handle %s, moved to %s", event, DEAD_QUEUE)
        return FAILED
    return OK


# --- The background thread ----------------------------------------------------

class _RetryLater(Exception):
    pass


class EventConsumer:
    def __init__(self) -> None:
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        self._connection: pika.BlockingConnection | None = None
        self._channel = None

    @property
    def enabled(self) -> bool:
        return settings.rabbitmq_host is not None

    def start(self) -> None:
        if not self.enabled:
            log.warning("RABBITMQ_HOST is not set: the event consumer is disabled")
            return
        self._thread = threading.Thread(target=self._run, name="event-consumer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stopping.set()
        self._thread.join(5)  # the consume loop wakes up every second to check

    def _run(self) -> None:
        pause = 1
        while not self._stopping.is_set():
            try:
                self._connect()
                pause = 1
                self._consume()
            except _RetryLater:
                pass  # already logged; reconnecting makes RabbitMQ deliver the message again
            except (AMQPError, OSError) as exc:
                log.warning("RabbitMQ consumer disconnected (%r), reconnecting in %ds", exc, pause)
            finally:
                self._disconnect()
            if self._stopping.wait(pause):
                break
            pause = min(pause * 2, MAX_RETRY_PAUSE)

    def _connect(self) -> None:
        params = pika.ConnectionParameters(
            host=settings.rabbitmq_host,
            port=settings.rabbitmq_port,
            credentials=pika.PlainCredentials(settings.rabbitmq_user, settings.rabbitmq_password),
            heartbeat=30,
            socket_timeout=5,
            blocked_connection_timeout=10,
            connection_attempts=1,
        )
        self._connection = pika.BlockingConnection(params)
        channel = self._connection.channel()
        channel.exchange_declare(settings.events_exchange, exchange_type="topic", durable=True)
        # Rejected messages go through the default exchange ("") to the dead-letter queue.
        channel.queue_declare(DEAD_QUEUE, durable=True)
        channel.queue_declare(QUEUE, durable=True, arguments={
            "x-dead-letter-exchange": "",
            "x-dead-letter-routing-key": DEAD_QUEUE,
        })
        for event in HANDLERS:
            channel.queue_bind(QUEUE, settings.events_exchange, routing_key=event)
        channel.basic_qos(prefetch_count=1)  # one message at a time, in order
        self._channel = channel
        CONSUMER_CONNECTED.set(1)
        log.info("Consuming %s from RabbitMQ queue %s", ", ".join(HANDLERS), QUEUE)

    def _consume(self) -> None:
        # inactivity_timeout: yields (None, None, None) every second, so stop() is noticed
        # and RabbitMQ heartbeats are answered while there are no messages.
        for method, _, body in self._channel.consume(QUEUE, inactivity_timeout=1):
            if self._stopping.is_set():
                return
            if method is None:
                continue
            event = method.routing_key
            outcome = handle_message(event, body)
            if event in HANDLERS:
                EVENTS_CONSUMED.labels(event, outcome).inc()
            if outcome in (OK, IGNORED):
                self._channel.basic_ack(method.delivery_tag)
            elif outcome == RETRY:
                raise _RetryLater
            else:
                self._channel.basic_reject(method.delivery_tag, requeue=False)

    def _disconnect(self) -> None:
        CONSUMER_CONNECTED.set(0)
        try:
            if self._connection is not None and self._connection.is_open:
                self._connection.close()  # unacknowledged messages go back to the queue
        except (AMQPError, OSError):
            pass
        self._connection = self._channel = None


consumer = EventConsumer()
