import asyncio
import logging
import os
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

import img2pdf
from PIL import Image, ImageOps, UnidentifiedImageError
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import TimedOut
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

try:
    from pillow_heif import register_heif_opener

    register_heif_opener()  # پشتیبانی از HEIC/HEIF آیفون
except ImportError:
    pass

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

SUPPORTED_IMAGE_MIME_PREFIX = "image/"
TEMP_DIR = Path(tempfile.gettempdir()) / "telegram_pdf_bot"
CHUNK_SIZE = 40            # هر PDF حداکثر ۴۰ تصویر
TELEGRAM_MAX_BYTES = 49 * 1024 * 1024   # ۴۹ مگابایت (کمی زیر سقف ۵۰MB تلگرام)
TELEGRAM_DOWNLOAD_MAX_BYTES = 20 * 1024 * 1024  # ربات‌ها فایل بالای ۲۰MB را نمی‌توانند دانلود کنند
UPLOAD_TIMEOUT = 300       # ثانیه؛ برای ارسال PDF بزرگ روی اینترنت کند
SESSION_TTL = 60 * 60      # سشن‌های بی‌استفاده بعد از یک ساعت پاک می‌شوند
CLEANUP_INTERVAL = 10 * 60
PDF_OVERHEAD_MARGIN = 1024 * 1024  # جای خالی برای سربار ساختار PDF هنگام تقسیم بر اساس حجم

USER_FILTER = filters.UpdateType.MESSAGE  # پیام‌های ویرایش‌شده و پست کانال نادیده گرفته می‌شوند


@dataclass
class UserSession:
    files: List[Path] = field(default_factory=list)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    warned_compressed_photo: bool = False
    last_activity: float = field(default_factory=time.monotonic)


sessions: dict[int, UserSession] = {}


def get_session(user_id: int) -> UserSession:
    if user_id not in sessions:
        sessions[user_id] = UserSession()
    session = sessions[user_id]
    session.last_activity = time.monotonic()
    return session


def temp_path(user_id: int, suffix: str) -> Path:
    return TEMP_DIR / f"{user_id}_{uuid.uuid4().hex}{suffix}"


def cleanup_paths(paths: List[Path]) -> None:
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except Exception as exc:
            logger.warning("Could not delete temp file %s: %s", path, exc)


def reset_session(session: UserSession) -> None:
    cleanup_paths(session.files)
    session.files.clear()


def action_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("ساخت PDF", callback_data="make_pdf")],
            [InlineKeyboardButton("پاک کردن لیست تصاویر", callback_data="clear_images")],
        ]
    )


def safe_suffix(name: str) -> str:
    suffix = Path(name).suffix
    if suffix and len(suffix) <= 10 and suffix[1:].isalnum():
        return suffix.lower()
    return ".img"


def to_rgb(image: Image.Image) -> Image.Image:
    """تبدیل به RGB؛ بخش‌های شفاف به‌جای سیاه، سفید می‌شوند."""
    if image.mode == "RGB":
        return image
    if image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def prepare_image(source_path: Path, user_id: int) -> Path:
    """تصویر را برای PDF آماده می‌کند، بدون هیچ افت کیفیتی.

    JPEG و PNG معمولی همان‌طور که هستند (بایت‌به‌بایت) داخل PDF قرار می‌گیرند.
    فرمت‌هایی که img2pdf مستقیم نمی‌پذیرد (HEIC، WebP، تصاویر شفاف و ...) به PNG
    تبدیل می‌شوند که فشرده‌سازی بدون اتلاف است. مسیر فایل نهایی را برمی‌گرداند.
    """
    with Image.open(source_path) as opened:
        opened.verify()  # فایل خراب یا غیرتصویری اینجا رد می‌شود

    try:
        img2pdf.convert([str(source_path)], rotation=img2pdf.Rotation.ifvalid)
        return source_path
    except Exception:
        pass

    output_path = temp_path(user_id, ".png")
    try:
        with Image.open(source_path) as opened:
            image = to_rgb(ImageOps.exif_transpose(opened))
            image.save(output_path, format="PNG")
    except BaseException:
        cleanup_paths([output_path])
        raise
    return output_path


def build_pdf(image_paths: List[Path], pdf_path: Path) -> None:
    """یک PDF از لیست تصاویر داده‌شده می‌سازد (بدون فشرده‌سازی مجدد تصاویر)."""
    with open(pdf_path, "wb") as f:
        f.write(img2pdf.convert([str(p) for p in image_paths], rotation=img2pdf.Rotation.ifvalid))


def split_into_parts(files: List[Path]) -> List[List[Path]]:
    """تصاویر را به بخش‌هایی تقسیم می‌کند که هم تعدادشان و هم حجمشان از سقف بیشتر نشود."""
    budget = TELEGRAM_MAX_BYTES - PDF_OVERHEAD_MARGIN
    parts: List[List[Path]] = []
    current: List[Path] = []
    current_size = 0
    for path in files:
        size = path.stat().st_size
        if current and (len(current) >= CHUNK_SIZE or current_size + size > budget):
            parts.append(current)
            current, current_size = [], 0
        current.append(path)
        current_size += size
    if current:
        parts.append(current)
    return parts


def build_pdfs(chunk: List[Path], user_id: int) -> List[Path]:
    """از یک بخش PDF می‌سازد؛ اگر از سقف تلگرام بزرگ‌تر شد، بخش را نصف می‌کند (نه کیفیت را).

    اگر حتی یک تصویر تنها هم در سقف جا نشود، ValueError می‌دهد.
    """
    pdf_path = temp_path(user_id, ".pdf")
    try:
        build_pdf(chunk, pdf_path)
        if pdf_path.stat().st_size <= TELEGRAM_MAX_BYTES:
            return [pdf_path]
    except BaseException:
        cleanup_paths([pdf_path])
        raise
    cleanup_paths([pdf_path])
    if len(chunk) == 1:
        raise ValueError("single image exceeds Telegram size limit")
    middle = len(chunk) // 2
    first = build_pdfs(chunk[:middle], user_id)
    try:
        return first + build_pdfs(chunk[middle:], user_id)
    except BaseException:
        cleanup_paths(first)
        raise


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = get_session(update.effective_user.id)
    async with session.lock:
        reset_session(session)
    await update.effective_message.reply_text(
        "سلام! عکس‌ها را یکی‌یکی بفرست. وقتی تمام شد روی دکمه ساخت PDF بزن.",
        reply_markup=action_keyboard(),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "راهنما:\n"
        "1) چند عکس یا فایل تصویری بفرست\n"
        "2) روی دکمه ساخت PDF بزن\n"
        "3) اگر خواستی لیست را پاک کنی، دکمه پاک کردن را بزن\n\n"
        "⚠️ برای تعداد زیاد عکس، چند فایل PDF جداگانه ارسال می‌شود.\n"
        "⚠️ حجم هر فایل حداکثر ۲۰ مگابایت.\n"
        "💡 برای کیفیت کامل، عکس‌ها را به‌صورت File بفرست؛ ربات هیچ کیفیتی از تصویر کم نمی‌کند."
    )


async def handle_image(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user_id = update.effective_user.id
    session = get_session(user_id)

    # قفل به ترتیب ورود آزاد می‌شود، پس ترتیب عکس‌ها حفظ می‌شود
    async with session.lock:
        download_target: Optional[Path] = None
        try:
            if message.photo:
                media = message.photo[-1]
                suffix = ".jpg"
            elif (
                message.document
                and message.document.mime_type
                and message.document.mime_type.startswith(SUPPORTED_IMAGE_MIME_PREFIX)
            ):
                media = message.document
                suffix = safe_suffix(message.document.file_name or "")
            else:
                await message.reply_text("فقط عکس یا فایل تصویری پشتیبانی می‌شود.")
                return

            if media.file_size and media.file_size > TELEGRAM_DOWNLOAD_MAX_BYTES:
                await message.reply_text("حجم این فایل بیشتر از ۲۰ مگابایت است و ربات نمی‌تواند آن را دریافت کند.")
                return

            telegram_file = await media.get_file()
            download_target = temp_path(user_id, suffix)
            await telegram_file.download_to_drive(custom_path=str(download_target))

            prepared_path = await asyncio.to_thread(prepare_image, download_target, user_id)
            if prepared_path == download_target:
                download_target = None  # فایل اصلی نگه داشته می‌شود و نباید پاک شود

            session.files.append(prepared_path)
            count = len(session.files)
            show_photo_hint = bool(message.photo) and not session.warned_compressed_photo
            session.warned_compressed_photo |= show_photo_hint
        except (UnidentifiedImageError, Image.DecompressionBombError):
            await message.reply_text("این فایل یک تصویر معتبر یا پشتیبانی‌شده نیست.")
            return
        except Exception:
            logger.exception("Error while handling image for user %s", user_id)
            await message.reply_text("در پردازش تصویر خطایی رخ داد. دوباره تلاش کن.")
            return
        finally:
            if download_target:
                cleanup_paths([download_target])

    text = f"✅ تصویر ذخیره شد. تعداد تصاویر: {count}"
    if show_photo_hint:
        text += (
            "\n\nℹ️ تلگرام عکس‌هایی که به‌صورت Photo فرستاده می‌شوند را خودش فشرده می‌کند. "
            "برای کیفیت کامل، عکس‌ها را به‌صورت File (بدون فشرده‌سازی) بفرست."
        )
    await message.reply_text(text, reply_markup=action_keyboard())


async def handle_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    session = get_session(user_id)

    if query.data == "clear_images":
        async with session.lock:
            count = len(session.files)
            reset_session(session)
        await query.message.reply_text(f"{count} فایل موقت پاک شد.")
        return

    if query.data != "make_pdf":
        return

    async with session.lock:
        files = list(session.files)
        session.files.clear()

    if not files:
        await query.message.reply_text("هنوز هیچ تصویری دریافت نشده است.")
        return

    total = len(files)
    await query.message.reply_text(f"⏳ در حال ساخت PDF برای {total} تصویر...")

    generated_pdfs: List[Path] = []
    send_errors = 0

    try:
        # تقسیم بر اساس تعداد و حجم؛ اگر PDF باز هم بزرگ شد بخش نصف می‌شود، کیفیت هرگز کم نمی‌شود
        for chunk in await asyncio.to_thread(split_into_parts, files):
            try:
                generated_pdfs += await asyncio.to_thread(build_pdfs, chunk, user_id)
            except ValueError:
                await query.message.reply_text(
                    "❌ یکی از تصاویر به‌تنهایی از حد مجاز تلگرام (۴۹ مگابایت) بزرگ‌تر است و ارسال نشد."
                )
                send_errors += 1
            except Exception:
                logger.exception("Error building PDF")
                await query.message.reply_text("❌ خطا در ساخت بخشی از PDF.")
                send_errors += 1

        num_parts = len(generated_pdfs)
        for part_idx, pdf_path in enumerate(generated_pdfs, start=1):
            filename = "images.pdf" if num_parts == 1 else f"images_part{part_idx}_of_{num_parts}.pdf"
            caption = "📄 PDF شما آماده است." if num_parts == 1 else f"📄 بخش {part_idx} از {num_parts}"

            try:
                with open(pdf_path, "rb") as pdf_file:
                    await query.message.reply_document(
                        document=pdf_file,
                        filename=filename,
                        caption=caption,
                    )
            except TimedOut:
                # ممکن است فایل رسیده باشد ولی پاسخ تلگرام دیر آمده باشد
                logger.warning("Timed out sending PDF part %d", part_idx)
                await query.message.reply_text(
                    f"⚠️ ارسال بخش {part_idx} طول کشید؛ اگر فایل نرسید دوباره تلاش کن."
                )
                send_errors += 1
            except Exception:
                logger.exception("Error sending PDF part %d", part_idx)
                await query.message.reply_text(f"❌ ارسال بخش {part_idx} با خطا مواجه شد.")
                send_errors += 1

        if send_errors == 0 and num_parts > 1:
            await query.message.reply_text(f"✅ همه {num_parts} بخش با موفقیت ارسال شدند.")
        elif send_errors > 0:
            await query.message.reply_text(f"⚠️ {send_errors} بخش با خطا مواجه شد.")

    finally:
        cleanup_paths(files)
        cleanup_paths(generated_pdfs)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Unhandled error while processing update", exc_info=context.error)


async def cleanup_idle_sessions() -> None:
    while True:
        await asyncio.sleep(CLEANUP_INTERVAL)
        now = time.monotonic()
        for user_id, session in list(sessions.items()):
            if now - session.last_activity > SESSION_TTL and not session.lock.locked():
                reset_session(session)
                del sessions[user_id]
                logger.info("Removed idle session of user %s", user_id)


def remove_stale_temp_files() -> None:
    """فایل‌هایی که از اجرای قبلی ربات (مثلاً بعد از کرش) باقی مانده‌اند را پاک می‌کند."""
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    cleanup_paths([p for p in TEMP_DIR.iterdir() if p.is_file()])


async def post_init(application: Application) -> None:
    application.bot_data["cleanup_task"] = asyncio.create_task(cleanup_idle_sessions())
    logger.info("Bot started successfully")


async def post_shutdown(application: Application) -> None:
    task = application.bot_data.get("cleanup_task")
    if task:
        task.cancel()
    for session in sessions.values():
        reset_session(session)


def main() -> None:
    bot_token = os.getenv("BOT_TOKEN")
    if not bot_token:
        raise RuntimeError("BOT_TOKEN environment variable is not set.")

    remove_stale_temp_files()

    application = (
        Application.builder()
        .token(bot_token)
        .concurrent_updates(True)
        .media_write_timeout(UPLOAD_TIMEOUT)
        .read_timeout(60)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    application.add_handler(CommandHandler("start", start_command, filters=USER_FILTER))
    application.add_handler(CommandHandler("help", help_command, filters=USER_FILTER))
    application.add_handler(CallbackQueryHandler(handle_buttons))
    application.add_handler(
        MessageHandler((filters.PHOTO | filters.Document.IMAGE) & USER_FILTER, handle_image)
    )
    application.add_error_handler(error_handler)

    logger.info("Starting polling...")
    application.run_polling()


if __name__ == "__main__":
    main()
