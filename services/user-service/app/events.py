"""Publishing events to RabbitMQ (see docs/EVENTS.md).

publish() only puts the event in an in-memory queue and returns at once, so a
request never waits for RabbitMQ. One background thread owns the connection
(pika connections are not thread-safe) and sends the events in order. If
RabbitMQ is down, the thread keeps retrying the oldest event, with a growing
pause, until it is back.

Call publish() only after db.commit(): an event must never announce a change
that was rolled back.

Delivery is "at most once": events still in the queue are lost if the
container stops (we wait up to EVENTS_SHUTDOWN_TIMEOUT seconds to send them).
A transactional outbox table would fix that; it is not needed for now.

Without RABBITMQ_HOST, events are disabled: publish() does nothing, so the
service can run without RabbitMQ.
"""
import json
import logging
import queue
import threading
import time
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pika
from pika.exceptions import AMQPError
from prometheus_client import Counter, Gauge

from app.config import settings

log = logging.getLogger(__name__)

EVENTS_PUBLISHED = Counter(
    "user_events_published_total", "Events confirmed by RabbitMQ.", ["event"]
)
EVENTS_DROPPED = Counter(
    "user_events_dropped_total",
    "Events that were never sent (queue full, or the service stopped first).",
    ["reason"],
)
PUBLISH_ERRORS = Counter(
    "user_events_publish_errors_total", "Failed attempts to send an event (it is retried)."
)
# Create every label value at 0 up front, so graphs show 0 instead of "No data"
# until the first event of a kind (or the first lost event) happens.
for _event in ("user_created", "family_created", "family_joined", "family_left", "user_deleted"):
    EVENTS_PUBLISHED.labels(_event)
for _reason in ("queue_full", "shutdown"):
    EVENTS_DROPPED.labels(_reason)

QUEUE_SIZE = 10_000
MAX_RETRY_PAUSE = 30  # seconds
SHUTDOWN_TIMEOUT = 5  # seconds to send what is left in the queue


def _json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value.quantize(Decimal("0.01")))
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"{type(value).__name__} is not JSON serializable")


class EventPublisher:
    def __init__(self) -> None:
        self._queue: queue.Queue[dict] = queue.Queue(maxsize=QUEUE_SIZE)
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        self._connection: pika.BlockingConnection | None = None
        self._channel = None
        Gauge(
            "user_events_queue_size", "Events waiting to be sent to RabbitMQ."
        ).set_function(self._queue.qsize)

    @property
    def enabled(self) -> bool:
        return settings.rabbitmq_host is not None

    # --- called from the app -------------------------------------------------

    def start(self) -> None:
        if not self.enabled:
            log.warning("RABBITMQ_HOST is not set: events are disabled")
            return
        self._thread = threading.Thread(target=self._run, name="event-publisher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stopping.set()
        self._thread.join(SHUTDOWN_TIMEOUT + 1)
        left = self._queue.qsize()
        if left:
            EVENTS_DROPPED.labels("shutdown").inc(left)
            log.error("%d event(s) were not sent before shutdown", left)

    def publish(self, event: str, data: dict[str, Any]) -> None:
        if not self.enabled:
            return
        message = {
            "event": event,
            "event_id": uuid.uuid4(),
            "occurred_at": datetime.now(UTC),
            "data": data,
        }
        try:
            self._queue.put_nowait(message)
        except queue.Full:
            EVENTS_DROPPED.labels("queue_full").inc()
            log.error("Event queue is full, %s dropped", event)

    # --- the background thread -----------------------------------------------

    def _run(self) -> None:
        pause = 1
        message: dict | None = None
        deadline: float | None = None
        while True:
            if self._stopping.is_set():
                # Keep sending what is left, but only for SHUTDOWN_TIMEOUT seconds.
                deadline = deadline or (time.monotonic() + SHUTDOWN_TIMEOUT)
                if (message is None and self._queue.empty()) or time.monotonic() > deadline:
                    break
            if message is None:
                try:
                    message = self._queue.get(timeout=1)
                except queue.Empty:
                    self._keep_alive()
                    continue
            try:
                self._send(message)
                message, pause = None, 1
            except (AMQPError, OSError) as exc:
                PUBLISH_ERRORS.inc()
                log.warning("Cannot send %s to RabbitMQ (%r), retrying in %ds",
                            message["event"], exc, pause)
                self._disconnect()
                # Once stopping, the event is already set and wait() returns at
                # once, so sleep briefly instead to avoid a busy loop.
                if self._stopping.wait(pause):
                    time.sleep(0.5)
                pause = min(pause * 2, MAX_RETRY_PAUSE)
        if message is not None:
            EVENTS_DROPPED.labels("shutdown").inc()
        self._disconnect()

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
        self._channel = self._connection.channel()
        self._channel.exchange_declare(
            settings.events_exchange, exchange_type="topic", durable=True
        )
        # With confirms, basic_publish raises if RabbitMQ did not accept the message.
        self._channel.confirm_delivery()
        log.info("Connected to RabbitMQ at %s", settings.rabbitmq_host)

    def _send(self, message: dict) -> None:
        if self._channel is None or self._channel.is_closed:
            self._connect()
        self._channel.basic_publish(
            exchange=settings.events_exchange,
            routing_key=message["event"],
            body=json.dumps(message, default=_json_default).encode(),
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=pika.DeliveryMode.Persistent,
                message_id=str(message["event_id"]),
                type=message["event"],
            ),
        )
        EVENTS_PUBLISHED.labels(message["event"]).inc()

    def _keep_alive(self) -> None:
        """While idle, answer RabbitMQ's heartbeats so it doesn't drop the connection."""
        if self._connection is None or self._connection.is_closed:
            return
        try:
            self._connection.process_data_events(time_limit=0)
        except (AMQPError, OSError):
            self._disconnect()

    def _disconnect(self) -> None:
        try:
            if self._connection is not None and self._connection.is_open:
                self._connection.close()
        except (AMQPError, OSError):
            pass
        self._connection = self._channel = None


publisher = EventPublisher()
publish = publisher.publish
