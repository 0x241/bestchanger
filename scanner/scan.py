import os
import sys
import time
import concurrent.futures
import requests
from urllib.parse import urljoin

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scanner.db import (
    insert_history, update_history, get_existing_exchanger, update_exchanger,
    insert_exchanger, get_existing_rating, update_rating, insert_rating,
    insert_history_add, get_state, set_state,
)
from scanner.tg import notify

API_URL = os.getenv("API_URL")
PROXY = os.getenv("PROXY")

EXCLUDED_IDS = {496, 500, 508, 492, 497, 498, 499, 501, 503, 504, 512, 515, 510}


def fetch_data():
    response = requests.get(API_URL, timeout=20)
    response.raise_for_status()
    exchangers = response.json()["changers"]
    return [ex for ex in exchangers if ex["id"] not in EXCLUDED_IDS]


def get_real_url(url, deadline):
    if not url:
        return url
    if time.time() > deadline:
        return None
    try:
        session = requests.Session()
        if PROXY:
            session.proxies = {"http": PROXY, "https": PROXY}
        response = session.head(url, allow_redirects=False, timeout=5)
        location = response.headers.get("Location")
        return urljoin(url, location) if location else url
    except requests.RequestException:
        return url


def map_to_db_format(exchanger, deadline):
    real_url = get_real_url(
        exchanger["urls"].get("ru") or exchanger["urls"].get("en", ""),
        deadline,
    )
    if real_url is None:
        return None
    page_url = exchanger["pages"].get("ru") or exchanger["pages"].get("en", "")
    rating = exchanger.get("rating", 0)
    reviews = exchanger.get("reviews", {})

    return (
        exchanger["id"],
        exchanger["name"],
        real_url,
        exchanger["reserve"],
        1 if exchanger["active"] else 0,
        page_url,
        rating,
        reviews.get("claim", 0),
        reviews.get("closed", 0),
        reviews.get("neutral", 0),
        reviews.get("positive", 0),
    )


def update_db_batch(records, scan_id):
    changed_rows = 0
    history_records = []

    for new_record in records:
        existing_record = get_existing_exchanger(new_record[0])
        existing_rating = get_existing_rating(new_record[0])
        changed = False

        if existing_record:
            fields = ["name", "url", "reserve", "active", "bestchange_url"]
            changes = [
                (i + 1, old, new)
                for i, (old, new) in enumerate(zip(existing_record[0:5], new_record[1:6]))
                if old != new
            ]
            if changes:
                update_exchanger(*new_record[:6])
                changed = True
                for index, old, new in changes:
                    history_records.append((scan_id, new_record[0], fields[index - 1], old, new))
        else:
            insert_exchanger(*new_record[:6])
            changed = True

        if existing_rating:
            rating_fields = ["bc_rating", "reviews_claim", "reviews_closed", "reviews_neutral", "reviews_positive"]
            rating_changes = [
                (i, old, new)
                for i, (old, new) in enumerate(zip(existing_rating, new_record[6:]))
                if old != new
            ]
            if rating_changes:
                update_rating(new_record[0], *new_record[6:])
                changed = True
                for index, old, new in rating_changes:
                    history_records.append((scan_id, new_record[0], rating_fields[index], old, new))
        else:
            insert_rating(new_record[0], *new_record[6:])

        if changed:
            changed_rows += 1

    for record in history_records:
        insert_history_add(*record)

    return changed_rows


def run(deadline, chunk_size=50):
    start_time = time.time()

    exchangers_data = fetch_data()
    scan_id = insert_history("Add OR Change main Exchange Data")

    last_id = get_state("scan")
    resumed = last_id > 0
    pending = sorted(
        (ex for ex in exchangers_data if ex["id"] > last_id),
        key=lambda ex: ex["id"],
    )
    processed = 0
    total_changed_rows = 0

    while pending and time.time() < deadline:
        batch, pending = pending[:chunk_size], pending[chunk_size:]
        records = []
        deferred = False
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=15)
        try:
            futures = [executor.submit(map_to_db_format, ex, deadline) for ex in batch]
            for f in concurrent.futures.as_completed(futures):
                if time.time() > deadline:
                    for other in futures:
                        other.cancel()
                    deferred = True
                    break
                record = f.result()
                if record is None:
                    deferred = True
                    break
                records.append(record)
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        if deferred:
            pending = batch + pending
            break
        total_changed_rows += update_db_batch(records, scan_id)
        processed += len(records)
        last_id = batch[-1]["id"]
        set_state("scan", last_id)

    completed = not pending
    if completed:
        last_id = 0
        set_state("scan", 0)

    update_history(scan_id, total_changed_rows)

    elapsed = int(time.time() - start_time)
    notify(
        f"✅ Все обменники обновлены успешно.\n"
        f"📊 Обработано: {processed}, изменено записей: {total_changed_rows}\n"
        f"🔁 Завершено полностью: {completed}\n"
        f"⏳ Время выполнения: {elapsed} сек."
    )
    return {
        "scan_id": scan_id,
        "exchangers": len(exchangers_data),
        "processed": processed,
        "changed_rows": total_changed_rows,
        "completed": completed,
        "next_last_id": 0 if completed else last_id,
        "resumed": resumed,
        "elapsed_sec": elapsed,
    }
