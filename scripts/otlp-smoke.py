"""Send gzip-compressed OTLP signals through the local collector."""
import gzip
import json
from pathlib import Path
import secrets
import time
import urllib.request
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

root = Path(__file__).resolve().parents[1]
config = dict(line.split("=", 1) for line in (root / ".env").read_text(encoding="utf-8-sig").splitlines()
              if line and not line.startswith("#") and "=" in line)
service = "otlp-smoke-" + secrets.token_hex(4)


def resource_name(resource):
    a = resource.attributes.add()
    a.key = "service.name"
    a.value.string_value = service


def send(path, message):
    req = urllib.request.Request("http://127.0.0.1:4318/v1/" + path,
        data=gzip.compress(message.SerializeToString()),
        headers={"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=10) as response:
        assert response.status == 200


logs = ExportLogsServiceRequest()
resource = logs.resource_logs.add()
resource_name(resource.resource)
record = resource.scope_logs.add().log_records.add()
record.body.string_value = "smoke log"
record.severity_number = 9
send("logs", logs)

metrics = ExportMetricsServiceRequest()
resource = metrics.resource_metrics.add()
resource_name(resource.resource)
metric = resource.scope_metrics.add().metrics.add()
metric.name = "smoke gauge"
metric.gauge.data_points.add().as_int = 42
send("metrics", metrics)

traces = ExportTraceServiceRequest()
resource = traces.resource_spans.add()
resource_name(resource.resource)
span = resource.scope_spans.add().spans.add()
span.name = "smoke span"
span.trace_id = secrets.token_bytes(16)
span.span_id = secrets.token_bytes(8)
span.start_time_unix_nano = time.time_ns()
span.end_time_unix_nano = span.start_time_unix_nano + 1_000_000
send("traces", traces)


def api(path, data=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request("http://127.0.0.1:8000" + path, headers=headers,
                                 data=json.dumps(data).encode() if data is not None else None)
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)


token = api("/auth/login", {"email": config["ADMIN_EMAIL"], "password": config["ADMIN_PASSWORD"]})["access_token"]
for _ in range(60):
    kinds = {e["kind"] for e in api("/events?limit=500", token=token) if e["service"] == service}
    if kinds >= {"log", "metric", "trace"}:
        print("OTLP smoke passed for logs, metrics and traces")
        break
    time.sleep(2)
else:
    raise SystemExit("Missing OTLP signals: " + str({"log", "metric", "trace"} - kinds))
