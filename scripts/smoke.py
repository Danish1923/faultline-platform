"""Exercise migrations and a real local API process using disposable credentials."""
import json
import os
from pathlib import Path
import secrets
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

backend = Path(__file__).resolve().parents[1] / "backend"
with tempfile.TemporaryDirectory() as temp:
    env = dict(os.environ, DATABASE_URL="sqlite:///" + (Path(temp) / "smoke.db").as_posix(),
               FAULTLINE_SECRET=secrets.token_hex(32), INGEST_KEY=secrets.token_hex(32),
               ADMIN_EMAIL="smoke@example.test", ADMIN_PASSWORD=secrets.token_hex(24),
               FAULTLINE_SANDBOX="disabled")
    for key in ("KAFKA_BOOTSTRAP", "REDIS_URL", "FAULTLINE_INIT_DB", "SANDBOX_URL"):
        env.pop(key, None)
    for action in (["upgrade", "head"], ["downgrade", "base"], ["upgrade", "head"]):
        subprocess.run([sys.executable, "-m", "alembic", *action], cwd=backend, env=env, check=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    def request(path, data=None, headers=None):
        h = {"Content-Type": "application/json", **(headers or {})}
        req = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None, headers=h)
        with urllib.request.urlopen(req, timeout=5) as response:
            return json.load(response)
    previous = dict(os.environ)
    os.environ.update(env)
    for key in ("KAFKA_BOOTSTRAP", "REDIS_URL", "FAULTLINE_INIT_DB", "SANDBOX_URL"):
        os.environ.pop(key, None)
    sys.path.insert(0, str(backend))
    import uvicorn
    from faultline.main import app
    from faultline.db import engine
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            try:
                request("/health")
                break
            except (OSError, urllib.error.URLError):
                if not thread.is_alive():
                    raise RuntimeError("API exited during startup")
                time.sleep(.2)
        else:
            raise RuntimeError("API startup timed out")
        token = request("/auth/login", {"email": env["ADMIN_EMAIL"], "password": env["ADMIN_PASSWORD"]})["access_token"]
        auth = {"Authorization": "Bearer " + token}
        request("/telemetry", {"service": "pricing", "kind": "log", "severity": "error",
                               "message": "ZeroDivisionError"}, {"X-Ingest-Key": env["INGEST_KEY"]})
        incident = request("/incidents", headers=auth)[0]
        report = request("/incidents/" + incident["id"] + "/investigate", {}, auth)
        assert report["findings"]["patch"]
        assert request("/incidents/" + incident["id"] + "/resolve", {}, auth)["status"] == "resolved"
        samples = []
        for _ in range(50):
            start = time.perf_counter()
            request("/overview", headers=auth)
            samples.append((time.perf_counter() - start) * 1000)
        samples.sort()
        print(f"Smoke passed. Overview n=50 median_ms={statistics.median(samples):.2f} p95_ms={samples[47]:.2f}")
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        engine.dispose()
        os.environ.clear()
        os.environ.update(previous)
