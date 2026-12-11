#!/bin/bash
# System hardening script for Oracle Cloud VM
# Run once as root: sudo bash scripts/hardening.sh

set -e

echo "🔒 Starting system hardening..."

# 1. Update system
echo "📦 Updating system packages..."
apt update && apt upgrade -y

# 2. Install required packages
echo "📦 Installing required packages..."
apt install -y ufw fail2ban caddy python3.12 python3.12-venv git sqlite3

# 3. Configure UFW firewall
echo "🛡️ Configuring UFW firewall..."
ufw --force reset
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp comment "SSH"
ufw allow 80/tcp comment "HTTP"
ufw allow 443/tcp comment "HTTPS"
ufw --force enable

# 4. SSH hardening
echo "🔐 Hardening SSH..."
sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin no/' /etc/ssh/sshd_config
sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config
sed -i 's/^#\?PubkeyAuthentication.*/PubkeyAuthentication yes/' /etc/ssh/sshd_config
sed -i 's/^#\?AuthorizedKeysFile.*/AuthorizedKeysFile .ssh\/authorized_keys/' /etc/ssh/sshd_config
sed -i 's/^#\?MaxAuthTries.*/MaxAuthTries 3/' /etc/ssh/sshd_config
sed -i 's/^#\?LoginGraceTime.*/LoginGraceTime 30/' /etc/ssh/sshd_config
sed -i 's/^#\?ClientAliveInterval.*/ClientAliveInterval 300/' /etc/ssh/sshd_config
sed -i 's/^#\?ClientAliveCountMax.*/ClientAliveCountMax 2/' /etc/ssh/sshd_config
echo "AllowUsers daimo" >> /etc/ssh/sshd_config
systemctl reload sshd

# 5. Configure fail2ban
echo "🛡️ Configuring fail2ban..."
cat > /etc/fail2ban/jail.local << 'EOF'
[DEFAULT]
bantime = 3600
findtime = 600
maxretry = 5
backend = systemd

[sshd]
enabled = true
port = ssh
filter = sshd
logpath = /var/log/auth.log
maxretry = 3

[caddy-404]
enabled = true
port = http,https
filter = caddy-404
logpath = /var/log/caddy/*.log
maxretry = 50
findtime = 300
bantime = 3600

[caddy-auth]
enabled = true
port = http,https
filter = caddy-auth
logpath = /var/log/caddy/*.log
maxretry = 10
findtime = 300
bantime = 86400
EOF

cat > /etc/fail2ban/filter.d/caddy-404.conf << 'EOF'
[Definition]
failregex = ^.*"status":404,"method":"(GET|POST|HEAD)".* "remote_ip":"<HOST>"
ignoreregex =
EOF

cat > /etc/fail2ban/filter.d/caddy-auth.conf << 'EOF'
[Definition]
failregex = ^.*"status":401.*"remote_ip":"<HOST>"
            ^.*"status":403.*"remote_ip":"<HOST>"
ignoreregex =
EOF

systemctl enable fail2ban
systemctl restart fail2ban

# 6. Create daimo user (if not exists)
echo "👤 Creating daimo user..."
if ! id "daimo" &>/dev/null; then
    adduser --disabled-password --gecos "" daimo
    # Add to sudoers for limited commands (optional, remove if not needed)
    echo "daimo ALL=(ALL) NOPASSWD: /bin/systemctl reload caddy, /bin/systemctl restart daimo-*" > /etc/sudoers.d/daimo
    chmod 440 /etc/sudoers.d/daimo
fi

# 7. Set up directories and permissions
echo "📁 Setting up directories..."
mkdir -p /var/lib/daimo /opt/daimo/logs /opt/daimo/backups /opt/daimo/static/mockups
chown -R daimo:daimo /var/lib/daimo /opt/daimo
chmod 750 /var/lib/daimo /opt/daimo /opt/daimo/logs /opt/daimo/backups /opt/daimo/static/mockups

# 8. Create log directory for caddy
mkdir -p /var/log/caddy
chown caddy:caddy /var/log/caddy

# 9. Disable unused services
echo "🚫 Disabling unused services..."
systemctl disable --now snapd 2>/dev/null || true
systemctl disable --now bluetooth 2>/dev/null || true

# 10. Kernel parameters (sysctl)
echo "⚙️ Configuring kernel parameters..."
cat > /etc/sysctl.d/99-daimo-hardening.conf << 'EOF'
# Network hardening
net.ipv4.conf.all.rp_filter = 1
net.ipv4.conf.default.rp_filter = 1
net.ipv4.conf.all.accept_source_route = 0
net.ipv4.conf.default.accept_source_route = 0
net.ipv4.conf.all.accept_redirects = 0
net.ipv4.conf.default.accept_redirects = 0
net.ipv4.conf.all.secure_redirects = 0
net.ipv4.conf.default.secure_redirects = 0
net.ipv4.conf.all.send_redirects = 0
net.ipv4.conf.default.send_redirects = 0
net.ipv4.icmp_echo_ignore_broadcasts = 1
net.ipv4.icmp_ignore_bogus_error_responses = 1
net.ipv4.tcp_syncookies = 1
net.ipv6.conf.all.disable_ipv6 = 1
net.ipv6.conf.default.disable_ipv6 = 1
net.ipv6.conf.lo.disable_ipv6 = 1

# Filesystem protection
fs.suid_dumpable = 0
fs.protected_hardlinks = 1
fs.protected_symlinks = 1
EOF
sysctl --system

# 11. Set up automatic security updates
echo "🔄 Configuring unattended upgrades..."
apt install -y unattended-upgrades
cat > /etc/apt/apt.conf.d/50unattended-upgrades << 'EOF'
Unattended-Upgrade::Allowed-Origins {
    "${distro_id}:${distro_codename}-security";
    "${distro_id}:${distro_codename}-updates";
};
Unattended-Upgrade::AutoFixInterruptedDpkg "true";
Unattended-Upgrade::MinimalSteps "true";
Unattended-Upgrade::Remove-Unused-Dependencies "true";
Unattended-Upgrade::Automatic-Reboot "false";
EOF

cat > /etc/apt/apt.conf.d/20auto-upgrades << 'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Download-Upgradeable-Packages "1";
APT::Periodic::AutocleanInterval "7";
APT::Periodic::Unattended-Upgrade "1";
EOF

systemctl enable unattended-upgrades

echo "✅ System hardening complete!"
echo ""
echo "Next steps:"
echo "  1. Add your SSH public key to /home/daimo/.ssh/authorized_keys"
echo "  2. Clone the repo: git clone <repo-url> /opt/daimo"
echo "  3. Run: sudo -u daimo bash /opt/daimo/scripts/install_daimo.sh"
echo "  4. Configure .env with credentials"
echo "  5. Run: sudo -u daimo /opt/daimo/venv/bin/alembic upgrade head"
echo "  6. Install systemd services: cp /opt/daimo/scripts/daimo-*.service /etc/systemd/system/"
echo "  7. Configure Caddy: cp /opt/daimo/docs/Caddyfile /etc/caddy/Caddyfile"
echo "  8. Enable services: systemctl enable --now daimo-web daimo-jobs daimo-backup.timer"