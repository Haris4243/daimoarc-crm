#!/usr/bin/env bash
# Local development backup script
# Backs up SQLite DB + mockups + logs

set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR="$PROJECT_ROOT/backups"
mkdir -p "$BACKUP_DIR"

DB_SOURCE="$PROJECT_ROOT/daimo.db"
MOCKUPS_SOURCE="$PROJECT_ROOT/static/mockups"
LOGS_SOURCE="$PROJECT_ROOT/logs"

DB_BACKUP="$BACKUP_DIR/daimo_$DATE.db"
MOCKUPS_BACKUP="$BACKUP_DIR/mockups_$DATE.tar.gz"
LOGS_BACKUP="$BACKUP_DIR/logs_$DATE.tar.gz"

echo "Backing up: $DATE"

# Backup database (using SQLite backup API for consistency)
if [ -f "$DB_SOURCE" ]; then
    echo "   Database..."
    # Use SQLite's backup command for consistent copy
    sqlite3 "$DB_SOURCE" ".backup '$DB_BACKUP'" 2>/dev/null || cp "$DB_SOURCE" "$DB_BACKUP"
    echo "   Database: $DB_BACKUP ($(du -h "$DB_BACKUP" | cut -f1))"
else
    echo "   Database not found at $DB_SOURCE"
fi

# Backup mockups
if [ -d "$MOCKUPS_SOURCE" ] && [ -n "$(ls -A "$MOCKUPS_SOURCE" 2>/dev/null)" ]; then
    echo "   Mockups..."
    tar -czf "$MOCKUPS_BACKUP" -C "$PROJECT_ROOT/static" mockups
    echo "   Mockups: $MOCKUPS_BACKUP ($(du -h "$MOCKUPS_BACKUP" | cut -f1))"
else
    echo "   No mockups to backup"
fi

# Backup logs
if [ -d "$LOGS_SOURCE" ] && [ -n "$(ls -A "$LOGS_SOURCE" 2>/dev/null)" ]; then
    echo "   Logs..."
    tar -czf "$LOGS_BACKUP" -C "$PROJECT_ROOT" logs
    echo "   Logs: $LOGS_BACKUP ($(du -h "$LOGS_BACKUP" | cut -f1))"
fi

# Rotation: keep 7 daily backups
echo "Rotating backups (keep 7 daily)..."
ls -t "$BACKUP_DIR"/daimo_*.db 2>/dev/null | tail -n +8 | xargs -r rm -f
ls -t "$BACKUP_DIR"/mockups_*.tar.gz 2>/dev/null | tail -n +8 | xargs -r rm -f
ls -t "$BACKUP_DIR"/logs_*.tar.gz 2>/dev/null | tail -n +8 | xargs -r rm -f

echo "Backup complete. Files in $BACKUP_DIR:"
ls -lh "$BACKUP_DIR" | grep -E "daimo_|mockups_|logs_"