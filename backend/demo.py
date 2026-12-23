import os
import time
import httpx

key = os.environ["INGEST_KEY"]
headers = {"X-Ingest-Key": key}
for _ in range(30):
    try:
        r = httpx.post("http://backend:8000/telemetry", headers=headers, json={
            "service": "pricing", "kind": "deployment", "message": "pricing release demo-v2"}, timeout=5)
        r.raise_for_status()
        break
    except httpx.HTTPError:
        time.sleep(2)
else:
    raise SystemExit("Deployment telemetry could not be delivered")
for count in (2, 0, 3):
    for _ in range(30):
        try:
            response = httpx.get("http://pricing:8000/quote", params={"count": count}, timeout=5)
            print("count", count, "status", response.status_code, flush=True)
            break
        except httpx.HTTPError:
            time.sleep(2)
    else:
        raise SystemExit("Pricing service unavailable")
