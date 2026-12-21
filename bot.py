
import logging
import os
from io import BytesIO

import httpx
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
AUDD_API_TOKEN = os.getenv("AUDD_API_TOKEN")
RENDER_EXTERNAL_URL = os.getenv("RENDER_EXTERNAL_URL")
PORT = int(os.getenv("PORT", "10000"))
AUDD_URL = "https://api.audd.io/"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎵 Hi! Send me an audio file or voice message "
        "and I'll try to identify the song."
    )


async def identify_audio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    media = message.voice or message.audio

    if not media and message.document:
        if (message.document.mime_type or "").startswith("audio/"):
            media = message.document

    if not media:
        await message.reply_text("Please send an audio file or voice message.")
        return

    if not AUDD_API_TOKEN:
        await message.reply_text("Music recognition is not configured yet.")
        return

    if media.file_size and media.file_size > 20 * 1024 * 1024:
        await message.reply_text("Please send an audio file smaller than 20 MB.")
        return

    status = await message.reply_text("🔎 Listening...")

    try:
        tg_file = await context.bot.get_file(media.file_id)
        audio = BytesIO()
        await tg_file.download_to_memory(out=audio)
        audio.seek(0)

        filename = getattr(media, "file_name", None) or "audio_sample"

        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                AUDD_URL,
                data={
                    "api_token": AUDD_API_TOKEN,
                    "return": "spotify,apple_music",
                },
                files={
                    "file": (
                        filename,
                        audio.getvalue(),
                        "application/octet-stream",
                    )
                },
            )
            response.raise_for_status()
            payload = response.json()

        song = payload.get("result")

        if not song:
            await status.edit_text(
                "I couldn't identify this track. Try another sample."
            )
            return

        title = song.get("title", "Unknown title")
        artist = song.get("artist", "Unknown artist")
        result = f"🎵 {title}\n👤 {artist}"

        album = song.get("album")
        if album:
            result += f"\n💿 {album}"

        spotify = (song.get("spotify") or {}).get(
            "external_urls", {}
        ).get("spotify")
        apple = (song.get("apple_music") or {}).get("url")

        if spotify:
            result += f"\n🎧 Spotify: {spotify}"
        if apple:
            result += f"\n🍎 Apple Music: {apple}"

        await status.edit_text(result, disable_web_page_preview=True)

    except Exception:
        logger.exception("Audio identification failed")
        await status.edit_text("Something went wrong. Please try again.")


def main():
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN")
    if not RENDER_EXTERNAL_URL:
        raise RuntimeError("Missing RENDER_EXTERNAL_URL")

    webhook_url = f"{RENDER_EXTERNAL_URL.rstrip('/')}/{TELEGRAM_BOT_TOKEN}"

    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(
        MessageHandler(
            filters.VOICE | filters.AUDIO | filters.Document.AUDIO,
            identify_audio,
        )
    )

    app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path=TELEGRAM_BOT_TOKEN,
        webhook_url=webhook_url,
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
