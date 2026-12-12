# BestChanger

Сканер обменников BestChange: список, платформа, WAF, DNS и ASN. Один и тот же пакет `scanner` работает локально и как функция Vercel `api/run.py`. База — Postgres.

## Переменные

| Переменная | Кто задаёт | Зачем |
| --- | --- | --- |
| `BESTCHANGE_API_KEY` | человек | ключ BestChange |
| `DATABASE_URL` | человек на Vercel, локально подставляется сама | Postgres. На Vercel — Supabase pooler, transaction mode, порт 6543, `sslmode=require` |
| `RUN_SECRET` | генерируется | Bearer-секрет для `GET /api/run` |
| `TELEGRAM_BOT_TOKEN`, `CHAT_ID` | необязательно, оба сразу | уведомления |
| `PROXY` | необязательно | прокси для редиректов BestChange |
| `CF_PROXY` | необязательно | прокси для проверок WAF/CMS |
| `RESCAN_HOURS` | необязательно, иначе 0 | не повторять WAF или DNS, если своя проверка свежее N часов |

Хост API (`https://bestchange.app`) и лимит HTTP-вызова (270 с) заданы в коде. Пустая необязательная переменная выключает функцию.

## Локально

```bash
python -m scanner env
docker compose up -d
python -m scanner
```

`python -m scanner env` приводит `.env` к этому контракту: сохраняет уже записанные секреты, выкидывает старые имена, дописывает локальный `DATABASE_URL` и `RUN_SECRET`. Значения в консоль не печатает.

`python -m scanner` сам накатывает `sql/schema.sql`, затем выполняет `scan`, `waf` и `dns` до конца списка. WAF и DNS идут только по обменникам с `active = 1`. Смена `active` с 1 на 0 пишется в `history_add` на стадии списка. Одна стадия: `python -m scanner scan`. Только схема: `python -m scanner migrate`. Та же команда migrate накатывает схему на Supabase, если в `.env` лежит его `DATABASE_URL`.

Локальный Postgres: пользователь, пароль и база `bestchanger`, порт `5432`.

Образ в `Dockerfile` собирает тот же код. Запуск: передать `--env-file .env` и `DATABASE_URL` с хостом базы, видимым из контейнера.

## Vercel

В Project → Settings → Environment Variables задать `DATABASE_URL`, `BESTCHANGE_API_KEY` и `RUN_SECRET` (скопировать из локального `.env` или сгенерировать ещё раз через `python -m scanner env`). Необязательные переменные — по желанию.

Схему накатить один раз: `python -m scanner migrate` с Supabase URL в `.env`, либо выполнить `sql/schema.sql` в SQL Editor.

Деплой: `vercel --prod` или привязка репозитория. Ручка `api/run.py`, `maxDuration` 300.

```bash
curl -H "Authorization: Bearer $RUN_SECRET" \
  "https://<app>.vercel.app/api/run?stage=all"
```

`stage`: `all`, `scan`, `waf`, `dns`. Прогресс пишется в `scan_state`, следующий вызов продолжает с места остановки. На Hobby cron Vercel доступен раз в день, поэтому расписание удобнее внешним триггером с тем же curl. ASN определяется через Team Cymru DNS, отдельная база GeoIP не нужна.
