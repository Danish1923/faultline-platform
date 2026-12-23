# Render preview

The Render Blueprint runs the console and API in one container with PostgreSQL. It uses the free plans only. The preview includes synthetic pricing telemetry and supports manual investigations. Kafka, Redis, the worker, and Docker verification are disabled in this preview. Use the Compose deployment for those features.

## Deploy

1. Connect the GitHub repository to Render and create a Blueprint from `render.yaml`.
2. Review the free web service and free database in the Blueprint before applying. Do not upgrade either resource unless you intend to pay.
3. After deployment, open the service URL. Sign in as `operator@example.com` using the generated `ADMIN_PASSWORD` in the service's Environment settings. Keep that password and the other generated secrets private.

Free Render web services can sleep when idle. Free Render PostgreSQL expires after 30 days and has no managed backups. Export any data you need before expiry. For ongoing use, configure durable PostgreSQL and backups before the database expires. This preview is for evaluation, and does not provide tenant isolation. Only give accounts to trusted users. Do not send confidential telemetry to the preview.

For a private deployment without sample data, set `DEMO_SEED=0`. The default deployment disables source execution and external model providers. The generated admin password only initializes a new account. Changing the environment value later does not rotate an existing database password.
