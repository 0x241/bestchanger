import requests
import sys
import os
import time
import concurrent.futures
from telegram import Bot
from urllib.parse import urljoin
from db_queries import (
    insert_history, update_history, get_existing_exchanger, update_exchanger,
    insert_exchanger, get_existing_rating, update_rating, insert_rating,
    insert_history_add,
)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")
PROXY = os.getenv("PROXY")

# Исключаем из результатов биржи bitfinex, bitstamp, gemini, poloniex, cex, kraken, htx, dzengi, hitbtc, okx, coinbase, yobit, binance
EXCLUDED_IDS = {496, 500, 508, 492, 497, 498, 499, 501, 503, 504, 512, 515, 510}

# Функция для отправки сообщения в Telegram
def send_telegram_message(message):
    bot = Bot(token=TELEGRAM_BOT_TOKEN)
    bot.send_message(chat_id=CHAT_ID, text=message)

def changers_url():
    explicit = os.getenv("API_URL")
    if explicit:
        return explicit
    key = os.getenv("BESTCHANGE_API_KEY")
    if not key:
        raise RuntimeError("Set API_URL or BESTCHANGE_API_KEY")
    host = (os.getenv("BESTCHANGE_API_HOST") or "https://bestchange.app").rstrip("/")
    return f"{host}/v2/{key}/changers/ru"


def fetch_data():
    try:
        response = requests.get(changers_url(), timeout=20)
        response.raise_for_status()
        exchangers = response.json()["changers"]
        return [ex for ex in exchangers if isinstance(ex, dict) and ex.get("id") not in EXCLUDED_IDS and "id" in ex]
    except (requests.RequestException, RuntimeError) as e:
        status = getattr(getattr(e, "response", None), "status_code", "")
        print(f"❌ Ошибка при получении данных: {type(e).__name__} {status}")
        sys.exit(1)

# Получаем реальный урл обменника
def get_real_url(url):
    try:
        session = requests.Session()
        if PROXY:
            session.proxies = {"http": PROXY, "https": PROXY}
        
        response = session.head(url, allow_redirects=False, timeout=10)
        if not response.headers.get("Location") and response.status_code in (200, 405):
            response = session.get(url, allow_redirects=False, timeout=10)
        location = response.headers.get("Location")
        return urljoin(url, location) if location else url
    
    except requests.RequestException as e:
        print(f"❌ Ошибка при получении реального URL: {e}")
        return url

def to_int(value, default=0):
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return default


def map_to_db_format(exchanger):
    """Преобразует данные из JSON в формат базы данных."""
    urls = exchanger.get("urls") or {}
    pages = exchanger.get("pages") or {}
    if not isinstance(urls, dict):
        urls = {}
    if not isinstance(pages, dict):
        pages = {}
    reviews = exchanger.get("reviews") or {}
    if not isinstance(reviews, dict):
        reviews = {}

    real_url = get_real_url(urls.get("ru") or urls.get("en") or "")
    page_url = pages.get("ru") or pages.get("en") or ""

    return (
        exchanger["id"],
        exchanger.get("name") or "",
        real_url,
        to_int(exchanger.get("reserve")),
        1 if exchanger.get("active") else 0,
        page_url,
        to_int(exchanger.get("rating")),
        to_int(reviews.get("claim")),
        to_int(reviews.get("closed")),
        to_int(reviews.get("neutral")),
        to_int(reviews.get("positive")),
    )

def update_db_batch(exchangers, scan_id):
    changed_rows = 0
    history_records = []

    for exchanger in exchangers:
        new_record = map_to_db_format(exchanger)
        existing_record = get_existing_exchanger(new_record[0])
        existing_rating = get_existing_rating(new_record[0])

        if existing_record:
            # Поля для сравнения (без id)
            fields = ["name", "url", "reserve", "active", "bestchange_url"]

            # Сравнение записей (исключаем id)
            changes = [(i + 1, old, new) for i, (old, new) in enumerate(zip(existing_record[0:5], new_record[1:6])) if old != new]

            if changes:
                update_exchanger(*new_record[:6])
                changed_rows += 1

                for index, old, new in changes:
                    history_records.append((scan_id, new_record[0], fields[index - 1], old, new))
        else:
            insert_exchanger(*new_record[:6])
            changed_rows += 1

        # Обработка рейтинга
        if existing_rating:
            rating_fields = ["bc_rating", "reviews_claim", "reviews_closed", "reviews_neutral", "reviews_positive"]
            rating_changes = [(i, old, new) for i, (old, new) in enumerate(zip(existing_rating, new_record[6:])) if old != new]

            if rating_changes:
                update_rating(new_record[0], *new_record[6:])

                for index, old, new in rating_changes:
                    history_records.append((scan_id, new_record[0], rating_fields[index], old, new))
        else:
            insert_rating(new_record[0], *new_record[6:])

    # Исправленный вызов insert_history_add
    for record in history_records:
        insert_history_add(*record)

    return changed_rows

def main():
    start_time = int(time.time())

    # Получаем данные из API
    exchangers_data = fetch_data()
    scan_id = insert_history("Add OR Change main Exchange Data")

    # Обновление данных с использованием потоков
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        workers = 5
        chunk_size = max(1, (len(exchangers_data) + workers - 1) // workers)
        futures = [
            executor.submit(update_db_batch, exchangers_data[i:i + chunk_size], scan_id)
            for i in range(0, len(exchangers_data), chunk_size)
        ]

        total_changed_rows = sum(future.result() for future in concurrent.futures.as_completed(futures))

    update_history(scan_id, total_changed_rows)

    # Отправляем сообщение в Telegram с результатами
    message = (
        f"✅ Все обменники обновлены успешно.\n"
        f"📊 Изменено записей: {total_changed_rows}\n"
        f"⏳ Время выполнения: {int(time.time() - start_time)} сек."
    )
    send_telegram_message(message)

if __name__ == "__main__":
    main()