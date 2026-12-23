"""Controlled demonstration services. The zero-count failure is intentional."""
import logging
import os
import httpx
from fastapi import FastAPI, HTTPException
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from prometheus_client import Counter, make_asgi_app
from pricing import unit_price

name = os.getenv("SERVICE_NAME", "pricing")
provider = TracerProvider(resource=Resource.create({"service.name": name}))
provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
trace.set_tracer_provider(provider)
tracer = trace.get_tracer("faultline.demo")
requests = Counter("demo_requests", "Demo requests")
app = FastAPI(title="FAULTLINE demo " + name)
app.mount("/metrics", make_asgi_app())


@app.get("/stock")
def stock():
    with tracer.start_as_current_span("stock"):
        return {"available": 10}


@app.get("/quote")
def quote(count: int = 2):
    requests.inc()
    with tracer.start_as_current_span("quote") as span:
        try:
            with tracer.start_as_current_span("inventory.lookup") as child:
                child.set_attribute("peer.service", "inventory")
                r = httpx.get(os.getenv("INVENTORY_URL", "http://inventory:8000/stock"), timeout=3)
                r.raise_for_status()
            return {"price": unit_price(10, count)}
        except ZeroDivisionError:
            span.set_attribute("exception.type", "ZeroDivisionError")
            key = os.getenv("INGEST_KEY", "")
            if key:
                try:
                    httpx.post(os.getenv("FAULTLINE_URL", "http://backend:8000") + "/telemetry",
                               headers={"X-Ingest-Key": key}, json={"service": name, "kind": "log",
                               "severity": "error", "message": "ZeroDivisionError: division by zero",
                               "trace_id": format(span.get_span_context().trace_id, "032x")}, timeout=5)
                except httpx.HTTPError:
                    logging.exception("Demo telemetry delivery failed")
            raise HTTPException(500, "Invalid count")
