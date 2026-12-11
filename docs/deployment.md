# Deploying Nexora

This guide puts Nexora on one Linux server for one client, with HTTPS, using
`docker-compose.prod.yml`. Plan on about 30 minutes.

## 1. What you need

- A Linux server or VM with 2 vCPUs, 4 GB of memory and 20 GB of disk, running Docker Engine 24 or later with the Compose plugin.
- A DNS name such as `nexora.client.example`, with its A record pointing at the server.
- Ports 80 and 443 open to the people who will use Nexora. Port 80 is only used to get the certificate and to redirect to HTTPS.
- A network path from the server to each client system. See "How a client links their systems" in the project guide.
- A read-only login for each client system:

  | System | Read-only login |
  | --- | --- |
  | PostgreSQL | `demo-sources/customers-db/01-init.sh` is a working example |
  | MongoDB | `demo-sources/orders-db/01-init.js` is a working example |
  | REST API | An API key that can only call `GET` |

## 2. Configure

```sh
git clone https://github.com/FarzamAmeer32/Nexora.git && cd Nexora
cp deploy/.env.production.example .env.production
chmod 600 .env.production
```

Fill in every value in `.env.production`. Create each secret with `openssl rand -hex 32`.

| Setting | What it is |
| --- | --- |
| `NEXORA_DOMAIN`, `ACME_EMAIL` | The public name, and the email for the Let's Encrypt certificate |
| `PLATFORM_DB_PASSWORD` | Password for Nexora's own database |
| `JWT_SECRET` | Signs sign-in tokens. Changing it signs everyone out. |
| `CONNECTOR_SECRET_KEY` | Encrypts client passwords and API keys at rest |
| `CONNECTOR_ALLOWED_HOSTS` | The only hosts connectors may reach: names, `*.suffix` wildcards or CIDR ranges, for example `db.client.internal,10.20.0.0/16` |
| `LLM_PROVIDER`, `LLM_API_KEY` | `mock` needs no key. `xai` uses Grok with your xAI key. |

Nexora refuses to start in production if any of these is unsafe: a short or default secret, an empty host list, or a non-https origin. The backend log says which setting is wrong.

## 3. Start

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.production ps
```

All four services should become healthy: platform-db, backend, frontend and caddy. Database migrations run automatically when the backend starts.

## 4. Create the organization and first administrator

Run this once. The password is read from an environment variable, so it does not end up in your shell history.

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production exec \
  -e BOOTSTRAP_ADMIN_PASSWORD='choose-a-strong-one' backend \
  python -m scripts.bootstrap --org-name "Client Name" --admin-email it@client.example --admin-name "Client IT"
```

The password needs at least 12 characters, with upper- and lower-case letters and a digit.

Open `https://<NEXORA_DOMAIN>` and sign in. Then add the managers:

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production exec \
  -e NEW_USER_PASSWORD='their-first-password' backend \
  python -m scripts.users add --email manager@client.example --name "Full Name" --role manager
```

`scripts.users` can also do the following:

- `list` shows everyone.
- `reset-password` sets a new password and signs the person out everywhere.
- `disable` blocks the account and ends every session at once. `enable` reverses it.
- `unlock` clears a sign-in lockout.

## 5. Connect the client's systems

1. On **Integrations**, configure each connector with the read-only login.
2. For PostgreSQL, set SSL mode to `require` or `verify-full`. For MongoDB, turn TLS on. For REST, use an `https://` base URL. Nexora refuses unencrypted connections in production.
3. Run **Test connection**, **Discover schema** and **Sync records** for each connector.
4. In **Ontology Studio**, approve the mappings that are right.
5. On **Tool governance**, decide which roles may call each lookup tool.

## What the production stack does

Each part of the stack adds a protection.

- **Caddy**
  - Gets and renews the HTTPS certificate.
  - Redirects HTTP to HTTPS and adds HSTS.
  - Is the only service that publishes ports.
- **Networks**
  - The platform database is on an internal network that only the backend can reach.
  - The web tier is also internal.
  - Only the backend and Caddy can open outbound connections.
- **Backend**
  - Runs as a non-root user, on a read-only filesystem, with all Linux capabilities dropped.
  - Hides the API docs and OpenAPI schema.
  - Sets `Secure` sign-in cookies.
  - Requires TLS to client systems and applies the allowed-hosts list.
- **Frontend (nginx)**
  - Sends a strict Content-Security-Policy, `X-Frame-Options: DENY`, nosniff, a Referrer-Policy and a Permissions-Policy.
- **Logging and recovery**
  - Logs rotate at 10 MB × 5 files per service.
  - Every service restarts unless it was stopped on purpose.

## Operations

### Backups

Everything Nexora knows is in its database: settings, encrypted credentials, synced copies, runs and the audit log. Back it up daily:

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production exec -T platform-db \
  pg_dump -U nexora -Fc nexora_platform > nexora-$(date +%F).dump
```

Keep the backups encrypted. Without `CONNECTOR_SECRET_KEY`, the stored client credentials in a backup cannot be read. Keep the key somewhere other than the backups.

To restore a backup, use `pg_restore --clean -d nexora_platform` into a running platform-db, then restart the backend.

### Updating

```sh
git pull
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
```

Migrations run on start. Take a backup first.

### Rotating the connector encryption key

1. Move the current value of `CONNECTOR_SECRET_KEY` into `CONNECTOR_SECRET_KEY_PREVIOUS`, and set a new `CONNECTOR_SECRET_KEY`. Restart with `up -d`. Everything still decrypts.
2. Re-encrypt every stored secret with the new key:

   ```sh
   docker compose -f docker-compose.prod.yml --env-file .env.production exec backend python -m scripts.rotate_secrets
   ```

3. Clear `CONNECTOR_SECRET_KEY_PREVIOUS` and restart again.

### Rotating the sign-in secret

Change `JWT_SECRET` and restart. Everyone has to sign in again.

### Logs

`docker compose -f docker-compose.prod.yml --env-file .env.production logs -f backend` shows the backend log. Its lines are JSON, include request IDs, and have secrets redacted. The **Audit Logs** page records who did what, and can export to CSV.

## Trying it on your own machine

Set `NEXORA_DOMAIN=localhost` and any `ACME_EMAIL`, and fill in the other values. Caddy then uses its own local certificate authority. Open `https://localhost` and accept the browser warning.
