#!/usr/bin/env bash
# اجرای ربات روی اوبونتو/لینوکس. بار اول venv می‌سازد و پکیج‌ها را نصب می‌کند.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

if [ -z "${BOT_TOKEN:-}" ]; then
  echo "BOT_TOKEN set نشده است."
  echo "فایل .env را بساز (از روی .env.example) یا اجرا کن:"
  echo "  export BOT_TOKEN=YOUR_BOT_TOKEN"
  exit 1
fi

if [ ! -x .venv/bin/python ]; then
  echo "ساخت محیط مجازی پایتون..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi

exec .venv/bin/python bot.py
