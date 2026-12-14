#!/bin/bash
# DaimoArc installation script for Oracle VM
# Run as daimo user: bash scripts/install_daimo.sh

set -e

PROJECT_ROOT="/opt/daimo"
cd "$PROJECT_ROOT"

echo "[INFO] Installing DaimoArc CRM..."

# 1. Create virtual environment
echo "[INFO] Creating Python virtual environment..."
python3.12 -m venv "$PROJECT_ROOT/venv"
"$PROJECT_ROOT/venv/bin/pip" install --upgrade pip setuptools wheel

# 2. Install Python dependencies
echo "[INFO] Installing Python dependencies..."
"$PROJECT_ROOT/venv/bin/pip" install -r requirements.txt

# 3. Set up .env file
echo "[INFO] Setting up environment configuration..."
if [ ! -f "$PROJECT_ROOT/.env" ]; then
    cp "$PROJECT_ROOT/.env.example" "$PROJECT_ROOT/.env"
    echo "   Created .env from .env.example - EDIT IT with real credentials!"
    echo "   Required: SMTP/IMAP credentials, LLM API keys, Telegram bot token"
else
    echo "   .env already exists, skipping..."
fi

# 4. Create required directories
echo "[INFO] Creating required directories..."
mkdir -p "$PROJECT_ROOT/data" "$PROJECT_ROOT/logs" "$PROJECT_ROOT/static/mockups" "$PROJECT_ROOT/backups"
chmod 750 "$PROJECT_ROOT/data" "$PROJECT_ROOT/logs" "$PROJECT_ROOT/static/mockups" "$PROJECT_ROOT/backups"

# 5. Run database migrations
echo "[INFO] Running database migrations..."
"$PROJECT_ROOT/venv/bin/alembic" upgrade head

# 6. Initialize database (creates tables, seeds cities, etc.)
echo "[INFO] Initializing database..."
"$PROJECT_ROOT/venv/bin/python" -c "
import asyncio
from apps.api.database import init_db
asyncio.run(init_db())
"

# 7. Set permissions
echo "[INFO] Setting permissions..."
chmod 600 "$PROJECT_ROOT/.env" 2>/dev/null || true

echo "[OK] Installation complete!"
echo ""
echo "Next steps:"
echo "  1. Edit .env with all credentials: vim $PROJECT_ROOT/.env"
echo "  2. Copy systemd services: sudo cp $PROJECT_ROOT/scripts/daimo-*.service /etc/systemd/system/"
echo "  3. Copy timer: sudo cp $PROJECT_ROOT/scripts/daimo-backup.timer /etc/systemd/system/"
echo "  4. Copy Caddyfile: sudo cp $PROJECT_ROOT/docs/Caddyfile /etc/caddy/Caddyfile"
echo "  5. Reload systemd: sudo systemctl daemon-reload"
echo "  6. Start services: sudo systemctl enable --now daimo-web daimo-jobs daimo-backup.timer"
echo "  7. Check Caddy: sudo systemctl reload caddy"
echo "  8. Verify: systemctl status daimo-web daimo-jobs caddy"
echo ""
echo "After DNS A records point to this VM, Caddy will auto-provision TLS certs."