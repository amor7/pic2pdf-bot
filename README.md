# Telegram Images to PDF Bot

**[فارسی](README.fa.md)**

A Telegram bot that turns the images you send into a single PDF, **without any loss of quality**. The bot's interface is in Persian.

## Features

- Accepts regular Telegram photos and image files (JPEG, PNG, iPhone HEIC, WebP and more)
- Lossless: JPEG and PNG files go into the PDF byte for byte, and other formats are stored without lossy compression
- Respects photo rotation (EXIF) and keeps PNG transparency
- If the PDF is larger than Telegram's 50 MB limit, it is split into parts instead of being compressed
- Buttons to build the PDF and to clear the image list
- Keeps the images in the order they were received

> Telegram compresses images sent as a **Photo**. For full quality, send them as a **File**.

## Run on Ubuntu

```bash
git clone https://github.com/amor7/pic2pdf-bot.git
cd pic2pdf-bot
cp .env.example .env
nano .env          # add your bot token
chmod +x run_bot.sh install_service.sh
```

### Simple run

```bash
./run_bot.sh
```

The first run creates a virtual environment (`.venv`) and installs the packages. If you get a `venv` error, run `sudo apt install python3-venv`.

### Run as a service (always on, starts again after a reboot)

```bash
sudo ./install_service.sh
```

- Logs: `journalctl -u pic2pdf-bot -f`
- Restart: `sudo systemctl restart pic2pdf-bot`
- Stop: `sudo systemctl stop pic2pdf-bot`

## Run on Windows

```bash
python -m pip install -r requirements.txt
```

PowerShell:

```powershell
$env:BOT_TOKEN="YOUR_BOT_TOKEN"
python bot.py
```

cmd:

```cmd
set BOT_TOKEN=YOUR_BOT_TOKEN
run_bot.bat
```

## Commands

- `/start`
- `/help`

## Security

The token is not stored in the code. It is read from an environment variable, or from the `.env` file on Linux. Git ignores the `.env` file.
