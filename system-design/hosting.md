# Hosted setup and operations

The included Compose configuration starts a database migration, a Streamlit process and a separate hourly scheduler. Provision private PostgreSQL and a private S3 bucket before using it. Use a Canadian region if desired. Keep the database off the public network, require TLS, block public bucket access, enable backups and object versioning, and grant the server role read/write access only to the required objects.

1. Register a Google OpenID Connect web client for the final HTTPS hostname. Use the callback path `/oauth2callback`.
2. Create a private `.streamlit/secrets.toml` readable by the container user. Set distinct real values in place of the placeholders below. Never commit this file.

```toml
[auth]
redirect_uri = "https://your-host.example/oauth2callback"
cookie_secret = "replace-with-a-long-random-secret"
client_id = "your-google-client-id"
client_secret = "your-google-client-secret"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
```

3. Set `OWNER_EMAIL`, `DATABASE_URL` (PostgreSQL with TLS), `CLINIC_BUCKET` and `AWS_DEFAULT_REGION` through the host secret manager. The AWS SDK uses the workload role. The scheduler needs database access only.
4. Run `docker compose up -d --build`. Publish the loopback port through an HTTPS reverse proxy supporting WebSockets. Keep port 8501 private. Never proxy an unauthenticated local-mode instance.
5. Verify the owner account and rejection of another account, microphone permission on your phone, file upload, download, and a previous-month draft with dummy data before importing financial records.

Back up the database and private objects together. Test restoring into a separate environment. For upgrades, take a backup, apply the migrations once and restart the web and scheduler processes. In an outage, the next successful check catches up missed months. Inspect worker logs for database connection errors. An interrupted object write can leave an unreferenced object. Check both audit history and current records before purging storage.

The workflow in `ci/checks.yml` is inactive until installed in `.github/workflows/`. It runs tests only. It does not deploy the service or share financial records.
