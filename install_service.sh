#!/usr/bin/env bash
# نصب ربات به‌عنوان سرویس systemd روی اوبونتو (بعد از ریبوت خودکار اجرا می‌شود و اگر کرش کرد دوباره بالا می‌آید).
# استفاده: sudo ./install_service.sh
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "این اسکریپت را با sudo اجرا کن: sudo ./install_service.sh"
  exit 1
fi

APP_DIR="$(dirname "$(readlink -f "$0")")"
SERVICE_NAME="pic2pdf-bot"
RUN_USER="${SUDO_USER:-root}"

if [ ! -f "$APP_DIR/.env" ]; then
  echo "فایل $APP_DIR/.env وجود ندارد. اول آن را بساز:"
  echo "  cp .env.example .env && nano .env"
  exit 1
fi
chmod 600 "$APP_DIR/.env"
chown "$RUN_USER" "$APP_DIR/.env"

apt-get update
apt-get install -y python3 python3-venv python3-pip

sudo -u "$RUN_USER" python3 -m venv "$APP_DIR/.venv"
sudo -u "$RUN_USER" "$APP_DIR/.venv/bin/python" -m pip install --upgrade pip
sudo -u "$RUN_USER" "$APP_DIR/.venv/bin/python" -m pip install -r "$APP_DIR/requirements.txt"

cat > "/etc/systemd/system/$SERVICE_NAME.service" <<EOF
[Unit]
Description=Telegram images to PDF bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$RUN_USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=$APP_DIR/.venv/bin/python $APP_DIR/bot.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now "$SERVICE_NAME"
systemctl --no-pager status "$SERVICE_NAME" || true

echo
echo "نصب شد. لاگ‌ها:   journalctl -u $SERVICE_NAME -f"
echo "ری‌استارت:      sudo systemctl restart $SERVICE_NAME"
