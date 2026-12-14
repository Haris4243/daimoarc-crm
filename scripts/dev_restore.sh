#!/usr/bin/env bash
# Local development restore script
# Restores SQLite DB + mockups from backup

set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

BACKUP_DIR="$PROJECT_ROOT/backups"

if [ -z "$1" ]; then
    echo "Usage: $0 <backup_timestamp>"
    echo "       $0 latest"
    echo ""
    echo "Available backups:"
    ls -1 "$BACKUP_DIR"/daimo_*.db 2>/dev/null | sed 's/.*daimo_\(.*\)\.db/  \1/' || echo "  (none)"
    exit 1
fi

TIMESTAMP="$1"

if [ "$TIMESTAMP" = "latest" ]; then
    DB_BACKUP=$(ls -t "$BACKUP_DIR"/daimo_*.db 2>/dev/null | head -1)
    if [ -z "$DB_BACKUP" ]; then
        echo "[FAIL] No backups found"
        exit 1
    fi
    TIMESTAMP=$(basename "$DB_BACKUP" .db | sed 's/daimo_//')
    echo "[INFO] Latest backup: $TIMESTAMP"
else
    DB_BACKUP="$BACKUP_DIR/daimo_$TIMESTAMP.db"
fi

MOCKUPS_BACKUP="$BACKUP_DIR/mockups_$TIMESTAMP.tar.gz"
LOGS_BACKUP="$BACKUP_DIR/logs_$TIMESTAMP.tar.gz"

if [ ! -f "$DB_BACKUP" ]; then
    echo "[FAIL] Backup not found: $DB_BACKUP"
    exit 1
fi

echo "[INFO] Restoring from backup: $TIMESTAMP"
echo "   This will OVERWRITE current data. Continue? (y/N)"
read -r CONFIRM
if [ "$CONFIRM" != "y" ] && [ "$CONFIRM" != "Y" ]; then
    echo "Aborted."
    exit 1
fi

# Stop services first
echo "[STOP] Stopping services..."
if [ -f "./scripts/dev_stop.sh" ]; then
    ./scripts/dev_stop.sh
else
    echo "  [WARN] dev_stop.sh not found, skipping service stop"
fi
sleep 2

# Restore database
echo "[INFO] Restoring database..."
cp "$DB_BACKUP" "$PROJECT_ROOT/daimo.db"
echo "   [OK] Database restored"

# Restore mockups
if [ -f "$MOCKUPS_BACKUP" ]; then
    echo "[INFO] Restoring mockups..."
    rm -rf "$PROJECT_ROOT/static/mockups"
    tar -xzf "$MOCKUPS_BACKUP" -C "$PROJECT_ROOT/static"
    echo "   [OK] Mockups restored"
else
    echo "[WARN] No mockups backup found, skipping"
fi

# Restore logs (optional)
if [ -f "$LOGS_BACKUP" ]; then
    echo "[INFO] Restoring logs..."
    rm -rf "$PROJECT_ROOT/logs"
    tar -xzf "$LOGS_BACKUP" -C "$PROJECT_ROOT"
    echo "   [OK] Logs restored"
fi

echo "[OK] Restore complete. Start services with: ./scripts/dev_start.sh"