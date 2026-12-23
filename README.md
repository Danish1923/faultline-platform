# FAULTLINE

An investigation console for application telemetry. FAULTLINE stores logs, metrics, traces and deployment events, detects errors, correlates evidence, and produces investigation reports. The included pricing demonstration generates a reproducible zero-division failure and a proposed repair.

## Start with Docker

Requirements are Docker Engine with Compose, sufficient disk space for images, and internet access to download images and packages.

~~~powershell
./scripts/init-env.ps1
docker compose up --build -d
docker compose --profile demo up --build -d
~~~

Open http://localhost:3000. Sign in with ADMIN_EMAIL and ADMIN_PASSWORD from the private .env file. The demo sends a deployment and makes three requests. Open an incident to inspect its report. The worker investigates new incidents automatically. The API documentation is at http://localhost:8000/docs.

Prometheus is at http://localhost:9090, Grafana at http://localhost:3001 and Jaeger at http://localhost:16686. Grafana uses the admin account and ADMIN_PASSWORD. Stop the stack with `docker compose --profile demo down`. Named volumes persist across restarts.

### Docker verification

The default stack deliberately has no Docker socket access. For the optional controller, use a dedicated development host and run:

~~~powershell
docker pull python:3.12-alpine
docker compose -f compose.yaml -f compose.sandbox.yaml --profile sandbox --profile demo up --build -d
~~~

The controller has host Docker socket access, which grants substantial host privileges. It accepts bounded Python source snapshots or the built-in pricing case, with a fixed image and command. The execution container has no network, a read-only filesystem, a non-root user and resource limits. Never expose the controller publicly. For production, use a dedicated isolated runner host and an authenticated network boundary. The default deployment reports verification as not run until a runner is available.

With the demo running, `python scripts/compose-smoke.py` checks the API and measures serial overview latency. Set EXPECT_SANDBOX=1 in the process environment to also verify the repair through the controller. From frontend, `npm run test:live` checks the real console using the local .env credentials.

## Local development

Use Python 3.12 or newer and Node 22. From the project directory:

~~~powershell
python -m venv .venv
./.venv/Scripts/python -m pip install -r backend/requirements.txt
./scripts/init-env.ps1
~~~

Set FAULTLINE_SECRET, INGEST_KEY, ADMIN_EMAIL and ADMIN_PASSWORD in the backend process environment from your private .env. Set FAULTLINE_INIT_DB=1 for the local SQLite shortcut, or configure DATABASE_URL and run Alembic. From backend, run `../.venv/Scripts/python -m uvicorn faultline.main:app --reload`. From frontend, run `npm ci` and `npm run dev`. The Next.js proxy defaults to http://127.0.0.1:8000. In local mode ingestion is synchronous and manual investigation is available in the console. Docker verification requires the Python image to be pre-pulled.

## API and ingestion

Authenticate with POST /auth/login using JSON email and password. Send the returned bearer token in the Authorization header for /overview, /events, /incidents, /incidents/{id}, /dependencies and /audit. Operators can POST to /incidents/{id}/investigate and /incidents/{id}/resolve. Audit access requires the operator role. Tokens expire after 30 minutes.

POST /telemetry with X-Ingest-Key and a JSON body such as:

~~~json
{"service":"pricing","kind":"log","severity":"error","message":"ZeroDivisionError: division by zero"}
~~~

Kinds are log, metric, trace and deployment. The OpenTelemetry Collector accepts OTLP HTTP on port 4318 inside the host binding and gRPC on its internal network. Configure applications to export to the collector. The collector forwards protobuf to /v1/logs, /v1/metrics and /v1/traces with the ingestion key. Avoid sending secrets or personal data in telemetry.

## Verification

~~~powershell
cd backend
python -m pytest -q
alembic upgrade head
alembic downgrade base
alembic upgrade head
cd ../frontend
npm ci
npm run typecheck
npm run build
npx playwright install chromium
npm run test:e2e
~~~

Run `python scripts/benchmark.py --email admin@example.test --requests 100` from the root against a running instance. The script prompts for the password and reports median and p95 request latency. Record hardware, database size and concurrent load with results. This is a serial API benchmark and does not measure ingestion throughput.

## Deployment

A free evaluation deployment is configured in [Render preview](infra/render/README.md). The preview has a 30-day database limit and disables the execution sandbox.

Compose is intended for local evaluation. Kubernetes manifests under infra/kubernetes provide API, worker and console deployments. Replace image tags, create the faultline-config secret, run migrations as a separate job before rollout, and build the console with API_URL pointing to the API service. Configure PostgreSQL, Kafka, Redis, collector, TLS, ingress, backups and network policies separately. The Terraform example defines encrypted, immutable ECR repositories with scanning. Applying it creates billable AWS resources and requires explicit authorization. No cloud resources are created by this project.

## Scope and security

Source analysis can inspect tracked Python files and recent commits in a trusted repository configured with FAULTLINE_REPO. For simple two-argument division functions, the workflow can propose a zero guard and verify the candidate in the restricted runner. These proposals assume zero is the correct fallback and require review. The runner supports self-contained Python modules and has no project dependencies. Arbitrary repository test suites and automatic merging remain unimplemented.


Use strong generated secrets, TLS and an identity provider or hardened authentication before internet exposure. The local bootstrap creates one operator from environment variables. Operators can create viewer and operator accounts through POST /users. Password rotation is not implemented. The Redis login limiter is shared when configured. Protect the ingestion key, database, broker and telemetry retention. Kafka delivery is at least once and event IDs provide consumer deduplication. Each error event creates an incident, so high-volume deployments need grouping, retention and backpressure policies.

### Repository analysis in Compose

To analyze a trusted local Git checkout, create a Compose override with a read-only mount for both API and worker. Replace the host path with the checkout location.

~~~yaml
services:
  backend:
    environment:
      FAULTLINE_REPO: /repos/target
    volumes:
      - ./your-repo:/repos/target:ro
  worker:
    environment:
      FAULTLINE_REPO: /repos/target
    volumes:
      - ./your-repo:/repos/target:ro
~~~

Include the override with `docker compose -f compose.yaml -f your-override.yaml up --build -d`. The configured repository must be trusted. The workflow reads tracked Python files and recent commit summaries.
