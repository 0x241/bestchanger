import requests
import sys
import os
import json
import time
import concurrent.futures
from telegram import Bot
from urllib.parse import urlparse
from db_queries import (
    insert_history, update_history, get_existing_exchanger, update_exchanger,
    insert_exchanger, get_existing_rating, update_rating, insert_rating,
    insert_history_add, count_history_changes
)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")
PROXY = os.getenv("PROXY")
API_URL = os.getenv("API_URL")

# Функция для отправки сообщения в Telegram
def send_telegram_message(message):
    bot = Bot(token=TELEGRAM_BOT_TOKEN)
    bot.send_message(chat_id=CHAT_ID, text=message)

def fetch_data():
    try:
        response = requests.get(API_URL, timeout=20)
        response.raise_for_status()
        return response.json()["changers"]
    except requests.RequestException as e:
        print(f"❌ Ошибка при получении данных: {e}")
        sys.exit(1)

def get_real_url(url):
    try:
        session = requests.Session()
        session.proxies = {"http": PROXY, "https": PROXY}
        
        response = session.head(url, allow_redirects=False, timeout=10)
        
        # Проверка на наличие WAF
        if 'cf-ray' in response.headers:
            print("⚠️ Обнаружен Cloudflare WAF! Признак: cf-ray")
            print(f"Заголовки ответа: {response.headers}")

        if 'server' in response.headers and 'cloudflare' in response.headers['server'].lower():
            print("⚠️ Обнаружен Cloudflare в заголовке 'server'.")

        # Проверка на наличие редиректа
        return response.headers.get('Location', url)
    
    except requests.RequestException as e:
        print(f"❌ Ошибка при получении реального URL: {e}")
        return url

def map_to_db_format(exchanger):
    """Преобразует данные из JSON в формат базы данных."""
    # Получаем реальный URL (предпочтительно 'ru', иначе 'en')
    real_url = get_real_url(exchanger["urls"].get("ru") or exchanger["urls"].get("en", ""))

    # Получаем страницу обменника (предпочтительно 'ru', иначе 'en')
    page_url = exchanger["pages"].get("ru") or exchanger["pages"].get("en", "")

    # Данные рейтинга и отзывов
    rating = exchanger.get("rating", 0)
    reviews = exchanger.get("reviews", {})

    return (
        exchanger["id"],
        exchanger["name"],
        real_url,  # Используем реальный URL
        exchanger["reserve"],
        1 if exchanger["active"] else 0,
        page_url,  # Используем страницу обменника
        rating,  # Рейтинг BestChange
        reviews.get("claim", 0),  # Жалобы
        reviews.get("closed", 0),  # Закрытые
        reviews.get("neutral", 0),  # Нейтральные
        reviews.get("positive", 0)  # Положительные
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
        chunk_size = len(exchangers_data) // 5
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