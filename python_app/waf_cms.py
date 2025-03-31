import httpx
import json
import time
import re
import logging
import asyncio
import sys
import os
from telegram import Bot
from wafsig import *
from urllib.parse import urlparse
from db_queries import (
    get_exchangers, update_platform_and_waf, insert_history, insert_history_add,
    get_existing_platform_and_waf, update_exchanger_headers, update_history
)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")
CF_PROXY = os.getenv("CF_PROXY")

# Установить уровень логирования для httpx на WARNING (для запросов)
logging.getLogger("httpx").setLevel(logging.WARNING)

# Настройка логирования
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

platform_patterns = {
    "premiumexchanger": re.compile(r"\b(premiumexchanger|premium_session_id|exchanger_premium)\b", re.IGNORECASE),
    "exchanger-cms": re.compile(r"\bexchanger-cms|/public-api-get-software|exchanger_cms\b", re.IGNORECASE)
}

api_patterns = {
    "exchanger-cms": ["/public-api-get-software"],
    "boxexchanger": ["/service/api-docs/_nuxt/_CONFIG.js"],
    "iexexchanger": [r"/dist/main\.[a-f0-9]+\.js"],
    "premiumexchanger": ["/premium_script.js"]
}

# Функция для отправки сообщения в Telegram
async def send_telegram_message(message):
    bot = Bot(token=TELEGRAM_BOT_TOKEN)
    await bot.send_message(chat_id=CHAT_ID, text=message)

# Очищаем url
def clean_url(url):
    parsed_url = urlparse(url)
    return f"{parsed_url.scheme}://{parsed_url.netloc}"

# Проверка на заглушку Cloudflare по содержимому страницы
async def is_cloudflare(headers, content):
    cf_patterns = [
        r"Ray ID: [0-9a-fA-F]{16}",
        r"cf-chl-bypass",
        r"cf_captcha_kind",
        r"<title>.*?(Just a moment|Un momento|Ein Moment|Un instant|Подождите).*?</title>",
        r"(checking your browser|проверка браузера|verificando su navegador|vérification de votre navigateur)",
        r"(DDoS protection by Cloudflare|Cloudflare Ray ID|Cloudflare vérification|Защита Cloudflare)",
    ]
    return any(re.search(pattern, content, re.IGNORECASE) for pattern in cf_patterns)

# Проверка cms по регулярным выражениям
async def check_platform(headers, content):
    """
    Проверка платформы через регулярные выражения, используя только заголовки и контент.
    """
    for platform_name, pattern in platform_patterns.items():
        if pattern.search(headers) or pattern.search(content):
            return platform_name, "header/content match"
    return "Unknown", "no match"

# Проверка cms по api
async def check_api_for_platform(client, url):
    """
    Проверка API для платформы через запросы, включая boxexchanger, exchanger-cms и iEXExchanger.
    """
    for platform, endpoints in api_patterns.items():
        for endpoint in endpoints:
            try:
                api_url = f"{url.rstrip('/')}{endpoint}"
                response = await client.get(api_url)
                if response.status_code != 200:
                    continue

                content = response.text
                if platform == "boxexchanger":
                    match = re.search(r'BASE_URL:"(https?://[^"]+)"', content)
                    if match and clean_url(match.group(1)) == clean_url(url):
                        return "boxexchanger", f"API match ({endpoint})"

                elif platform == "exchanger-cms":
                    try:
                        data = json.loads(content)
                        if isinstance(data.get("result"), list) and len(data["result"]) >= 2:
                            return "exchanger-cms", f"API match ({endpoint})"
                    except json.JSONDecodeError:
                        continue

                elif platform == "premiumexchanger":
                    if "/premium_script.js" in endpoint:
                        if "premium_script.js" in content:
                            return "premiumexchanger", f"API match ({endpoint})"
                        continue

                elif platform == "iexexchanger":
                    match = re.search(api_patterns["iexexchanger"][0], content)
                    if match:
                        js_url = f"{url.rstrip('/')}{match.group()}"
                        js_response = await client.get(js_url)
                        if js_response.status_code == 200:
                            js_content = js_response.text
                            if "iEXExchanger initiated" in js_content or "License agreement for the iEXExchanger" in js_content:
                                return "iexexchanger", f"API match ({endpoint})"

            except httpx.RequestError as e:
                logging.warning(f"Ошибка при запросе к API {url}: {e}")
    return "Unknown", "no match"

# Компиляция WAF-шаблонов из wafsig
waf_patterns = {name: re.compile(sig, re.IGNORECASE) for name, sig in waf_sig.items()}

async def fetch_url(client, id, url, scan_id, retries=2):
    url = clean_url(url)
    domain = urlparse(url).netloc

    for attempt in range(retries):
        try:
            response = await client.get(url)
            content = response.text

            # Обход заглушки Cloudflare
            if await is_cloudflare(response.headers, content):
                logging.info(f"🔒 Обнаружена заглушка Cloudflare на {url}, повторный запрос через прокси...")
                proxy_url = f"{CF_PROXY}/{domain}"
                response = await client.get(proxy_url)
                content = response.text

            # Определяем WAF/CDN
            waf = "Not used"
            for waf_name, pattern in waf_patterns.items():
                if pattern.search(str(response.headers)):
                    waf = waf_name
                    break

            # Определение платформы
            platform, platform_method = await check_platform(str(response.headers), content)
            if platform == "Unknown":
                platform, platform_method = await check_api_for_platform(client, url)

            logging.info(f"✅ {url} → WAF: {waf}, Platform: {platform} (via {platform_method})")

            existing_platform, existing_waf = get_existing_platform_and_waf(id)
            changed_rows = 0

            # Обновление данных, если необходимо
            if existing_platform != platform or existing_waf != waf:
                if existing_platform != platform:
                    insert_history_add(scan_id, id, 'platform', existing_platform, platform)
                    changed_rows += 1
                if existing_waf != waf:
                    insert_history_add(scan_id, id, 'waf_status', existing_waf, waf)
                    changed_rows += 1

                update_platform_and_waf(id, platform, waf)

            headers_data = {
                "headers": dict(response.headers),
                "cookies": {key: value for key, value in response.cookies.items()}
            }
            update_exchanger_headers(id, headers_data)

            return changed_rows

        except httpx.TimeoutException as e:
            logging.warning(f"⚠️  Таймаут при запросе {url}: {e} (попытка {attempt + 1}/{retries})")
        except httpx.RequestError as e:
            logging.warning(f"⚠️  Ошибка при проверке {url}: {e} (попытка {attempt + 1}/{retries})")

    return 0

async def detect_waf_and_platform_and_update(exchangers, scan_id, batch_size=10):
    total_changed_rows = 0

    timeout = httpx.Timeout(10.0, connect=20.0)
    async with httpx.AsyncClient(http2=True, timeout=timeout) as client:
        for i in range(0, len(exchangers), batch_size):
            batch = exchangers[i:i + batch_size]
            tasks = [fetch_url(client, id, url, scan_id) for id, url in batch]
            results = await asyncio.gather(*tasks)

            total_changed_rows += sum(results)

    return total_changed_rows

async def main():
    start_time = time.time()

    exchangers = get_exchangers()
    logging.info(f"🔹  Всего сайтов для проверки: {len(exchangers)}")

    scan_id = insert_history("Sequential WAF and CMS detect")
    logging.info(f"📋  Новое сканирование создано с ID: {scan_id}")

    total_changed_rows = await detect_waf_and_platform_and_update(exchangers, scan_id)

    end_time = time.time()

    update_history(scan_id, total_changed_rows)

    # Отправляем сообщение в Telegram с результатами
    message = (
        f"✅ Все WAF и платформы определены успешно.\n"
        f"📊 Изменено записей: {total_changed_rows}\n"
        f"⏳ Время выполнения: {int(end_time - start_time)} сек."
    )
    await send_telegram_message(message)

if __name__ == '__main__':
    asyncio.run(main())
