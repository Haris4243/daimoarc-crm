#!/usr/bin/env bash
# Local development startup script
# Starts: FastAPI dashboard (port 8001), Mockup server (port 8002), APScheduler (background)

set -e

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

echo "Starting DaimoArc local development stack..."

# Check .env exists
if [ ! -f .env ]; then
    echo "[FAIL] .env not found. Copy .env.example and fill in credentials."
    exit 1
fi

# Load .env for BASE_URL etc.
set -a
source .env
set +a

# Default local URLs if not set
export BASE_URL="${BASE_URL:-http://localhost:8001}"
export MOCKUP_BASE_URL="${MOCKUP_BASE_URL:-http://localhost:8002}"

echo "Configuration:"
echo "   BASE_URL         = $BASE_URL"
echo "   MOCKUP_BASE_URL  = $MOCKUP_BASE_URL"

# Detect OS and set venv paths
if [[ "$OSTYPE" == "msys"* ]] || [[ "$OSTYPE" == "win32" ]]; then
    # Windows Git Bash / WSL
    VENV_PYTHON=".venv/Scripts/python.exe"
    VENV_UVICORN=".venv/Scripts/uvicorn.exe"
else
    # Linux / macOS / Unix
    VENV_PYTHON=".venv/bin/python"
    VENV_UVICORN=".venv/bin/uvicorn"
fi

if [ ! -f "$VENV_PYTHON" ] || [ ! -f "$VENV_UVICORN" ]; then
    echo "[FAIL] Virtual environment not found at .venv/"
    echo "   Run: python -m venv .venv && .venv/bin/pip install -r requirements.txt"
    exit 1
fi

# Create data directories
mkdir -p data static/mockups logs

# Run database initialization
echo "[INFO] Initializing database..."
"$VENV_PYTHON" -c "import asyncio; from apps.api.database import init_db; asyncio.run(init_db())"

# Function to start a service in background
start_service() {
    local name="$1"
    local cmd="$2"
    local log_file="logs/${name}.log"
    local pid_file="logs/${name}.pid"

    echo "[START] $name..."
    nohup $cmd >> "$log_file" 2>&1 &
    local pid=$!
    echo $pid > "$pid_file"
    echo "   PID: $pid, Log: $log_file"
    sleep 1
    if kill -0 $pid 2>/dev/null; then
        echo "   [OK] $name started"
    else
        echo "   [FAIL] $name failed (check $log_file)"
        exit 1
    fi
}

# 1. Mockup static file server (port 8002)
# Serves ./static/mockups at /p/<slug>
start_service "mockups" \
    "$VENV_UVICORN apps.mockups.static_server:app --host 0.0.0.0 --port 8002 --log-level info"

# 2. Main dashboard + API (port 8001)
start_service "web" \
    "$VENV_UVICORN apps.api.main:app --host 0.0.0.0 --port 8001 --log-level info --reload"

# 3. APScheduler background jobs (scraping, enrichment, email sending, etc.)
start_service "scheduler" \
    "$VENV_PYTHON -m apps.scheduler.run"

echo ""
echo "All services started!"
echo ""
echo "Dashboard:     $BASE_URL"
echo "Mockups:       $MOCKUP_BASE_URL/p/<slug>"
echo "Health check:  $BASE_URL/health"
echo ""
echo "Logs in: ./logs/"
echo "   - web.log"
echo "   - mockups.log"
echo "   - scheduler.log"
echo ""
echo "To stop: ./scripts/dev_stop.sh"