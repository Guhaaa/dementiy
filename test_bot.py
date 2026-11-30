import asyncio
import os
import stat
import tempfile
from types import SimpleNamespace
import unittest

os.environ.setdefault("TELEGRAM_BOT_TOKEN", "123456:TEST")
os.environ.setdefault("PERSONA_DIR", "personas/maxim")
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
os.environ["LLM_PROVIDER"] = "codex"

from persona import bot as maxim_bot  # noqa: E402


class DirectAddressTests(unittest.TestCase):
    def test_username_mention_ignores_case(self):
        self.assertTrue(maxim_bot.is_bot_mentioned("эй @Dementiy_Bot, глянь", "dementiy_bot"))
        self.assertFalse(maxim_bot.is_bot_mentioned("@dementiy_bot2 глянь", "dementiy_bot"))
        self.assertFalse(maxim_bot.is_bot_mentioned("@dementiy_bot", None))

    def test_dementiy_all_cases(self):
        for text in ("Дементий, ты где?", "спроси дементия", "@дементию", "с Дементием", "о дементии"):
            self.assertTrue(maxim_bot.persona.call.search(text), text)

    def test_maxim_is_not_direct_address(self):
        self.assertIsNone(maxim_bot.persona.call.search("Максим, Макс, глянь"))

    def test_direct_response_skips_cooldown(self):
        limiter = maxim_bot.RateLimiter()
        limiter.record_response(-1, 1, cooldown=False)
        self.assertEqual(limiter.can_respond(-1, 1), (True, "ok"))
        self.assertEqual(limiter.daily_count, {-1: 1})
        limiter.record_response(-1, 1)
        self.assertFalse(limiter.can_respond(-1, 1)[0])

    def test_cooldown_and_daily_limit_are_per_chat(self):
        limiter = maxim_bot.RateLimiter()
        limiter.record_response(-1, 1)
        self.assertTrue(limiter.can_respond(-2, 1)[0])
        self.assertTrue(limiter.can_respond(-2, 7)[0])
        for _ in range(maxim_bot.DAILY_LIMIT):
            limiter.record_response(-3, 1, cooldown=False)
        self.assertEqual(limiter.can_respond(-3, 2)[1], f"дневной лимит ({maxim_bot.DAILY_LIMIT})")
        self.assertTrue(limiter.can_respond(-2, 2)[0])


class OwnerTests(unittest.TestCase):
    def test_only_admin_ids_are_owners(self):
        maxim_bot.ADMIN_IDS = {42}
        owner = SimpleNamespace(from_user=SimpleNamespace(id=42))
        stranger = SimpleNamespace(from_user=SimpleNamespace(id=7))
        anonymous = SimpleNamespace(from_user=None)
        self.assertTrue(maxim_bot.is_owner(owner))
        self.assertFalse(maxim_bot.is_owner(stranger))
        self.assertFalse(maxim_bot.is_owner(anonymous))


def _msg(**kw):
    base = dict(reply_to_message=None, quote=None, entities=None, caption_entities=None,
                text=None, caption=None, from_user=None, author_signature=None,
                is_topic_message=False, message_thread_id=None, message_id=1)
    base.update(kw)
    return SimpleNamespace(**base)


class ReplyBlockTests(unittest.TestCase):
    def test_reply_carries_author_text_and_hidden_links(self):
        link = SimpleNamespace(type="text_link", url="https://smart-lab.ru/x")
        original = _msg(message_id=5, text="9 моделей мышления", entities=[link],
                        from_user=SimpleNamespace(id=7, full_name="Roman"))
        block = maxim_bot.reply_block(_msg(text="посмотри", reply_to_message=original))
        self.assertIn("[В ответ на сообщение #5 Roman (id 7)]: 9 моделей мышления", block)
        self.assertIn("https://smart-lab.ru/x", block)

    def test_selected_quote_wins_and_topic_root_is_ignored(self):
        original = _msg(message_id=5, text="длинный текст", from_user=SimpleNamespace(id=7, full_name="R"))
        quoted = _msg(reply_to_message=original, quote=SimpleNamespace(text="кусок"))
        self.assertIn("]: кусок", maxim_bot.reply_block(quoted))
        topic = _msg(reply_to_message=original, is_topic_message=True, message_thread_id=5)
        self.assertEqual(maxim_bot.reply_block(topic), "")


class MediaAndBoostTests(unittest.TestCase):
    def test_unseen_media_is_marked_in_reply(self):
        photo = _msg(message_id=5, photo=[object()], from_user=SimpleNamespace(id=7, full_name="R"))
        self.assertIn("[фото, ты его не видишь]", maxim_bot.reply_block(_msg(reply_to_message=photo)))
        self.assertEqual(maxim_bot.media_kind(_msg(text="просто текст")), "")
        seen = maxim_bot.reply_block(_msg(reply_to_message=photo), {5})
        self.assertIn("[фото, передано тебе картинкой]", seen)

    def test_image_file_takes_largest_photo_and_image_documents(self):
        big = SimpleNamespace(file_id="big")
        self.assertEqual(maxim_bot.image_file(_msg(photo=[SimpleNamespace(file_id="s"), big], document=None)),
                         ("big", ".jpg"))
        png = SimpleNamespace(mime_type="image/png", file_size=1000, file_id="p")
        self.assertEqual(maxim_bot.image_file(_msg(photo=None, document=png)), ("p", ".png"))
        pdf = SimpleNamespace(mime_type="application/pdf", file_size=1000, file_id="d")
        self.assertIsNone(maxim_bot.image_file(_msg(photo=None, document=pdf)))
        self.assertIsNone(maxim_bot.image_file(None))


class ImagesFlagTests(unittest.IsolatedAsyncioTestCase):
    async def test_chat_without_images_downloads_nothing(self):
        from unittest import mock
        names = ("CODEX_IMAGES", "CODEX_IMAGES_OFF_CHATS", "LLM_PROVIDER")
        saved = {n: getattr(maxim_bot, n) for n in names}
        self.addCleanup(lambda: [setattr(maxim_bot, n, v) for n, v in saved.items()])
        maxim_bot.CODEX_IMAGES, maxim_bot.LLM_PROVIDER = True, "codex"
        maxim_bot.CODEX_IMAGES_OFF_CHATS = {-100}
        photo = _msg(message_id=3, photo=[SimpleNamespace(file_id="f")], document=None)
        with mock.patch.object(maxim_bot.bot, "download") as download:
            self.assertEqual(await maxim_bot.download_images(-100, [photo]), {})
            download.assert_not_called()


class HumanDelayTests(unittest.TestCase):
    def test_delay_is_within_bounds(self):
        for _ in range(50):
            self.assertTrue(10 <= maxim_bot.human_delay() <= 15)


class ReactionTests(unittest.TestCase):
    def test_parse_reaction(self):
        self.assertEqual(maxim_bot.parse_reaction("REACT 😁\nSKIP"), ("😁", None, "SKIP"))
        self.assertEqual(maxim_bot.parse_reaction("REACT: ❤️\nСогласен."), ("❤", None, "Согласен."))
        self.assertEqual(maxim_bot.parse_reaction("REACT 👍 #9301\nSKIP"), ("👍", 9301, "SKIP"))
        self.assertEqual(maxim_bot.parse_reaction("REACT 👍#7"), ("👍", 7, ""))
        self.assertEqual(maxim_bot.parse_reaction("REACT 🐸\nтекст"), (None, None, "текст"))
        self.assertEqual(maxim_bot.parse_reaction("Просто ответ"), (None, None, "Просто ответ"))

    def test_react_check_is_rate_limited_per_chat(self):
        maxim_bot._last_react_check.clear()
        self.addCleanup(maxim_bot._last_react_check.clear)
        self.assertTrue(maxim_bot.react_check_ok(-1))
        self.assertFalse(maxim_bot.react_check_ok(-1))
        self.assertTrue(maxim_bot.react_check_ok(-2))


class NeighborsHintTests(unittest.TestCase):
    def test_lists_other_group_archives_only(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            for c in (-100, -200, 555):
                os.makedirs(os.path.join(tmp, "chats", str(c)))
                open(os.path.join(tmp, "chats", str(c), "archive.jsonl"), "w").close()
            with mock.patch.object(maxim_bot, "DATA_DIR", tmp), \
                 mock.patch.object(maxim_bot, "chat_archive", maxim_bot.ChatArchive(tmp)), \
                 mock.patch.dict(maxim_bot.wiki.titles, {"-200": "Баня"}):
                hint = maxim_bot.neighbors_hint(-100)
        self.assertIn("«Баня»:", hint)
        self.assertNotIn("/-100/", hint)
        self.assertNotIn("/555/", hint)


class DeletedMessagesTests(unittest.IsolatedAsyncioTestCase):
    async def test_probe_distinguishes_deleted_and_existing(self):
        from aiogram.exceptions import TelegramBadRequest
        from unittest import mock

        async def react(chat_id, message_id, reaction):
            raise TelegramBadRequest(method=None, message=(
                "Bad Request: message to react not found" if message_id == 1 else "Bad Request: REACTION_EMPTY"))
        with mock.patch.object(maxim_bot.bot, "set_message_reaction", side_effect=react):
            self.assertFalse(await maxim_bot.message_exists(-100, 1))
            self.assertTrue(await maxim_bot.message_exists(-100, 2))

    def test_cited_ids_only_this_chat(self):
        from unittest import mock
        with mock.patch.object(maxim_bot.chat_archive, "link_base", return_value="https://t.me/c/555"):
            text = "было [тут](https://t.me/c/555/12) и https://t.me/c/999/13 и https://t.me/c/555/14"
            self.assertEqual(maxim_bot.cited_ids(-100555, text), {12, 14})

    def test_user_boost_shifts_score(self):
        names = ("USER_TRIGGER_BOOST", "RANDOM_JITTER", "RANDOM_LONGSHOT", "RANDOM_SILENCE")
        saved = {n: getattr(maxim_bot, n) for n in names}
        self.addCleanup(lambda: [setattr(maxim_bot, n, v) for n, v in saved.items()])
        maxim_bot.USER_TRIGGER_BOOST = {977070655: 10}
        maxim_bot.RANDOM_JITTER = maxim_bot.RANDOM_LONGSHOT = maxim_bot.RANDOM_SILENCE = 0
        boosted = maxim_bot.detect_trigger("ок", "Hawaiian Boy", 977070655)
        plain = maxim_bot.detect_trigger("ок", "Кто-то", 1)
        self.assertIn("оверрайд +10", boosted.reasons)
        self.assertEqual(boosted.score - plain.score, 10)


class CodexProviderTests(unittest.TestCase):
    def test_codex_exec_answer_is_read_from_output_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = os.path.join(tmp, "codex")
            with open(fake, "w") as f:
                f.write(
                    "#!/bin/sh\n"
                    'while [ "$1" ]; do [ "$1" = -o ] && out="$2"; shift; done\n'
                    'grep -q "Последняя реплика" && echo "  Т.е. работает.  " > "$out"\n'
                )
            os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
            maxim_bot.CODEX_BIN = fake
            engine = maxim_bot.PersonaResponseEngine()
            answer = asyncio.run(engine._generate_codex("как дела?", [], "system"))
        self.assertEqual(answer, "Т.е. работает.")

    def test_playwright_mcp_only_with_web_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = os.path.join(tmp, "codex")
            with open(fake, "w") as f:
                f.write(
                    "#!/bin/sh\n"
                    'all="$*"; while [ "$1" ]; do [ "$1" = -o ] && out="$2"; shift; done\n'
                    'case "$all" in *mcp_servers.playwright.command*) m=mcp;; *) m=none;; esac\n'
                    'grep -q "browser_navigate" && p=hint || p=nohint\n'
                    'echo "$m $p" > "$out"\n'
                )
            os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
            maxim_bot.CODEX_BIN = fake
            engine = maxim_bot.PersonaResponseEngine()
            with_web = asyncio.run(engine._codex_exec("x", web_search=True))
            without = asyncio.run(engine._codex_exec("x"))
        self.assertEqual(with_web, "mcp hint")
        self.assertEqual(without, "none nohint")

    def test_images_go_right_before_stdin_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = os.path.join(tmp, "codex")
            with open(fake, "w") as f:
                f.write(
                    "#!/bin/sh\n"
                    'all="$*"; while [ "$1" ]; do [ "$1" = -o ] && out="$2"; shift; done\n'
                    'echo "$all" > "$out"\n'
                )
            os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
            maxim_bot.CODEX_BIN = fake
            engine = maxim_bot.PersonaResponseEngine()
            argv, _ = asyncio.run(engine._codex_run(
                "x", tmp, session=True, resume="T", images=["/a.jpg", "/b.png"]))
        self.assertTrue(argv.endswith("resume T --image=/a.jpg --image=/b.png -"), argv)


if __name__ == "__main__":
    unittest.main()
