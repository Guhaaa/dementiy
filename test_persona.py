import json, os, tempfile, unittest
from persona.definition import load
from persona.engine import Engine, Incoming
from persona.profile import Profile, build
from persona.sender import NotImplementedSender

P = Profile("N", 1, {"median": 20, "p90": 80, "question": 1, "emoji": 1, "profanity": 0}, [["ну", 2]], [[":)", 1]],
            [["🤣", 1]], [{"to_uid": 7, "prompt": "q7", "reply": "a7"}, {"to_uid": 8, "prompt": "q8", "reply": "a8"}])

class Sink:
    def __init__(self): self.sent = []
    async def send(self, c, t, reply_to=None): self.sent.append((c, t, reply_to)); return 900
    async def react(self, c, m, e): self.sent.append((c, e, m))

class T(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.answer, self.calls = "ответ", []
        async def run(prompt, workdir, **kw):
            self.calls.append((prompt, kw)); return self.answer, "t1"
        self.dir = tempfile.mkdtemp(); self.sink = Sink()
        self.e = Engine(P, self.dir, {7}, {-100}, self.sink, "2026-01-01", run)
    def msg(self, i=1, uid=7, chat=-100):
        return Incoming(chat, i, uid, "X", "привет", "2026-12-01T10:00:00+03:00")
    async def test_only_interlocutor_and_chat(self):
        self.assertIsNone(await self.e.on_message(self.msg(1, 8)))
        self.assertIsNone(await self.e.on_message(self.msg(2, 7, -5)))
        self.assertEqual(self.calls, [])
        self.assertEqual(self.e.archive.ids(-100), {1})
    async def test_draft_is_sent_only_by_approve_and_once(self):
        d = await self.e.on_message(self.msg())
        self.assertEqual(self.sink.sent, [])
        self.assertEqual(await self.e.approve(d.id), 900)
        self.assertEqual(self.sink.sent, [(-100, "ответ", 1)])
        with self.assertRaises(ValueError): await self.e.approve(d.id)
        self.assertEqual(self.e.archive.records(-100)[-1]["uid"], 1)
    async def test_duplicate_skip_and_reaction(self):
        self.answer = "SKIP"
        self.assertIsNone(await self.e.on_message(self.msg()))
        self.assertIsNone(await self.e.on_message(self.msg()))
        self.assertEqual(len(self.calls), 1)
        self.answer = "REACT 🤣\nSKIP"
        d = await self.e.on_message(self.msg(2))
        self.assertEqual((d.text, d.reaction), ("", "🤣"))
    async def test_session_resumes_with_unseen_context(self):
        await self.e.on_message(self.msg(1)); await self.e.on_message(self.msg(2, 8)); await self.e.on_message(self.msg(3))
        self.assertEqual(self.calls[1][1]["resume"], "t1")
        self.assertIn("#2 X", self.calls[1][0]); self.assertNotIn("#1 X", self.calls[1][0])
    async def test_stub_keeps_draft_pending(self):
        d = await self.e.on_message(self.msg()); self.e.sender = NotImplementedSender()
        with self.assertRaises(NotImplementedError): await self.e.approve(d.id)
        self.assertEqual(self.e.drafts()[d.id].status, "pending")
    async def test_wiki_rules_are_for_this_persona(self):
        self.e.wiki.prepare()
        with open(os.path.join(self.e.wiki.root, "AGENTS.md")) as f: text = f.read()
        self.assertIn("N (id 1)", text); self.assertNotIn("{name}", text)
    def test_incoming_is_validated(self):
        for bad in ({"date": "2026-12-01T10:00:00"}, {"message_id": "1"}):
            with self.assertRaises(ValueError):
                Incoming(**{**dict(chat_id=1, message_id=1, user_id=1, sender="", text="", date="2026-12-01T10:00:00+00:00"), **bad})
    def test_prompt_prefers_this_interlocutor(self):
        self.assertIn("a7", P.system_prompt(7, 1)); self.assertNotIn("a8", P.system_prompt(7, 1))
    def test_build_drops_pastes(self):
        m = lambda i, u, t, **k: dict(id=i, type="message", from_id=f"user{u}", text=t, date="2026-01-01", **k)
        path = os.path.join(self.dir, "x.json")
        with open(path, "w") as f:
            json.dump({"messages": [m(1, 7, "вопрос"), m(2, 1, "ну да конечно :)", reply_to_message_id=1),
                                    m(3, 1, "чужое", forwarded_from="Z"), m(4, 1, "1. a\n2. b")]}, f)
        p, dropped = build([path], 1, "N")
        self.assertEqual(p.metrics["messages"], 1); self.assertEqual(dropped, {"пересылка": 1, "вставка": 1})
        self.assertEqual(p.examples[0]["to_uid"], 7)


class Definition(unittest.TestCase):
    def make(self, **config):
        d = tempfile.mkdtemp()
        P.save(os.path.join(d, "profile.json"))
        with open(os.path.join(d, "persona.json"), "w") as f:
            json.dump(config, f)
        return load(d)

    def test_default_is_maxim(self):
        p = load("")
        self.assertIsNone(p.profile)
        self.assertTrue(p.cues and p.call.search("Дементию привет"))

    def test_no_maxim_left_in_texts(self):
        p = self.make(cases={"nom": "Аня", "gen": "Ани", "dat": "Ане"})
        for text in (p.task, p.extract, p.wiki_rules, p.overrides_heading, p.overrides_intro,
                     p.system_prompt("", 7)):
            self.assertNotRegex(text, r"Максим|Дементьев")
        self.assertIn("от имени Ани", p.extract)
        self.assertNotIn("Франции", p.task)

    def test_safety_is_kept_even_with_custom_system(self):
        p = self.make(texts={"system": "Ты Аня."})
        prompt = p.system_prompt("")
        self.assertTrue(prompt.startswith("Ты Аня."))
        self.assertIn("## Безопасность", prompt)

    def test_aliases_and_unknown_fields(self):
        self.assertTrue(self.make(aliases=["ань?ка"]).call.search("Анька, привет"))
        with self.assertRaises(ValueError):
            self.make(alias=["x"])
