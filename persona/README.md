# persona

Ядро на модулях Дементия (`maxim_archive`, `maxim_sessions`, `maxim_wiki`) без имён: личность — данные в `personas/<имя>/` (в git не попадают).

- `persona.profile build` — профиль из выгрузок Telegram: метрики, обороты, примеры по собеседникам.
  Поле `character` правится руками и переживает пересборку.
- `maxim_archive.py import EXPORT.json personas/<имя>/data` — история в архив.
- `persona.engine` — архив, сессии Codex, вики, реакции, черновики.
- `persona.sender.Sender` — интерфейс `send(chat_id, text, reply_to)` и `react(...)`; реализации нет.
- Отправка идёт только через `Engine.approve(draft_id)`: решение за владельцем личности.

Отправитель сообщений — нога `groups` в `capture-tg-adapter` (ветка group-forward).

Вход: `POST /messages`, `Authorization: Bearer $HOOK_TOKEN`, JSON с полями `Incoming`
(chat_id, message_id, user_id, sender, text, date ISO с поясом, reply_to, chat_title, media). Ответ 202.

Переменные: PERSONA_DIR, CHATS, INTERLOCUTORS (id через запятую), HOOK_TOKEN, PORT, WIKI_DAILY_SINCE.
