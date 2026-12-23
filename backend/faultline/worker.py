import json
import logging
import os
from confluent_kafka import Consumer, KafkaException
from .service import process_event, publish
from .db import Session, Incident
from .service import audit
from .workflow import investigate
from sqlalchemy import select
import time

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("faultline.worker")


def main():
    consumer = Consumer({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"],
                         "group.id": "faultline-ingestion", "auto.offset.reset": "earliest",
                         "enable.auto.commit": False})
    consumer.subscribe(["faultline.events"])
    last_sweep = 0
    try:
        while True:
            msg = consumer.poll(1)
            if os.getenv("AUTO_INVESTIGATE") == "1" and time.monotonic() - last_sweep > 5:
                # Run after ingestion commits so a restart can recover open incidents.
                with Session() as db:
                    items = db.scalars(select(Incident).where(Incident.status == "open")
                                       .order_by(Incident.created).limit(10)).all()
                    for item in items:
                        try:
                            investigate(db, item)
                            audit(db, "system", "investigate", item.id)
                            db.commit()
                        except Exception:
                            db.rollback()
                            log.exception("Investigation failed")
                last_sweep = time.monotonic()
            if msg is None:
                continue
            if msg.error():
                raise KafkaException(msg.error())
            try:
                payload = json.loads(msg.value())
                if (not isinstance(payload, dict) or
                    not all(isinstance(payload.get(k), str) for k in ("id", "service", "kind", "severity", "message"))):
                    raise ValueError("Invalid event")
            except (ValueError, TypeError, UnicodeError):
                # Preserve only broker coordinates in the dead-letter topic.
                publish({"topic": msg.topic(), "partition": msg.partition(), "offset": msg.offset(),
                         "reason": "Invalid event"}, "faultline.dead-letter")
                consumer.commit(message=msg, asynchronous=False)
                continue
            process_event(payload)
            consumer.commit(message=msg, asynchronous=False)
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
