"""Личность — папка personas/<имя>; имён в коде нет.

    persona.json   name, uid, full_name, gender (m|f), cases {gen, dat, prep}, aliases (обращение к боту),
                   mentions (упоминание, только повышает score), interests (строка целиком),
                   top_interlocutors, tech_keywords, rules
    system.md      промпт целиком; без него он строится из profile.json
    profile.json   манера и примеры из выгрузок (persona.profile build)
    phrases.json, quotes.json   словари подсказок
    task.md, extract.md, overrides.md, wiki.md, safety.md, wiki_intro.md, wiki_self.md
                   замена общих текстов из persona/templates

Подстановки: {{nom}} {{gen}} {{dat}} {{prep}} {{full}} {{sam}} {{samogo}} {{ego}} {{dal}}
{{interests}} {{safety}} {{wiki_intro}} {{wiki_self}}. Неизвестная — ошибка при запуске.
"""
from __future__ import annotations

import dataclasses
import json
import os
import re

from .profile import Profile
from .style import FilmQuote, PhraseCue

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
FIELDS = {"name", "uid", "full_name", "gender", "cases", "aliases", "mentions", "interests",
          "top_interlocutors", "tech_keywords", "rules"}
FORMS = {
    "m": {"sam": "сам", "samogo": "самого", "ego": "его", "dal": "дал"},
    "f": {"sam": "сама", "samogo": "самой", "ego": "её", "dal": "дала"},
    "": {"sam": "сам(а)", "samogo": "самого (самой)", "ego": "его (её)", "dal": "дал(а)"},
}
WIKI_INTRO = (
    "Это память бота, который готовит реплики в манере человека по имени {{full}}. Вики ведёшь ты.\n"
    "Бот читает её перед ответом, чтобы понимать, кто есть кто, что происходило в чатах\n"
    "и какие слова и обещания давал этот человек. Его Telegram id: {{uid}}.")
WIKI_SELF = "- `self.md` — {{full}}: позиции по темам, отношения с людьми, обещания (где, когда, кому)."
_HOLE = re.compile(r"\{\{(\w+)\}\}")


@dataclasses.dataclass
class Persona:
    name: str
    cases: dict[str, str]
    system: str
    task: str
    extract: str
    wiki_rules: str
    safety: str
    overrides_heading: str
    overrides_intro: str
    call: re.Pattern                # обращение к боту: ответ обязателен
    address: re.Pattern             # обращение по имени: повышает score
    phrases: tuple[PhraseCue, ...]
    quotes: tuple[FilmQuote, ...]
    top_interlocutors: set[str]
    tech_keywords: list[str]
    uid: int | None
    profile: Profile | None
    data_dir: str                   # память, поправки, архивы, сессии, вики


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return None


def _any(patterns: list[str]) -> re.Pattern:
    return re.compile("|".join(f"(?:{p})" for p in patterns) or r"(?!)", re.I)


def load(path: str | None = None) -> Persona:
    path = path or os.getenv("PERSONA_DIR", "")
    if not path:
        raise ValueError("Не задана личность: PERSONA_DIR=personas/<имя>")
    if not os.path.isabs(path):
        path = os.path.join(ROOT, path)
    config = json.loads(_read(os.path.join(path, "persona.json")) or "{}")
    if unknown := set(config) - FIELDS:
        raise ValueError(f"persona.json: неизвестные поля {sorted(unknown)}")
    profile = None
    if os.path.exists(p := os.path.join(path, "profile.json")):
        profile = Profile.load(p)
        if rules := config.get("rules"):
            profile.character = "\n".join(filter(None, [profile.character, *(f"- {r}" for r in rules)]))
    name = config.get("name") or (profile.name if profile else "")
    if not name:
        raise ValueError(f"{path}: нет ни persona.json с name, ни profile.json")
    uid = config.get("uid") or (profile.uid if profile else None)
    cases = {"nom": name, "gen": name, "dat": name, "prep": name, **config.get("cases", {})}
    values = {
        **cases, **FORMS[config.get("gender", "")], "full": config.get("full_name") or name,
        "uid": str(uid or "неизвестен"), "interests": config.get("interests") or "Интересы: по истории чата и вики.",
    }

    def fill(text: str) -> str:
        return _HOLE.sub(lambda m: values[m.group(1)], text)

    def text(part: str, default: str | None = None) -> str:
        own = _read(os.path.join(path, f"{part}.md"))
        return fill(own if own is not None else default or _read(os.path.join(TEMPLATES, f"{part}.md")))

    values["safety"] = text("safety")
    values["wiki_intro"], values["wiki_self"] = text("wiki_intro", WIKI_INTRO), text("wiki_self", WIKI_SELF)
    heading, intro = text("overrides").split("\n", 1)
    system = _read(os.path.join(path, "system.md"))
    if system is None and profile is None:
        raise ValueError(f"{path}: нужен system.md или profile.json")
    if system is not None and "{{safety}}" not in system:
        raise ValueError(f"{path}/system.md: нет {{{{safety}}}}")
    aliases = config.get("aliases") or [rf"(?<![\w@]){re.escape(name)}\b"]
    phrases = json.loads(_read(os.path.join(path, "phrases.json")) or "[]")
    quotes = json.loads(_read(os.path.join(path, "quotes.json")) or "[]")
    return Persona(
        name=name, cases=cases, task=text("task"), extract=text("extract"), wiki_rules=text("wiki"),
        safety=values["safety"], overrides_heading=heading, overrides_intro=intro,
        system=fill(system) if system is not None
        else "\n".join([profile.system_prompt(), values["safety"]]),
        call=_any(aliases), address=_any([*config.get("mentions", []), *aliases]),
        phrases=tuple(PhraseCue(**{**x, "trigger_patterns": tuple(x.get("trigger_patterns", ()))}) for x in phrases),
        quotes=tuple(FilmQuote(**x) for x in quotes),
        top_interlocutors={x.lower() for x in config.get("top_interlocutors", [])},
        tech_keywords=config.get("tech_keywords", []), uid=uid, profile=profile,
        data_dir=os.path.join(path, "data"),
    )
