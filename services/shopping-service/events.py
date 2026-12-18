import json
import logging
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import pika
from pika.exceptions import AMQPError

from metrics import EVENTS_FAILED, EVENTS_PUBLISHED

log = logging.getLogger(__name__)


def _json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value.quantize(Decimal("0.01")))
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    raise TypeError(f"{type(value).__name__} is not JSON serializable")


def publish_event(event: str, data: dict[str, Any]) -> None:
    """Публикует событие в общий topic-exchange RabbitMQ в формате проекта."""
    host = os.getenv("RABBITMQ_HOST")
    if not host:
        log.warning("RABBITMQ_HOST is not set, skipping event '%s'", event)
        return

    port = int(os.getenv("RABBITMQ_PORT", "5672"))
    user = os.getenv("RABBITMQ_USER", "guest")
    password = os.getenv("RABBITMQ_PASSWORD", "guest")
    exchange = os.getenv("EVENTS_EXCHANGE", "smartfamily.events")

    message = {
        "event": event,
        "event_id": uuid.uuid4(),
        "occurred_at": datetime.now(timezone.utc),
        "data": data,
    }

    connection = None
    try:
        params = pika.ConnectionParameters(
            host=host,
            port=port,
            credentials=pika.PlainCredentials(user, password),
            socket_timeout=5,
            connection_attempts=2,
            retry_delay=1,
        )
        connection = pika.BlockingConnection(params)
        channel = connection.channel()
        channel.exchange_declare(
            exchange=exchange,
            exchange_type="topic",
            durable=True,
        )
        channel.basic_publish(
            exchange=exchange,
            routing_key=event,
            body=json.dumps(message, default=_json_default).encode("utf-8"),
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=pika.DeliveryMode.Persistent,
                message_id=str(message["event_id"]),
                type=event,
            ),
        )
        EVENTS_PUBLISHED.labels(event=event).inc()
        log.info("Published event '%s' (id=%s)", event, message["event_id"])
    except (AMQPError, OSError) as exc:
        EVENTS_FAILED.labels(event=event).inc()
        log.error("Failed to publish event '%s': %s", event, exc)
    finally:
        if connection and connection.is_open:
            connection.close()