"""Запуск `codex exec` (подписка ChatGPT)."""
from __future__ import annotations

import asyncio
import json
import os
import tempfile

BIN = os.getenv("CODEX_BIN", "codex")


async def run(prompt: str, workdir: str, *, session: bool = False, resume: str | None = None,
              sandbox: str = "read-only", images: list[str] = (), timeout: float = 300) -> tuple[str, str | None]:
    fd, out = tempfile.mkstemp()
    os.close(fd)
    args = [BIN, "exec", "--skip-git-repo-check", "--sandbox", sandbox, "--color", "never", "-C", workdir,
            "-o", out, "-c", 'web_search="disabled"']
    if not session:
        args.append("--ephemeral")
    elif not resume:
        args.append("--json")
    if resume:
        args += ["resume", resume]
    args += [f"--image={p}" for p in images] + ["-"]
    env = {k: v for k, v in os.environ.items() if k != "HOOK_TOKEN"}
    try:
        proc = await asyncio.create_subprocess_exec(*args, env=env, stdin=-1, stdout=-1, stderr=-1)
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(prompt.encode()), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise RuntimeError("codex: таймаут")
        if proc.returncode:
            raise RuntimeError(f"codex rc={proc.returncode}: {stderr.decode(errors='replace')[-300:]}")
        with open(out, encoding="utf-8") as f:
            text = f.read().strip()
    finally:
        os.unlink(out)
    thread = resume
    if session and not resume:
        thread = next((json.loads(l).get("thread_id") for l in stdout.decode(errors="replace").splitlines()
                       if '"thread.started"' in l), None)
        if not thread:
            raise RuntimeError("codex: нет thread_id")
    return text, thread
