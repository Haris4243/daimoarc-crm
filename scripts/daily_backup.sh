#!/bin/bash
# Production daily backup script (runs via systemd timer)
# Called by daimo-backup.service

set -e

BACKUP_DIR="/opt/daimo/backups"
DATE=$(date +%Y%m%d_%H%M%S)
SOURCE_DB="/var/lib/daimo/daimo.db"
DB_BACKUP="$BACKUP_DIR/daimo_$DATE.db"
LOGS_BACKUP="$BACKUP_DIR/logs_$DATE.tar.gz"

mkdir -p "$BACKUP_DIR"
mkdir -p /opt/daimo/logs

echo "[$(date)] Starting backup..."

# Backup database using SQLite backup API (consistent copy)
if [ -f "$SOURCE_DB" ]; then
    echo "[$(date)] Backing up database..."
    sqlite3 "$SOURCE_DB" ".backup '$DB_BACKUP'" 2>/dev/null || cp "$SOURCE_DB" "$DB_BACKUP"
    echo "[$(date)] Database backed up: $DB_BACKUP ($(du -h "$DB_BACKUP" | cut -f1))"
else
    echo "[$(date)] WARNING: Database not found at $SOURCE_DB"
fi

# Backup logs
if [ -d "/opt/daimo/logs" ] && [ -n "$(ls -A /opt/daimo/logs)" ]; then
    echo "[$(date)] Backing up logs..."
    tar -czf "$LOGS_BACKUP" -C /opt/daimo logs
    echo "[$(date)] Logs backed up: $LOGS_BACKUP ($(du -h "$LOGS_BACKUP" | cut -f1))"
fi

# Rotation: keep 7 daily database backups
echo "[$(date)] Rotating backups (keep 7 daily)..."
ls -t "$BACKUP_DIR"/daimo_*.db 2>/dev/null | tail -n +8 | xargs -r rm -f
ls -t "$BACKUP_DIR"/logs_*.tar.gz 2>/dev/null | tail -n +8 | xargs -r rm -f

# Also keep 4 weekly backups (first backup of each week)
# This is handled by the timer running daily; we just keep 7 daily

echo "[$(date)] Backup complete. Files in $BACKUP_DIR:"
ls -lh "$BACKUP_DIR" | grep -E "daimo_|logs_" || echo "  (no new files for today)"

exit 0