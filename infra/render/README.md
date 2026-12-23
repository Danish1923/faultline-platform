# Render and Neon preview

The Blueprint runs the console and API in one container on Render's free web plan. It uses an external Neon PostgreSQL database. Kafka, Redis, the worker and Docker verification are disabled in this preview. The Compose deployment includes those features.

## Deploy

1. Create a project on Neon's Free plan. Choose a region near the Render service, which defaults to Oregon.
2. Copy the project's PostgreSQL connection string from the Neon dashboard. Use the direct connection string with TLS enabled for migrations. Keep it private.
3. Connect this GitHub repository to Render and create a Blueprint from `render.yaml`. Enter the connection string as `DATABASE_URL` in Render's secret field. Review the free web plan before applying.
4. Open the Render service URL after deployment. Sign in as `operator@example.com` using the generated `ADMIN_PASSWORD` in the service's Environment settings. Keep all generated secrets private.

The preview includes synthetic pricing telemetry and supports manual investigations. The free web service can sleep when idle. Neon enforces free storage, compute and transfer limits. Monitor usage and arrange backups before storing important data. This preview has no tenant isolation. Only give accounts to trusted users and avoid confidential telemetry.

Set `DEMO_SEED=0` for a deployment without sample data. The default deployment disables source execution and external model providers. The generated admin password only initializes a new account. Changing the environment value later does not rotate an existing database password.
