# Local services with Podman Quadlet

These Quadlets run PostgreSQL, Meilisearch, and the Playwright browser server as
rootless systemd user services for local development. PostgreSQL contains separate
development and test databases. The API and GUI run from the working tree.

## Setup

Requires Linux with systemd, cgroups v2, and Podman 6.1 or newer.

From the repository root:

```bash
test -f .env || cp .env.example .env
# Set MEILI_MASTER_KEY in .env before starting Meilisearch.
mkdir -p dumps ~/.config/containers/systemd
ln -sfn "$PWD/quadlet" ~/.config/containers/systemd/poliloom
systemctl --user daemon-reload
systemctl --user start poliloom-postgres poliloom-meilisearch poliloom-playwright
```

PostgreSQL, Meilisearch, and Playwright listen on `localhost` at ports 5432,
7700, and 9222 respectively. If you already run a Playwright browser server on
port 9222, omit `poliloom-playwright` from the start command.

Continue with [backend setup](../poliloom/README.md#setup).

## Operations

```bash
# Status
systemctl --user status poliloom-postgres poliloom-meilisearch poliloom-playwright

# Logs
journalctl --user -u poliloom-postgres -u poliloom-meilisearch -u poliloom-playwright -f

# Stop
systemctl --user stop poliloom-postgres poliloom-meilisearch poliloom-playwright
```

Data is kept in named Podman volumes. Stop a service before deleting its volume
to reset it:

```bash
podman volume rm poliloom-postgres
podman volume rm poliloom-meilisearch
```
