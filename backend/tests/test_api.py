import os
import tempfile
import pytest
from pathlib import Path

tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(tmp.name) / "test.db")
os.environ["FAULTLINE_SECRET"] = "test-secret-" * 4
os.environ["INGEST_KEY"] = "test-ingest-key-" * 3
os.environ["ADMIN_EMAIL"] = "admin@example.test"
os.environ["ADMIN_PASSWORD"] = "test-password-12345"
os.environ["FAULTLINE_INIT_DB"] = "1"
os.environ["FAULTLINE_SANDBOX"] = "disabled"
from fastapi.testclient import TestClient
from faultline.main import app
from faultline.service import process_event
from faultline.db import Session, Event, Incident, engine


@pytest.fixture(scope="session", autouse=True)
def cleanup_database():
    yield
    engine.dispose()
    tmp.cleanup()


def test_investigation_lifecycle():
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/incidents").status_code == 401
        assert client.post("/auth/login", json={"email": "admin@example.test", "password": "bad"}).status_code == 401
        response = client.post("/auth/login", json={"email": "admin@example.test", "password": "test-password-12345"})
        auth = {"Authorization": "Bearer " + response.json()["access_token"]}
        data = {"service": "pricing", "kind": "log", "severity": "error", "message": "ZeroDivisionError"}
        assert client.post("/telemetry", json=data).status_code == 401
        headers = {"X-Ingest-Key": os.environ["INGEST_KEY"]}
        assert client.post("/telemetry", headers=headers, json={"service": "pricing", "kind": "deployment", "message": "v2"}).status_code == 200
        assert client.post("/telemetry", headers=headers, json=data).status_code == 200
        incident = client.get("/incidents", headers=auth).json()[0]
        result = client.post("/incidents/" + incident["id"] + "/investigate", headers=auth)
        assert result.status_code == 200, result.text
        findings = result.json()["findings"]
        assert findings["patch"] and findings["test"]
        assert findings["verification"]["status"] == "not_run"
        assert any(e["type"] == "deployment" for e in findings["evidence"])
        assert client.post("/incidents/" + incident["id"] + "/resolve", headers=auth).json()["status"] == "resolved"
        assert client.post("/incidents/" + incident["id"] + "/investigate", headers=auth).status_code == 409
        assert client.get("/audit", headers=auth).status_code == 200


def test_event_idempotency():
    payload = {"id": "idempotency-test", "service": "inventory", "kind": "log", "severity": "error", "message": "failure"}
    assert process_event(payload) == process_event(payload)
    with Session() as db:
        assert len(db.query(Event).filter_by(id=payload["id"]).all()) == 1
        assert len(db.query(Incident).filter_by(event_id=payload["id"]).all()) == 1


def test_otlp_trace():
    import gzip
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
    msg = ExportTraceServiceRequest()
    resource = msg.resource_spans.add()
    attr = resource.resource.attributes.add()
    attr.key = "service.name"
    attr.value.string_value = "inventory"
    span = resource.scope_spans.add().spans.add()
    span.name = "stock"
    with TestClient(app) as client:
        r = client.post("/v1/traces", content=msg.SerializeToString(), headers={
            "Content-Type": "application/x-protobuf", "X-Ingest-Key": os.environ["INGEST_KEY"]})
        assert r.status_code == 200
        r = client.post("/v1/traces", content=gzip.compress(msg.SerializeToString()), headers={
            "Content-Type": "application/x-protobuf", "Content-Encoding": "gzip",
            "X-Ingest-Key": os.environ["INGEST_KEY"]})
        assert r.status_code == 200


def test_metric_threshold_and_viewer_permissions():
    with TestClient(app) as client:
        login = client.post("/auth/login", json={"email": "admin@example.test", "password": "test-password-12345"})
        auth = {"Authorization": "Bearer " + login.json()["access_token"]}
        user = client.post("/users", headers=auth, json={"email": "viewer@example.test",
                           "password": "viewer-password-12345", "role": "viewer"})
        assert user.status_code == 201
        viewer = client.post("/auth/login", json={"email": "viewer@example.test", "password": "viewer-password-12345"})
        read = {"Authorization": "Bearer " + viewer.json()["access_token"]}
        assert client.get("/overview", headers=read).status_code == 200
        assert client.get("/audit", headers=read).status_code == 403
        assert client.post("/users", headers=read, json={"email": "other@example.test",
                           "password": "other-password-12345"}).status_code == 403
        assert client.post("/telemetry", headers={"X-Ingest-Key": os.environ["INGEST_KEY"]},
                           json={"service": "inventory", "kind": "metric", "message": "latency",
                                 "data": {"value": 500, "threshold": 100}}).status_code == 200
        assert any(i["severity"] == "warning" for i in client.get("/incidents", headers=auth).json())
