"""Measure authenticated overview latency against a running instance."""
import argparse
import getpass
import statistics
import time
import urllib.request
import json

parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://127.0.0.1:8000")
parser.add_argument("--email", required=True)
parser.add_argument("--requests", type=int, default=100)
args = parser.parse_args()
password = getpass.getpass()
req = urllib.request.Request(args.url + "/auth/login", data=json.dumps({"email": args.email, "password": password}).encode(),
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req) as r:
    token = json.load(r)["access_token"]
times = []
for _ in range(args.requests):
    start = time.perf_counter()
    req = urllib.request.Request(args.url + "/overview", headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req) as r:
        r.read()
    times.append((time.perf_counter() - start) * 1000)
times.sort()
print(f"n={len(times)} median_ms={statistics.median(times):.2f} p95_ms={times[min(len(times)-1, int(len(times)*.95))]:.2f}")
