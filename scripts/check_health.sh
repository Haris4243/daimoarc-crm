#!/bin/bash
# Health check script for DaimoArc CRM
# Can be run manually or via systemd timer/cron

set -e

echo "🏥 DaimoArc Health Check — $(date)"
echo "=================================="

# 1. Check systemd services
echo ""
echo "📋 Service Status:"
for service in daimo-web daimo-jobs caddy; do
    if systemctl is-active --quiet "$service"; then
        echo "  ✅ $service: ACTIVE"
    else
        echo "  ❌ $service: INACTIVE/FAILED"
        systemctl status "$service" --no-pager -n 5
    fi
done

# 2. Check timer
echo ""
echo "⏰ Timer Status:"
systemctl list-timers --all | grep daimo || echo "  No daimo timers found"

# 3. Check disk usage
echo ""
echo "💾 Disk Usage:"
df -h / | tail -1 | awk '{print "  Root: " $3 " / " $2 " (" $5 " used)"}'
df -h /opt/daimo 2>/dev/null | tail -1 | awk '{print "  /opt/daimo: " $3 " / " $2 " (" $5 " used)"}' || echo "  /opt/daimo: not a separate mount"
df -h /var/lib/daimo 2>/dev/null | tail -1 | awk '{print "  /var/lib/daimo: " $3 " / " $2 " (" $5 " used)"}' || echo "  /var/lib/daimo: not a separate mount"

# Warn if > 80%
df -h / | tail -1 | awk '$5+0 > 80 {print "  ⚠️  WARNING: Root disk usage > 80%!"}'

# 4. Check database
echo ""
echo "🗄️ Database:"
if [ -f /var/lib/daimo/daimo.db ]; then
    DB_SIZE=$(du -h /var/lib/daimo/daimo.db | cut -f1)
    echo "  Size: $DB_SIZE"

    # Quick integrity check
    if sqlite3 /var/lib/daimo/daimo.db "PRAGMA integrity_check;" 2>/dev/null | grep -q "ok"; then
        echo "  Integrity: OK"
    else
        echo "  ⚠️  Integrity check failed or DB locked"
    fi

    # Check WAL mode
    WAL_MODE=$(sqlite3 /var/lib/daimo/daimo.db "PRAGMA journal_mode;" 2>/dev/null || echo "unknown")
    echo "  Journal mode: $WAL_MODE"
else
    echo "  ❌ Database not found at /var/lib/daimo/daimo.db"
fi

# 5. Check memory
echo ""
echo "🧠 Memory:"
free -h | awk 'NR==2 {print "  Total: " $2 ", Used: " $3 ", Free: " $4 ", Available: " $7}'

# 6. Check backups
echo ""
echo "💾 Recent Backups:"
ls -lht /opt/daimo/backups/daimo_*.db 2>/dev/null | head -3 | awk '{print "  " $9 " (" $5 ", " $6 " " $7 " " $8 ")"}' || echo "  No database backups found"
ls -lht /opt/daimo/backups/logs_*.tar.gz 2>/dev/null | head -1 | awk '{print "  Logs: " $9 " (" $5 ", " $6 " " $7 " " $8 ")"}' || echo "  No log backups found"

# 7. Check API endpoints (if services running)
echo ""
echo "🌐 API Health (local):"
if systemctl is-active --quiet daimo-web; then
    # Check dashboard
    HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8001/health 2>/dev/null || echo "000")
    if [ "$HTTP_CODE" = "200" ]; then
        echo "  ✅ Dashboard /health: 200 OK"
    else
        echo "  ❌ Dashboard /health: $HTTP_CODE"
    fi

    # Check mockup server
    HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8002/health 2>/dev/null || echo "000")
    if [ "$HTTP_CODE" = "200" ]; then
        echo "  ✅ Mockups /health: 200 OK"
    else
        echo "  ❌ Mockups /health: $HTTP_CODE"
    fi
else
    echo "  ⏭️  daimo-web not running, skipping HTTP checks"
fi

# 8. Check Caddy (if running)
echo ""
echo "🔒 Caddy/HTTPS:"
if systemctl is-active --quiet caddy; then
    echo "  ✅ Caddy running"
    # Check certs exist
    if [ -d /var/lib/caddy/.local/share/caddy/certificates ]; then
        CERT_COUNT=$(find /var/lib/caddy/.local/share/caddy/certificates -name "*.crt" 2>/dev/null | wc -l)
        echo "  Certificates: $CERT_COUNT found"
    fi
else
    echo "  ❌ Caddy not running"
fi

# 9. Check fail2ban
echo ""
echo "🛡️ Fail2ban:"
if systemctl is-active --quiet fail2ban; then
    echo "  ✅ fail2ban running"
    BANNED=$(fail2ban-client status 2>/dev/null | grep -c "Jail list:" || echo "0")
    echo "  Active jails: $BANNED"
else
    echo "  ❌ fail2ban not running"
fi

# 10. Check UFW
echo ""
echo "🛡️ UFW Firewall:"
ufw status | head -10

echo ""
echo "=================================="
echo "Health check complete — $(date)"