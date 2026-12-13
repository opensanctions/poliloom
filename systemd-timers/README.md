# PoliLoom Systemd Timers

Systemd timer configurations for running PoliLoom on a production server. These handle automated backups and data pipeline updates.

## Setup

1. Copy service and timer files to systemd directory:

```bash
sudo cp *.service *.timer /etc/systemd/system/
```

2. Add required environment variables to `/root/poliloom/.env`:

```bash
# For backup service
POLILOOM_BACKUP_ROOT=gs://your-bucket-name/backup
```

3. Set up automatic backup cleanup (deletes backups older than 14 days):

```bash
source /root/poliloom/.env && gsutil lifecycle set gcs-lifecycle.json ${POLILOOM_BACKUP_ROOT%/*}
```

4. Reload systemd and enable timers:

```bash
sudo systemctl daemon-reload
sudo systemctl enable poliloom-backup.timer
sudo systemctl enable poliloom-pipeline.timer
sudo systemctl start poliloom-backup.timer
sudo systemctl start poliloom-pipeline.timer
```

## Timers

### poliloom-backup

- **Schedule**: Daily at 2 AM (±30min random delay)
- **Function**: PostgreSQL backup to Google Cloud Storage (custom format, compressed)
- **Timeout**: 2 hours
- **Format**: Creates `.dump.bz2` files compatible with `pg_restore`

### poliloom-pipeline

- **Schedule**: Daily at 3 AM (±1hr random delay)
- **Function**: Download, import, garbage collection, and a full search index rebuild. The live index stays available during the rebuild, which needs disk space for both copies.
- **Timeout**: 3 days
- **Download check**: `ExecCondition` runs `dump-download`. Exit 0 continues, 3 skips the remaining steps without failing the unit (unchanged, fully imported dump), and any other status fails the unit. Deploy the service and CLI together.

## Monitoring

Check timer status:

```bash
sudo systemctl list-timers poliloom-*
```

View logs:

```bash
sudo journalctl -u poliloom-backup.service
sudo journalctl -u poliloom-pipeline.service
```

## Backup and Restore

### Restoring from Backup

The backup service creates compressed PostgreSQL custom format dumps that can be restored using `pg_restore`:

```bash
# Restore from GCS backup (compressed custom format dump)
gsutil cp gs://your-bucket-name/backup/poliloom-db-20241228-120000.dump.bz2 - | bunzip2 | PGPASSWORD=postgres pg_restore -h localhost -p 5432 -U postgres -d poliloom --verbose --clean --if-exists

# Or from local file
bunzip2 -c poliloom-db-20241228-120000.dump.bz2 | PGPASSWORD=postgres pg_restore -h localhost -p 5432 -U postgres -d poliloom --verbose --clean --if-exists
```

### Manual Backup

To create a backup manually:

```bash
# Same format as the automated backup
PGPASSWORD=postgres pg_dump -h localhost -p 5432 -U postgres -d poliloom --format=custom --no-restrict | lbzip2 > poliloom-backup-$(date +%Y%m%d-%H%M%S).dump.bz2
```
