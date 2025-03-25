import httpx
import json
import time
import logging
import asyncio
import dns.asyncresolver
import sys
import os
import geoip2.database
import requests
from telegram import Bot
from urllib.parse import urlparse
from db_queries import (
    get_exchangers, insert_history, insert_history_add, update_history,
    get_existing_dns_and_asn, insert_dns_record, insert_asn_record
)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

# Установить уровень логирования для httpx на WARNING (для запросов)
logging.getLogger("httpx").setLevel(logging.WARNING)

# Настройка логирования
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Функция для отправки сообщения в Telegram
async def send_telegram_message(message):
    bot = Bot(token=TELEGRAM_BOT_TOKEN)
    await bot.send_message(chat_id=CHAT_ID, text=message)

def clean_domain(url):
    parsed_url = urlparse(url)
    return parsed_url.netloc

def download_geolite2_asn():
    url = os.getenv("MAXMIND_DB")
    save_path = "./GeoLite2-ASN.mmdb"

    if os.path.exists(save_path):
        os.remove(save_path)

    try:
        response = requests.get(url)
        response.raise_for_status()
        with open(save_path, 'wb') as f:
            f.write(response.content)
        print(f"Файл успешно загружен как {save_path}")
    except Exception as e:
        print(f"Ошибка при скачивании: {e}")

async def get_asn(ip_addresses):
    asns = set()
    try:
        # Открываем базу данных GeoIP2 ASN
        with geoip2.database.Reader('GeoLite2-ASN.mmdb') as reader:
            for ip in ip_addresses:
                try:
                    response = reader.asn(ip)
                    if response.autonomous_system_number:
                        asns.add(f"AS{response.autonomous_system_number} - {response.autonomous_system_organization}")
                except geoip2.errors.AddressNotFoundError:
                    logging.warning(f"ASN не найден для IP: {ip}")
                except Exception as e:
                    logging.error(f"Ошибка при получении ASN для {ip}: {e}")
    except Exception as e:
        logging.error(f"Ошибка при открытии базы данных GeoIP2: {e}")

    return asns if asns else {"Unknown"}

async def get_dns_records(domain):
    record_types = ["A", "AAAA", "CNAME", "MX", "NS", "TXT", "SOA", "PTR", "SRV", "CAA", "SPF", "DS", "DNSKEY", "TLSA", "HINFO", "SSHFP"]
    records = []

    resolver = dns.asyncresolver.Resolver()

    for record_type in record_types:
        try:
            answers = await resolver.resolve(domain, record_type)
            if answers:  # Если есть ответы, добавляем в список
                for answer in answers:
                    records.append((record_type, str(answer)))
        except dns.resolver.NoAnswer:
            # Игнорируем отсутствие ответа на конкретный тип записи
            pass
        except Exception as e:
            # Логируем только другие ошибки
            logging.warning(f"Не удалось получить {record_type} для {domain}: {e}")

    return records

async def process_dns_and_asn(exchanger_id, url, scan_id):
    domain = clean_domain(url)

    # Получаем существующие DNS и ASN записи
    existing_records = get_existing_dns_and_asn(exchanger_id)
    existing_dns_records = {(rec[0], rec[1]) for rec in existing_records} if existing_records else set()
    existing_asns = {rec[1] for rec in existing_records if rec[0] == "ASN"}

    # Получаем DNS записи
    dns_records = await get_dns_records(domain)

    # Сравниваем и обновляем DNS записи
    for record_type, record_value in dns_records:
        if (record_type, record_value) not in existing_dns_records:
            insert_dns_record(exchanger_id, record_type, record_value)
            insert_history_add(scan_id, exchanger_id, record_type, "Not Found", record_value)

    # Получаем все IP из записей A и AAAA
    ip_addresses = {value for record_type, value in dns_records if record_type in ("A", "AAAA")}

    if ip_addresses:
        # Получаем ASN
        asns = await get_asn(ip_addresses)

        # Сравниваем и обновляем ASN
        for asn in asns:
            if asn not in existing_asns:
                insert_asn_record(exchanger_id, asn)
                insert_history_add(scan_id, exchanger_id, "ASN", ", ".join(existing_asns) if existing_asns else "Not Found", asn)

async def detect_asn_and_dns_records_and_update(exchangers, scan_id, batch_size=10):
    total_changed_rows = 0

    for i in range(0, len(exchangers), batch_size):
        batch = exchangers[i:i + batch_size]
        tasks = [process_dns_and_asn(id, url, scan_id) for id, url in batch]
        await asyncio.gather(*tasks)

        total_changed_rows += len(batch)

    return total_changed_rows

async def main():
    start_time = time.time()

    logging.info("📥 Загружаем или обновляем базу данных GeoLite2-ASN.mmdb...")
    download_geolite2_asn()  # Всегда перекачиваем свежую версию базы данных

    exchangers = get_exchangers()
    logging.info(f"🔹  Всего сайтов для проверки: {len(exchangers)}")

    scan_id = insert_history("Sequential DNS records and ASN detect")
    logging.info(f"📋  Новое сканирование создано с ID: {scan_id}")

    total_changed_rows = await detect_asn_and_dns_records_and_update(exchangers, scan_id)

    end_time = time.time()

    update_history(scan_id, total_changed_rows)

    # Отправляем сообщение в Telegram с результатами
    message = (
        f"✅ Все DNS записи и ASN обменников определены успешно.\n"
        f"📊 Изменено записей: {total_changed_rows}\n"
        f"⏳ Время выполнения: {int(end_time - start_time)} сек."
    )
    await send_telegram_message(message)

if __name__ == '__main__':
    asyncio.run(main())
