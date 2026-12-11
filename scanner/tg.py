import os
import logging
import requests

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")


def notify(message):
    if not TELEGRAM_BOT_TOKEN or not CHAT_ID:
        return
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": CHAT_ID, "text": message},
            timeout=5,
        )
        if not resp.ok:
            logging.warning(f"Telegram notify failed: {resp.status_code} {resp.text}")
    except Exception as e:
        logging.warning(f"Telegram notify error: {type(e).__name__}")
