# persona

Код без имён. Личность — папка `personas/<имя>`: описание (файлы — в `persona/definition.py`) и `data/` — всё, что она накопила: архивы чатов, вики, поправки и утверждения владельца личности, сессии. Максим — `personas/maxim`. В git попадает только описание Максима, `data/` — никогда.

- `persona.profile build` — профиль из выгрузок Telegram: метрики, обороты, примеры по собеседникам.
  Поле `character` правится руками и переживает пересборку.
- `python3 -m persona.archive import EXPORT.json personas/<имя>/data` — история в архив.
- `persona.engine` — архив, сессии Codex, вики, реакции, черновики.
- `persona.sender.Sender` — интерфейс `send(chat_id, text, reply_to)` и `react(...)`; реализации нет.
- Отправка идёт только через `Engine.approve(draft_id)`: решение за владельцем личности.

Отправитель сообщений — нога `groups` в `capture-tg-adapter` (ветка group-forward).

Вход: `POST /messages`, `Authorization: Bearer $HOOK_TOKEN`, JSON с полями `Incoming`
(chat_id, message_id, user_id, sender, text, date ISO с поясом, reply_to, chat_title, media). Ответ 202.

Переменные: PERSONA_DIR, CHATS, INTERLOCUTORS (id через запятую), HOOK_TOKEN, PORT, WIKI_DAILY_SINCE.

## Запуск бота с любой личностью

1. `personas/<имя>/`: `persona.json` и `system.md` либо `profile.json`
   (`python3 -m persona.profile build personas/<имя>/profile.json EXPORT.json... --uid ID --name ИМЯ`).
2. `mkdir personas/<имя>/data` — до первого запуска, иначе Docker создаст её от root.
3. `env/<имя>.env` по образцу `.env.example`: свой токен бота. Не в папке личности: её видит Codex.
4. `PERSONA=<имя> ENV_FILE=env/<имя>.env docker compose -p <имя> up -d --build`

Без `PERSONA` compose запускает `maxim`.

Перенос данных из старого тома: остановить бота, `docker compose build`,
`./migrate-data dementiy_bot-data maxim`, запустить. Том остаётся резервом.
