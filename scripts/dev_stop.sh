#!/usr/bin/env bash
# Local development shutdown script

set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

echo "Stopping DaimoArc local development stack..."

# Kill processes by PID files
for pid_file in logs/*.pid; do
    if [ -f "$pid_file" ]; then
        name=$(basename "$pid_file" .pid)
        pid=$(cat "$pid_file")
        if kill -0 "$pid" 2>/dev/null; then
            echo "[STOP] $name (PID: $pid)..."
            kill "$pid"
            sleep 1
            if kill -0 "$pid" 2>/dev/null; then
                echo "   Force killing $name..."
                kill -9 "$pid"
            fi
            echo "   [OK] $name stopped"
        else
            echo "   [WARN] $name (PID: $pid) not running"
        fi
        rm -f "$pid_file"
    fi
done

# Fallback: kill any uvicorn/python processes started by us
pkill -f "uvicorn apps.api.main:app" 2>/dev/null || true
pkill -f "uvicorn apps.mockups.static_server:app" 2>/dev/null || true
pkill -f "python -m apps.scheduler.run" 2>/dev/null || true

echo "[OK] All services stopped."