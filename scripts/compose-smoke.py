"""Validate a running Compose stack with the demo profile enabled."""
import json
from pathlib import Path
import time
import statistics
import os
import urllib.request

root = Path(__file__).resolve().parents[1]
config = dict(line.split("=", 1) for line in (root / ".env").read_text(encoding="utf-8-sig").splitlines()
              if line and not line.startswith("#") and "=" in line)
base = "http://127.0.0.1:8000"


def request(path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(base + path, headers=headers,
                                 data=json.dumps(body).encode() if body is not None else None)
    timeout = 240 if path.endswith("/investigate") else 60
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


assert request("/health")["status"] == "ok"
token = request("/auth/login", {"email": config["ADMIN_EMAIL"], "password": config["ADMIN_PASSWORD"]})["access_token"]
for _ in range(90):
    incidents = request("/incidents", token=token)
    found = next((i for i in incidents if i["service"] == "pricing" and
                  "ZeroDivisionError" in i["title"] and i["status"] == "investigated"), None)
    if found:
        break
    time.sleep(2)
else:
    raise SystemExit("No automatically investigated pricing incident appeared")
assert found["findings"]["patch"]
if os.getenv("EXPECT_SANDBOX") == "1":
    found = request("/incidents/" + found["id"] + "/investigate", {}, token)
    assert found["findings"]["verification"]["status"] == "passed", found["findings"]["verification"]
assert request("/overview", token=token)["events"] > 0
assert request("/audit", token=token)
print("Compose smoke passed. Sandbox status:", found["findings"]["verification"]["status"])
samples = []
for _ in range(50):
    start = time.perf_counter()
    request("/overview", token=token)
    samples.append((time.perf_counter() - start) * 1000)
samples.sort()
print(f"Overview n=50 median_ms={statistics.median(samples):.2f} p95_ms={samples[47]:.2f}")
