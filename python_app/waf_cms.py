import httpx
import asyncio
import json
import time
import re
from wafsig import*
from urllib.parse import urlparse
from db_queries import (
    get_exchangers, update_platform_and_waf, insert_history, insert_history_add,
    get_existing_platform_and_waf, update_exchanger_headers, update_history
)

platform_patterns = {
    "premiumexchanger": re.compile(r"\bpremium(?:_session|exchanger)?\b", re.IGNORECASE),
    "exchanger-cms": re.compile(r"\bexchanger-cms|/public-api-get-software|exchanger_cms\b", re.IGNORECASE)
}

api_patterns = {
    "exchanger-cms": ["/public-api-get-software"],
    "boxexchanger": ["/service/api-docs/_nuxt/_CONFIG.js"],
    "iexexchanger": [r"/dist/main\.[a-f0-9]+\.js"]
}

def clean_url(url):
    parsed_url = urlparse(url)
    return f"{parsed_url.scheme}://{parsed_url.netloc}"

async def check_platform(headers, content):
    """
    Проверка платформы через регулярные выражения, используя только заголовки и контент.
    """
    for platform_name, pattern in platform_patterns.items():
        if pattern.search(headers) or pattern.search(content):
            return platform_name
    return "Unknown"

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
                        return "boxexchanger"
                        continue

                elif platform == "exchanger-cms":
                    try:
                        data = json.loads(content)
                        if isinstance(data.get("result"), list) and len(data["result"]) >= 2:
                            return "exchanger-cms"
                    except json.JSONDecodeError:
                        continue

                elif platform == "iexexchanger":
                    match = re.search(api_patterns["iexexchanger"][0], content)
                    if match:
                        js_url = f"{url.rstrip('/')}{match.group()}"
                        js_response = await client.get(js_url)
                        if js_response.status_code == 200:
                            js_content = js_response.text
                            if ("iEXExchanger initiated" in js_content or
                                "License agreement for the iEXExchanger" in js_content):
                                return "iexexchanger"


            except httpx.RequestError as e:
                print(f"⚠️ Ошибка при запросе к API {url}: {e}")

    return "Unknown"

# Компиляция WAF-шаблонов из wafsig
waf_patterns = {name: re.compile(sig, re.IGNORECASE) for name, sig in waf_sig.items()}

async def fetch_url(client, id, url, scan_id, retries=3):
    url = clean_url(url)

    for attempt in range(retries):
        try:
            response = await client.get(url)
            content = response.text

            # Определяем WAF/CDN через wafsig
            waf = "Not used"
            for waf_name, pattern in waf_patterns.items():
                if pattern.search(str(response.headers)):
                    waf, method = waf_name, "WAF"
                    break

            platform = await check_platform(str(response.headers), content)

            if platform == "Unknown":
                platform = await check_api_for_platform(client, url)

            print(f"✅ {url} → WAF: {waf}, Platform: {platform}")

            # Обновление данных в базе
            existing_platform, existing_waf = get_existing_platform_and_waf(id)
            changed_rows = 0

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

        except httpx.RequestError as e:
            print(f"⚠️ Ошибка при проверке {url} (попытка {attempt + 1}/{retries}): {e}")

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
    print(f"🔹 Всего сайтов для проверки: {len(exchangers)}")

    scan_id = insert_history("Sequential WAF and CMS detect")
    print(f"📋 Новое сканирование создано с ID: {scan_id}")

    total_changed_rows = await detect_waf_and_platform_and_update(exchangers, scan_id)

    end_time = time.time()

    update_history(scan_id, total_changed_rows)

    print(f"✅ Все WAF и платформы определены успешно.")
    print(f"📊 Изменено записей: {total_changed_rows}")
    print(f"⏳ Время выполнения: {int(end_time - start_time)} сек.")

if __name__ == '__main__':
    asyncio.run(main())