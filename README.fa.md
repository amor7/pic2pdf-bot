# Telegram Images to PDF Bot

**[English](README.md)**

ربات تلگرامی برای تبدیل چند تصویر ارسالی کاربر به یک فایل PDF، **بدون هیچ افت کیفیتی**.

## امکانات
- دریافت عکس‌های معمولی تلگرام و فایل‌های تصویری (JPEG، PNG، HEIC آیفون، WebP و ...)
- بدون افت کیفیت: JPEG و PNG بایت‌به‌بایت داخل PDF قرار می‌گیرند و بقیه فرمت‌ها بدون اتلاف ذخیره می‌شوند
- رعایت چرخش عکس (EXIF) و حفظ شفافیت PNG
- اگر PDF از سقف ۵۰ مگابایت تلگرام بزرگ‌تر شود، به چند بخش تقسیم می‌شود (نه فشرده‌سازی)
- دکمه ساخت PDF و دکمه پاک کردن لیست تصاویر
- حفظ ترتیب دریافت تصاویر

> 💡 تلگرام عکس‌هایی که به‌صورت **Photo** فرستاده می‌شوند را خودش فشرده می‌کند.
> برای کیفیت کامل، عکس‌ها را به‌صورت **File** بفرستید.

## اجرا در اوبونتو

```bash
git clone https://github.com/amor7/pic2pdf-bot.git
cd pic2pdf-bot
cp .env.example .env
nano .env          # توکن ربات را بنویس
chmod +x run_bot.sh install_service.sh
```

### اجرای ساده
```bash
./run_bot.sh
```
بار اول خودش محیط مجازی (`.venv`) را می‌سازد و پکیج‌ها را نصب می‌کند.
اگر خطای `venv` گرفتی: `sudo apt install python3-venv`

### اجرا به‌صورت سرویس (همیشه روشن، بعد از ریبوت هم بالا می‌آید)
```bash
sudo ./install_service.sh
```
- لاگ‌ها: `journalctl -u pic2pdf-bot -f`
- ری‌استارت: `sudo systemctl restart pic2pdf-bot`
- توقف: `sudo systemctl stop pic2pdf-bot`

## اجرا در ویندوز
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

## دستورها
- /start
- /help

## نکته
توکن داخل کد هاردکد نشده و از متغیر محیطی (یا فایل `.env` در لینوکس) خوانده می‌شود. فایل `.env` در گیت قرار نمی‌گیرد.
