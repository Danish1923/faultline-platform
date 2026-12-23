import hmac
import os
import time
from contextlib import asynccontextmanager
from collections import deque
from threading import Lock
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException, Request, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select, text, func
from sqlalchemy.orm.exc import StaleDataError
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from .db import Session, User, Event, Incident, Audit, engine, Base, uid
from .security import token, verify_password, hash_password, secret, current_user, operator
from .service import process_event, publish, audit, sanitize
from .workflow import investigate

@asynccontextmanager
async def lifespan(app):
    startup()
    yield


app = FastAPI(title="FAULTLINE", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:3000").split(","),
                   allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])
ingested = Counter("faultline_ingested", "Accepted telemetry events")
requests_total = Counter("faultline_http_requests", "HTTP requests", ["method", "route", "status"])
request_latency = Histogram("faultline_http_request_seconds", "HTTP request duration", ["method", "route"])
attempts = {}
lock = Lock()


@app.middleware("http")
async def measure_requests(request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    route = getattr(request.scope.get("route"), "path", "unmatched")
    requests_total.labels(request.method, route, str(response.status_code)).inc()
    request_latency.labels(request.method, route).observe(time.perf_counter() - start)
    return response


def startup():
    secret()
    if os.getenv("FAULTLINE_INIT_DB") == "1":
        Base.metadata.create_all(engine)
    email, password = os.getenv("ADMIN_EMAIL"), os.getenv("ADMIN_PASSWORD")
    if email and password:
        if len(password) < 12:
            raise RuntimeError("ADMIN_PASSWORD must have at least 12 characters")
        with Session() as db:
            if not db.scalar(select(User).where(User.email == email.lower())):
                db.add(User(email=email.lower(), password=hash_password(password), role="operator"))
                db.commit()


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=256)


class NewUser(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=256)
    role: Literal["viewer", "operator"] = "viewer"


class Telemetry(BaseModel):
    service: str = Field(min_length=1, max_length=120)
    kind: Literal["log", "metric", "trace", "deployment"]
    severity: Literal["info", "warning", "error", "critical"] = "info"
    message: str = Field(min_length=1, max_length=2000)
    trace_id: str = Field(default="", max_length=64)
    data: dict = Field(default_factory=dict)


def ingest(payload):
    payload["id"] = uid()
    payload["message"] = sanitize(payload["message"])
    payload["data"] = sanitize(payload.get("data", {}))
    if os.getenv("KAFKA_BOOTSTRAP"):
        try:
            publish(payload)
        except Exception as exc:
            raise HTTPException(503, "Event broker unavailable") from exc
    else:
        process_event(payload)
    ingested.inc()
    return {"id": payload["id"]}


def ingest_auth(x_ingest_key: str = Header(default="")):
    key = os.getenv("INGEST_KEY", "")
    if len(key) < 24 or not hmac.compare_digest(key, x_ingest_key):
        raise HTTPException(401, "Invalid ingestion key")


@app.get("/health")
def health():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/auth/login")
def login(body: Login, request: Request):
    ip = request.client.host if request.client else "unknown"
    if os.getenv("REDIS_URL"):
        from redis import Redis
        from redis.exceptions import RedisError
        try:
            client = Redis.from_url(os.environ["REDIS_URL"], socket_timeout=2)
            with client.pipeline() as pipe:
                pipe.incr("faultline:login:" + ip)
                pipe.expire("faultline:login:" + ip, 60, nx=True)
                count, _ = pipe.execute()
            if count > 10:
                raise HTTPException(429, "Too many attempts")
        except RedisError as exc:
            raise HTTPException(503, "Authentication rate limiter unavailable") from exc
    else:
        with lock:
            t = time.monotonic()
            if len(attempts) > 10000:
                attempts.clear()
            q = attempts.setdefault(ip, deque())
            while q and q[0] < t - 60:
                q.popleft()
            if len(q) >= 10:
                raise HTTPException(429, "Too many attempts")
            q.append(t)
    with Session() as db:
        user = db.scalar(select(User).where(User.email == body.email.lower()))
        if not user or not verify_password(body.password, user.password):
            raise HTTPException(401, "Invalid credentials")
        audit(db, user.email, "login", user.id)
        db.commit()
        return {"access_token": token(user), "token_type": "bearer", "role": user.role}


@app.post("/telemetry", dependencies=[Depends(ingest_auth)])
def telemetry(body: Telemetry):
    return ingest(body.model_dump())


@app.post("/users", status_code=201)
def create_user(body: NewUser, user=Depends(operator)):
    from sqlalchemy.exc import IntegrityError
    with Session() as db:
        item = User(email=body.email.strip().lower(), password=hash_password(body.password), role=body.role)
        db.add(item)
        try:
            db.flush()
            audit(db, user.email, "create_user", item.id)
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, "Email already exists") from exc
        return {"id": item.id, "email": item.email, "role": item.role}


@app.get("/events")
def events(limit: int = 100, user=Depends(current_user)):
    with Session() as db:
        return [serialize_event(e) for e in db.scalars(select(Event).order_by(Event.created.desc())
                .limit(max(1, min(limit, 500))))]


def serialize_event(e):
    return {"id": e.id, "service": e.service, "kind": e.kind, "severity": e.severity,
            "message": e.message, "trace_id": e.trace_id, "data": e.data, "created": e.created}


def serialize_incident(i):
    return {"id": i.id, "service": i.service, "title": i.title, "status": i.status,
            "severity": i.severity, "created": i.created, "findings": i.findings}


@app.get("/incidents")
def incidents(limit: int = 100, user=Depends(current_user)):
    with Session() as db:
        return [serialize_incident(i) for i in db.scalars(select(Incident).order_by(Incident.created.desc())
                .limit(max(1, min(limit, 500))))]


@app.get("/incidents/{incident_id}")
def incident_detail(incident_id: str, user=Depends(current_user)):
    with Session() as db:
        item = db.get(Incident, incident_id)
        if not item:
            raise HTTPException(404, "Incident not found")
        return serialize_incident(item)


@app.post("/incidents/{incident_id}/investigate")
def run_investigation(incident_id: str, user=Depends(operator)):
    with Session() as db:
        item = db.get(Incident, incident_id)
        if not item:
            raise HTTPException(404, "Incident not found")
        if item.status == "resolved":
            raise HTTPException(409, "Incident already resolved")
        investigate(db, item)
        audit(db, user.email, "investigate", item.id)
        try:
            db.commit()
        except StaleDataError as exc:
            raise HTTPException(409, "Incident changed concurrently") from exc
        return serialize_incident(item)


@app.post("/incidents/{incident_id}/resolve")
def resolve(incident_id: str, user=Depends(operator)):
    with Session() as db:
        item = db.get(Incident, incident_id)
        if not item:
            raise HTTPException(404, "Incident not found")
        item.status = "resolved"
        audit(db, user.email, "resolve", item.id)
        try:
            db.commit()
        except StaleDataError as exc:
            raise HTTPException(409, "Incident changed concurrently") from exc
        return serialize_incident(item)


@app.get("/overview")
def overview(user=Depends(current_user)):
    with Session() as db:
        count = lambda model: db.scalar(select(func.count()).select_from(model))
        active = db.scalar(select(func.count()).select_from(Incident).where(Incident.status != "resolved"))
        services = db.scalars(select(Event.service).distinct()).all()
        return {"events": count(Event), "incidents": count(Incident), "active": active,
                "services": services}


@app.get("/dependencies")
def dependencies(user=Depends(current_user)):
    with Session() as db:
        traces = db.scalars(select(Event).where(Event.kind == "trace")
                            .order_by(Event.created.desc()).limit(1000)).all()
        edges = set()
        for event in traces:
            attributes = event.data.get("attributes", {})
            peer = attributes.get("peer.service") or attributes.get("server.address")
            if isinstance(peer, str) and peer != event.service:
                edges.add((event.service, peer[:120]))
        return [{"source": a, "target": b} for a, b in sorted(edges)]


@app.get("/audit")
def audit_log(user=Depends(operator)):
    with Session() as db:
        return [{"actor": a.actor, "action": a.action, "target": a.target, "created": a.created}
                for a in db.scalars(select(Audit).order_by(Audit.created.desc()).limit(200))]


from .otlp import mount
mount(app, ingest_auth, ingest)
