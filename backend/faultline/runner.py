"""Run bounded Python cases inside a restricted Docker container."""
import json
import subprocess
from uuid import uuid4

RUNNER = """
import json, sys
case = json.load(sys.stdin)
before, after = {}, {}
exec(compile(case['before'], 'baseline.py', 'exec'), before)
exec(compile(case['after'], 'candidate.py', 'exec'), after)
args = {case['left']: 10, case['right']: 0}
try:
    before[case['function']](**args)
except ZeroDivisionError:
    pass
else:
    sys.exit(2)
assert after[case['function']](**args) == 0
args[case['right']] = 2
assert after[case['function']](**args) == 5
"""


def run_source_case(case):
    name = "faultline-case-" + uuid4().hex
    command = ["docker", "run", "--rm", "--name", name, "--pull=never", "--log-driver=none",
               "--network", "none", "--read-only", "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges", "--pids-limit", "64",
               "--memory", "128m", "--cpus", "1", "--ulimit", "nofile=64:64",
               "--user", "65534:65534", "-i", "python:3.12-alpine", "python", "-I", "-c", RUNNER]
    try:
        result = subprocess.run(command, input=json.dumps(case), text=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
        return {"status": "unavailable" if result.returncode in (125, 126, 127)
                else "passed" if result.returncode == 0 else "failed",
                "exit_code": result.returncode}
    except subprocess.TimeoutExpired:
        try:
            subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            pass
        return {"status": "unavailable", "reason": "Sandbox timed out"}
    except OSError:
        return {"status": "unavailable", "reason": "Docker unavailable"}
