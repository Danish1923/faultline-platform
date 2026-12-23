"""OTLP/HTTP protobuf receiver for collector exports."""
from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from google.protobuf.message import DecodeError
import gzip
import io
import zlib


def value(v):
    field = v.WhichOneof("value")
    if field == "array_value":
        return [value(x) for x in v.array_value.values]
    if field == "kvlist_value":
        return {x.key: value(x.value) for x in v.kvlist_value.values}
    if field == "bytes_value":
        return v.bytes_value.hex()
    return getattr(v, field) if field else None


def attrs(items):
    return {a.key: value(a.value) for a in items}


def mount(app, auth, ingest):
    router = APIRouter(dependencies=[Depends(auth)])

    async def parse(request, cls):
        if request.headers.get("content-type", "").split(";")[0] != "application/x-protobuf":
            raise HTTPException(415, "Expected OTLP protobuf")
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 4 * 1024 * 1024:
                raise HTTPException(413, "Payload too large")
        encoding = request.headers.get("content-encoding", "identity").lower()
        if encoding == "gzip":
            try:
                with gzip.GzipFile(fileobj=io.BytesIO(body)) as stream:
                    body = stream.read(4 * 1024 * 1024 + 1)
            except (OSError, EOFError, zlib.error) as exc:
                raise HTTPException(400, "Invalid gzip payload") from exc
            if len(body) > 4 * 1024 * 1024:
                raise HTTPException(413, "Payload too large")
        elif encoding != "identity":
            raise HTTPException(415, "Unsupported content encoding")
        msg = cls()
        try:
            msg.ParseFromString(bytes(body))
        except DecodeError as exc:
            raise HTTPException(400, "Invalid protobuf") from exc
        return msg

    @router.post("/v1/logs")
    async def logs(request: Request):
        msg = await parse(request, ExportLogsServiceRequest)
        for resource in msg.resource_logs:
            service = str(attrs(resource.resource.attributes).get("service.name", "unknown"))
            for scope in resource.scope_logs:
                for record in scope.log_records:
                    severity = "error" if record.severity_number >= 17 else "warning" if record.severity_number >= 13 else "info"
                    await run_in_threadpool(ingest, {"service": service, "kind": "log", "severity": severity,
                            "message": str(value(record.body) or "Log")[:2000],
                            "trace_id": record.trace_id.hex(), "data": attrs(record.attributes)})
        return Response(content=b"", media_type="application/x-protobuf")

    @router.post("/v1/traces")
    async def traces(request: Request):
        msg = await parse(request, ExportTraceServiceRequest)
        for resource in msg.resource_spans:
            service = str(attrs(resource.resource.attributes).get("service.name", "unknown"))
            for scope in resource.scope_spans:
                for span in scope.spans:
                    await run_in_threadpool(ingest, {"service": service, "kind": "trace",
                            "severity": "error" if span.status.code == 2 else "info",
                            "message": span.name[:2000] or "Span", "trace_id": span.trace_id.hex(),
                            "data": {"duration_ms": (span.end_time_unix_nano - span.start_time_unix_nano) / 1e6,
                                     "attributes": attrs(span.attributes)}})
        return Response(content=b"", media_type="application/x-protobuf")

    @router.post("/v1/metrics")
    async def metrics(request: Request):
        msg = await parse(request, ExportMetricsServiceRequest)
        for resource in msg.resource_metrics:
            service = str(attrs(resource.resource.attributes).get("service.name", "unknown"))
            for scope in resource.scope_metrics:
                for metric in scope.metrics:
                    kind = metric.WhichOneof("data")
                    for point in getattr(metric, kind).data_points if kind else []:
                        data = {"attributes": attrs(point.attributes), "unit": metric.unit}
                        if "value" in point.DESCRIPTOR.oneofs_by_name:
                            field = point.WhichOneof("value")
                            if field:
                                data["value"] = getattr(point, field)
                        elif hasattr(point, "count"):
                            data["count"] = point.count
                        await run_in_threadpool(ingest, {"service": service, "kind": "metric", "severity": "info",
                                "message": metric.name[:2000] or "Metric", "data": data})
        return Response(content=b"", media_type="application/x-protobuf")

    app.include_router(router)
