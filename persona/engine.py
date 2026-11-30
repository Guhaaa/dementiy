"""Сообщение → архив → (если автор в списке) черновик → approve → Sender.

Черновик отправляет только approve(): его вызывает человек, чьё имя в профиле.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import re
import uuid
from datetime import datetime, timezone

from . import codex
from maxim_archive import ChatArchive, record
from .profile import Profile
from .sender import Sender
from maxim_sessions import SESSION_PREAMBLE, ChatSessions, build_turn
from maxim_wiki import RULES, Wiki

REACT = re.compile(r"^\s*REACT:?[ \t]*([^\s#]+)[ \t]*\n?")
REACT_HINT = ("Можешь поставить реакцию: первой строкой напиши REACT и один смайлик из "
              "👍 ❤ 🔥 😁 🤣 🤔 👌 🗿 😈 👀. Если слов не нужно, дальше напиши SKIP.")


def wiki_rules(p: Profile) -> str:
    """Правила вики Дементия, в которых цель и self.md описывают эту личность."""
    start, end = RULES.index("Это память бота"), RULES.index("## Обязательные сигналы")
    rules = RULES[:start] + (
        f"Это память бота, который готовит реплики в манере человека по имени {p.name} (id {p.uid}).\n"
        "Вики ведёшь ты. Бот читает её перед ответом, чтобы понимать, кто есть кто, что происходило\n"
        f"в чатах и что говорил и обещал {p.name}.\n\n") + RULES[end:]
    old = next(line for line in rules.splitlines() if line.startswith("- `self.md`"))
    return rules.replace(old, f"- `self.md` — {p.name}: позиции по темам, отношения с людьми, обещания (где, когда, кому).")


@dataclasses.dataclass
class Incoming:
    """То, что присылает адаптер."""
    chat_id: int
    message_id: int
    user_id: int
    sender: str
    text: str
    date: str
    reply_to: int | None = None
    chat_title: str = ""
    media: str = ""

    def __post_init__(self):
        if not all(type(v) is int for v in (self.chat_id, self.message_id, self.user_id)):
            raise ValueError("id должны быть числами")
        when = datetime.fromisoformat(self.date)
        if when.tzinfo is None:
            raise ValueError("date нужна с часовым поясом")
        self.date = when.astimezone(timezone.utc).isoformat()


@dataclasses.dataclass
class Draft:
    id: str
    chat_id: int
    reply_to: int
    text: str
    reaction: str | None = None
    status: str = "pending"


class Engine:
    def __init__(self, profile: Profile, data_dir: str, interlocutors: set[int], chats: set[int],
                 sender: Sender, wiki_since: str, run=codex.run):
        self.profile, self.data_dir = profile, os.path.abspath(data_dir)
        self.interlocutors, self.chats, self.sender, self.run = interlocutors, chats, sender, run
        os.makedirs(self.data_dir, exist_ok=True)
        self.archive = ChatArchive(self.data_dir)
        self.sessions = ChatSessions(os.path.join(self.data_dir, "sessions.json"))
        self.wiki = Wiki(self.data_dir, wiki_since, wiki_rules(profile))
        self.drafts_path = os.path.join(self.data_dir, "drafts.json")
        self._lock = asyncio.Lock()

    def drafts(self) -> dict[str, Draft]:
        try:
            with open(self.drafts_path, encoding="utf-8") as f:
                return {k: Draft(**v) for k, v in json.load(f).items()}
        except FileNotFoundError:
            return {}

    def _store(self, d: Draft) -> None:
        all_ = {**self.drafts(), d.id: d}
        tmp = self.drafts_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({k: dataclasses.asdict(v) for k, v in all_.items()}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.drafts_path)

    async def on_message(self, m: Incoming) -> Draft | None:
        if m.chat_id not in self.chats:
            return None
        async with self._lock:
            if m.message_id in self.archive.ids(m.chat_id):
                return None  # повторная доставка
            self.archive.append(m.chat_id, record(m.message_id, m.date, m.sender, m.text, None,
                                                  m.reply_to, m.media, m.user_id))
            self.wiki.set_title(m.chat_id, m.chat_title)
            if m.user_id not in self.interlocutors or not m.text.strip():
                return None
            raw = await self._generate(m)
            reaction = None
            if hit := REACT.match(raw):
                reaction, raw = hit.group(1), raw[hit.end():]
            text = "" if raw.strip() in ("", "SKIP") else raw.strip()
            if not text and not reaction:
                return None
            draft = Draft(uuid.uuid4().hex[:12], m.chat_id, m.message_id, text, reaction)
            self._store(draft)
            return draft

    async def _generate(self, m: Incoming) -> str:
        seen = self.sessions.get(m.chat_id) or {}
        # id выгрузки и живых сообщений идут по одной шкале чата
        context = [{"id": r["id"], "uid": r.get("uid"), "from": r["from"], "text": r["text"]}
                   for r in self.archive.records(m.chat_id)
                   if seen.get("last_id", 0) < r["id"] < m.message_id][-30:]
        workdir = os.path.dirname(self.archive.path(m.chat_id))
        hints = "\n\n".join(filter(None, [REACT_HINT, self._archives_hint(m.chat_id), self.wiki.hint(m.chat_id)]))
        quoted = next((r for r in self.archive.records(m.chat_id) if r["id"] == m.reply_to), None)
        said = f"[Автор: {m.sender} (id {m.user_id})]"
        if quoted:
            said += f" [в ответ {quoted['from']}: {quoted['text'][:300]}]"
        turn = build_turn(context, f"{said} {m.text}", hints)
        text = thread = None
        if seen:
            try:
                text, thread = await self.run(turn, workdir, session=True, resume=seen["thread_id"])
            except RuntimeError:
                text = None
        turns = seen.get("turns", 0) + 1
        if text is None:
            prompt = "\n\n".join([self.profile.system_prompt(m.user_id), SESSION_PREAMBLE, turn])
            text, thread = await self.run(prompt, workdir, session=True)
            turns = 1
        self.sessions.update(m.chat_id, thread_id=thread, turns=turns, last_id=m.message_id)
        return text

    def _archives_hint(self, chat_id: int) -> str:
        paths = [f"- {self.wiki.title(c)}: {self.archive.path(c)}" + (" (этот чат)" if c == chat_id else "")
                 for c in sorted(self.chats) if os.path.exists(self.archive.path(c))]
        return "Архивы чатов, читай по своему усмотрению, файлы не меняй:\n" + "\n".join(paths)

    async def approve(self, draft_id: str, text: str | None = None) -> int | None:
        """Человек утвердил черновик (при желании — с правкой). Повторно не отправляется."""
        async with self._lock:
            draft = self.drafts()[draft_id]
            if draft.status != "pending":
                raise ValueError(f"черновик уже {draft.status}")
            draft.text = draft.text if text is None else text
            draft.status = "sending"  # до отправки: сбой не приведёт к дублю
            self._store(draft)
            try:
                if draft.reaction:
                    await self.sender.react(draft.chat_id, draft.reply_to, draft.reaction)
                sent = await self.sender.send(draft.chat_id, draft.text, draft.reply_to) if draft.text else None
            except NotImplementedError:
                draft.status = "pending"
                self._store(draft)
                raise
            draft.status = "sent"
            self._store(draft)
            if sent is not None:
                self.archive.append(draft.chat_id, record(
                    sent, datetime.now(timezone.utc).isoformat(), self.profile.name, draft.text, None,
                    draft.reply_to, "", self.profile.uid))
            return sent

    async def update_wiki(self, today: str) -> None:
        self.wiki.prepare()

        async def agent(prompt: str, workdir: str) -> str:
            return (await self.run(prompt, workdir, sandbox="workspace-write", timeout=10800))[0]
        chats = {c: self.archive.records(c) for c in self.chats}
        for key, chat_id, recs in self.wiki.pending(chats, today):
            await self.wiki.ingest(chat_id, key, recs, agent)
        await self.wiki.lint_if_due(today, agent)
