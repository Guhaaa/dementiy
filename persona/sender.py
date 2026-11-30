"""Интерфейс отправки. Реализация (ручка адаптера) подключается отдельно."""
from __future__ import annotations

from typing import Protocol


class Sender(Protocol):
    async def send(self, chat_id: int, text: str, reply_to: int | None = None) -> int:
        """Отправить text в chat_id ответом на reply_to; вернуть id сообщения."""

    async def react(self, chat_id: int, message_id: int, emoji: str) -> None: ...


class NotImplementedSender:
    async def send(self, chat_id: int, text: str, reply_to: int | None = None) -> int:
        raise NotImplementedError("отправка ещё не подключена")

    async def react(self, chat_id: int, message_id: int, emoji: str) -> None:
        raise NotImplementedError("отправка ещё не подключена")
