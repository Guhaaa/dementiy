"""python3 -m persona serve|wiki|drafts   (настройки — переменные окружения, см. README)"""
from __future__ import annotations

import asyncio
import hmac
import json
import os
import sys
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from .engine import Engine, Incoming
from .profile import Profile
from .sender import NotImplementedSender


def ids(name: str) -> set[int]:
    return {int(x) for x in os.environ[name].split(",") if x.strip()}


def make_engine() -> Engine:
    root = os.environ["PERSONA_DIR"]
    return Engine(Profile.load(os.path.join(root, "profile.json")), os.path.join(root, "data"),
                  ids("INTERLOCUTORS"), ids("CHATS"), NotImplementedSender(),
                  os.getenv("WIKI_DAILY_SINCE", date.today().isoformat()))


def serve(engine: Engine, token: str, port: int) -> None:
    loop = asyncio.new_event_loop()

    class Hook(BaseHTTPRequestHandler):
        def do_POST(self):
            auth = self.headers.get("Authorization", "")
            if not hmac.compare_digest(auth.encode(), f"Bearer {token}".encode()):
                return self.reply(401)
            if self.path != "/messages":
                return self.reply(404)
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 1_000_000:
                    return self.reply(413)
                msg = Incoming(**json.loads(self.rfile.read(size)))
            except (ValueError, TypeError):
                return self.reply(400)
            # Codex думает долго: адаптеру отвечаем сразу
            asyncio.run_coroutine_threadsafe(handle(msg), loop)
            self.reply(202)

        def reply(self, code: int):
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    async def handle(msg: Incoming) -> None:
        try:
            if d := await engine.on_message(msg):
                print(f"[DRAFT] {d.id} chat={d.chat_id} reply_to={d.reply_to}", flush=True)
        except Exception as e:
            print(f"[ERROR] {e}", file=sys.stderr, flush=True)

    server = ThreadingHTTPServer((os.getenv("HOST", "127.0.0.1"), port), Hook)
    Thread(target=server.serve_forever, daemon=True).start()
    loop.run_forever()


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in ("serve", "wiki", "drafts"):
        raise SystemExit(__doc__)
    engine = make_engine()
    if cmd == "serve":
        serve(engine, os.environ["HOOK_TOKEN"], int(os.getenv("PORT", "8090")))
    elif cmd == "wiki":
        asyncio.run(engine.update_wiki(date.today().isoformat()))
    else:
        for d in engine.drafts().values():
            print(d.id, d.status, d.reply_to, d.reaction or "", d.text)


if __name__ == "__main__":
    main()
