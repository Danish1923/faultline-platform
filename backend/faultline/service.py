import os
import math
import re
from statistics import median
from functools import lru_cache
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from .db import Session, Event, Incident, Audit, uid

SENSITIVE = re.compile(r"password|passwd|secret|authorization|api.?key|access.?token|cookie", re.I)
BEARER = re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]+", re.I)


def sanitize(value, depth=0):
    if depth > 8:
        return "[truncated]"
    if isinstance(value, dict):
        return {str(k)[:200]: "[redacted]" if SENSITIVE.search(str(k)) else sanitize(v, depth + 1)
                for k, v in list(value.items())[:100]}
    if isinstance(value, list):
        return [sanitize(v, depth + 1) for v in value[:100]]
    if isinstance(value, str):
        return BEARER.sub("Bearer [redacted]", value)[:10000]
    return value


def audit(db, actor, action, target):
    db.add(Audit(actor=actor, action=action, target=target))


def process_event(payload):
    with Session() as db:
        event_id = payload.get("id") or uid()
        if db.get(Event, event_id):
            return event_id
        event = Event(id=event_id, service=payload["service"][:120],
                      kind=payload["kind"][:24], severity=payload["severity"][:16],
                      message=sanitize(payload["message"])[:2000], trace_id=payload.get("trace_id", "")[:64],
                      data=sanitize(payload.get("data", {})))
        anomaly = None
        if event.kind == "metric":
            value = event.data.get("value")
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
                threshold = event.data.get("threshold")
                if isinstance(threshold, (int, float)) and value > threshold:
                    anomaly = f"Metric {event.message} exceeded threshold {threshold}"
                else:
                    history = db.scalars(select(Event).where(Event.service == event.service,
                        Event.kind == "metric", Event.message == event.message)
                        .order_by(Event.created.desc()).limit(30)).all()
                    values = [e.data.get("value") for e in history]
                    values = [v for v in values if isinstance(v, (int, float))
                              and not isinstance(v, bool) and math.isfinite(v)]
                    if len(values) >= 10:
                        center = median(values)
                        deviation = median(abs(v - center) for v in values)
                        if value > center + max(6 * deviation, abs(center) * .25, 1):
                            anomaly = f"Metric {event.message} exceeded its recent baseline"
        db.add(event)
        try:
            db.flush()
            if event.severity in ("error", "critical") and event.kind != "deployment":
                db.add(Incident(service=event.service, title=event.message[:250],
                                severity=event.severity, event_id=event.id))
            elif anomaly:
                db.add(Incident(service=event.service, title=anomaly[:250],
                                severity="warning", event_id=event.id))
            db.commit()
        except IntegrityError:
            db.rollback()
            if not db.get(Event, event_id):
                raise
        return event_id


@lru_cache(maxsize=1)
def producer():
    from confluent_kafka import Producer
    return Producer({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"],
                     "message.timeout.ms": 5000})


def publish(payload, topic="faultline.events"):
    import json
    client = producer()
    errors = []
    client.produce(topic, json.dumps(payload).encode(),
                   callback=lambda err, msg: errors.append(err) if err else None)
    if client.flush(6) or errors:
        raise RuntimeError("Kafka delivery failed")
