#!/bin/bash
# Production restore script
# Usage: sudo bash scripts/restore_backup.sh /opt/daimo/backups/daimo_YYYYMMDD_HHMMSS.db

set -e

BACKUP_PATH="$1"

if [ -z "$BACKUP_PATH" ]; then
    echo "Usage: $0 <backup_file_path>"
    echo ""
    echo "Available backups:"
    ls -lh /opt/daimo/backups/daimo_*.db 2>/dev/null | tail -10
    exit 1
fi

if [ ! -f "$BACKUP_PATH" ]; then
    echo "[ERROR] Backup file not found: $BACKUP_PATH"
    exit 1
fi

echo "[WARN] This will STOP all services and REPLACE the current database."
echo "Backup file: $BACKUP_PATH"
echo "Target: /var/lib/daimo/daimo.db"
read -p "Are you sure? Type 'yes' to confirm: " CONFIRM

if [ "$CONFIRM" != "yes" ]; then
    echo "Aborted."
    exit 1
fi

echo "[STOP] Stopping services..."
systemctl stop daimo-web daimo-jobs

echo "[INFO] Backing up current database (just in case)..."
CURRENT_BACKUP="/var/lib/daimo/daimo.db.$(date +%Y%m%d_%H%M%S).pre-restore"
cp /var/lib/daimo/daimo.db "$CURRENT_BACKUP"
echo "   Current DB saved to: $CURRENT_BACKUP"

echo "[INFO] Restoring database from backup..."
cp "$BACKUP_PATH" /var/lib/daimo/daimo.db
chown daimo:daimo /var/lib/daimo/daimo.db

echo "[START] Starting services..."
systemctl start daimo-web daimo-jobs

echo "[OK] Restore complete."
echo "   Restored from: $BACKUP_PATH"
echo "   Previous DB saved as: $CURRENT_BACKUP"
echo ""
echo "Verify:"
echo "  systemctl status daimo-web daimo-jobs"
echo "  journalctl -u daimo-web -n 20"