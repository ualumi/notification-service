# Сервис фоновых задач и уведомлений

Сервис на FastAPI, PostgreSQL, Redis, Celery и Celery Beat.
Принимает задания через REST API, отправляет email/Telegram, выполняет отложенные задания, повторяет временные ошибки и хранит историю попыток.

## Запуск

```bash
cp .env.example .env
docker compose up --build
```

- Swagger UI: http://localhost:8000/docs
- Mailpit: http://localhost:8025

## Пример

```bash
curl -X POST http://localhost:8000/api/v1/tasks \
  -H "Content-Type: application/json" \
  -H "X-API-Key: change-me" \
  -H "Idempotency-Key: welcome-user-42" \
  -d '{"channel":"email","recipient":"user@example.com","subject":"Привет","message":"Добро пожаловать!"}'
```

## API

- `POST` - `/api/v1/tasks` - создать задание
- `GET` - `/api/v1/tasks` - список, пагинация и фильтр по статусу
- `GET` - `/api/v1/tasks/{id}` - статус и история запусков
- `POST` - `/api/v1/tasks/{id}/retry` - вручную повторить задание
- `DELETE` - `/api/v1/tasks/{id}` - отменить ещё не завершённое задание 
- `GET` - `/health` - health check

## Как работает

1. API фиксирует задание в PostgreSQL до отправки сообщения в Redis.
2. Немедленное задание получает статус 'queued' и отправляется worker.
3. Будущее задание остаётся 'pending'. Beat каждые 10 секунд запускает диспетчер.
4. Диспетчер захватывает наступившие строки через 'FOR UPDATE SKIP LOCKED', меняет их
   на 'queued' и ставит в очередь. Он также повторно публикует задания, которые больше
   минуты находятся в 'queued'.
5. Worker создаёт отдельную строку task_runs на каждую попытку.
6. Ошибка повторяется до MAX_RETRIES с задержкой
   RETRY_BASE_SECONDS * 2^retry.
7. После исчерпания попыток задание получает статус 'failed'и его снимок попадает в таблицу 'dead_letters'.