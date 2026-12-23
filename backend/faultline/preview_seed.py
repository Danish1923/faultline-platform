"""Insert a synthetic incident once for the hosted evaluation console."""
from .db import Session, Incident
from .service import process_event
from .workflow import investigate


def main():
    process_event({"id": "preview-deployment-001", "service": "pricing", "kind": "deployment",
                   "severity": "info", "message": "Synthetic pricing release", "data": {}})
    process_event({"id": "preview-trace-001", "service": "checkout", "kind": "trace",
                   "severity": "info", "message": "Synthetic pricing request", "trace_id": "preview-trace",
                   "data": {"attributes": {"peer.service": "pricing"}}})
    event_id = process_event({"id": "preview-error-001", "service": "pricing", "kind": "log",
                              "severity": "error", "message": "ZeroDivisionError: division by zero",
                              "trace_id": "preview-trace", "data": {}})
    with Session() as db:
        from sqlalchemy import select
        incident = db.scalar(select(Incident).where(Incident.event_id == event_id))
        if incident and not incident.findings:
            investigate(db, incident)
            db.commit()


if __name__ == "__main__":
    main()
