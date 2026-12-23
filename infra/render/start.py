"""Run the console and API together for the single-instance hosting preview."""
import os
import signal
import subprocess
import sys
import time


def main():
    env = os.environ.copy()
    env["HOSTNAME"] = "0.0.0.0"
    env["PORT"] = os.environ.get("PORT", "10000")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd="/app/backend", env=env, check=True)
    if env.get("DEMO_SEED") == "1":
        subprocess.run([sys.executable, "-m", "faultline.preview_seed"],
                       cwd="/app/backend", env=env, check=True)
    children = []

    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        children.append(subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "faultline.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd="/app/backend", env=env))
        children.append(subprocess.Popen(["node", "server.js"], cwd="/app/web", env=env))
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        return 1
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    sys.exit(main())
