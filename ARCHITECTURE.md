# Architecture

Applications send OTLP to the collector or authenticated JSON to the API. The API publishes normalized events to Kafka when configured. The worker consumes events, commits them to PostgreSQL and creates incidents for error and critical events. It periodically investigates open incidents. Without Kafka, the API processes events directly for local development.

The LangGraph workflow collects trigger and optional Git evidence, correlates deployments and prior resolved incidents, selects a hypothesis, proposes a repair for the demonstration case, requests sandbox verification and summarizes findings. Findings are persisted as JSON on the incident. An operator can resolve an incident. Incident updates use SQLAlchemy version checks for concurrent modifications.

The Next.js console uses a same-origin API rewrite. JWTs live in browser memory and expire after 30 minutes. Passwords use salted scrypt. Redis provides shared login rate limits. Audit records capture login, investigation and resolution actions.

The optional sandbox controller is a privileged trust boundary because it accesses the Docker daemon. Its authenticated API accepts a built-in case or bounded Python source snapshots. It launches a fixed restricted container and returns the exit status. Source executes inside the container without host mounts or network access. The controller accepts no commands or image names.

Prometheus scrapes API metrics, Grafana reads Prometheus, and Jaeger receives collector traces. The dependency endpoint derives edges from trace peer attributes. Database migrations are managed with Alembic.

## Operational boundaries

Kafka, Redis and PostgreSQL are single-node in Compose. Production requires managed redundancy, TLS, secret management, monitoring and recovery procedures. The sample Kubernetes manifests assume external data services. The worker has no distributed investigation lease, so multiple workers may race on the same open incident; version checks protect persisted updates.
