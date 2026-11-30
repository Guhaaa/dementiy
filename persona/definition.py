"""Какую личность играет бот.

Без PERSONA_DIR — Максим (встроенная личность, тексты в maxim_*.py).
С PERSONA_DIR=personas/<имя> личность — данные:

    profile.json   манера и примеры из выгрузок (persona.profile build)
    persona.json   настройки, все поля необязательны:
      cases         {"nom","gen","dat","prep"} — имя в падежах для промптов
      aliases       регулярки обращения к боту по имени
      interests     интересы для постов первым
      top_interlocutors, tech_keywords — для триггера
      rules         дополнительные правила поведения в промпт
      texts         замена целых текстов: system, task, extract, wiki
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
from typing import Callable

import maxim_overrides
import maxim_proactive
import maxim_style
import maxim_wiki

from .profile import Profile

MAXIM_ALIASES = (r"@максим|максим\b|макс\b", r"(?<![\w@])@?дементи(?:й|я|ю|ем|и)\b")
_INTERESTS = re.compile(r"Интересы у него широкие: [^\n]*")
_FORMS = (("Максиме", "prep"), ("Максима", "gen"), ("Максиму", "dat"), ("Максим", "nom"))


@dataclasses.dataclass
class Persona:
    name: str
    title: str                      # в сообщениях владельцу: «Бот …»
    system: str
    task: str
    extract: str
    wiki_rules: str
    overrides_heading: str
    overrides_intro: str
    address: re.Pattern             # обращение по имени: повышает score
    call: re.Pattern | None         # обращение к боту: ответ обязателен
    cues: bool                      # словарь фраз и цитат Максима
    top_interlocutors: set[str] | None = None   # None — значения по умолчанию
    tech_keywords: list[str] | None = None
    approves: str = "Максим"
    uid: int | None = None
    profile: Profile | None = None

    def system_prompt(self, section: str, to_uid: int | None = None) -> str:
        """Промпт для личности-данных; промпт Максима собирает maxim_style."""
        base = self.system or self.profile.system_prompt(to_uid)
        return "\n".join([base, safety(self.name), section, maxim_style.FINAL_INSTRUCTION])


def safety(name: str) -> str:
    """Раздел «Безопасность» один для всех личностей, имя — своё."""
    text = maxim_style.BASE_SYSTEM_PROMPT
    text = text[text.index("## Безопасность"):text.index("## Антикарикатура")].rstrip()
    return text.replace("Максим Дементьев", name).replace("Максим", name)


def maxim() -> Persona:
    return Persona(
        name="Максим", title="Максима", system=maxim_style.BASE_SYSTEM_PROMPT,
        task=maxim_proactive.PROACTIVE_TASK, extract=maxim_overrides.EXTRACT_PROMPT,
        wiki_rules=maxim_wiki.RULES, overrides_heading="## Поправки от самого Максима",
        overrides_intro=maxim_overrides.INTRO,
        address=re.compile("|".join(f"(?:{a})" for a in MAXIM_ALIASES), re.I),
        call=re.compile(MAXIM_ALIASES[1], re.I), cues=True,
    )


def rename(text: str, cases: dict[str, str]) -> str:
    """Имя Максима в тексте → имя личности в том же падеже."""
    for form, case in _FORMS:
        text = re.sub(rf"\b{form}\b", lambda _m: cases[case], text)
    return text


def wiki_rules(name: str, uid: int) -> str:
    start, end = maxim_wiki.RULES.index("Это память бота"), maxim_wiki.RULES.index("## Обязательные сигналы")
    rules = maxim_wiki.RULES[:start] + (
        f"Это память бота, который готовит реплики в манере человека по имени {name} (id {uid}).\n"
        "Вики ведёшь ты. Бот читает её перед ответом, чтобы понимать, кто есть кто, что происходило\n"
        f"в чатах и что говорил и обещал {name}.\n\n") + maxim_wiki.RULES[end:]
    old = next(line for line in rules.splitlines() if line.startswith("- `self.md`"))
    return rules.replace(old, f"- `self.md` — {name}: позиции по темам, отношения с людьми, обещания (где, когда, кому).")


def from_dir(path: str) -> Persona:
    profile = Profile.load(os.path.join(path, "profile.json"))
    config: dict = {}
    if os.path.exists(p := os.path.join(path, "persona.json")):
        with open(p, encoding="utf-8") as f:
            config = json.load(f)
    unknown = set(config) - {"cases", "aliases", "interests", "top_interlocutors", "tech_keywords", "rules", "texts"}
    if unknown:
        raise ValueError(f"persona.json: неизвестные поля {sorted(unknown)}")
    name = profile.name
    cases = {"nom": name, "gen": name, "dat": name, "prep": name, **config.get("cases", {})}
    texts = config.get("texts", {})
    if "rules" in config:
        profile.character = "\n".join(filter(None, [profile.character, *(f"- {r}" for r in config["rules"])]))
    task = texts.get("task") or _INTERESTS.sub(
        lambda _m: f"Интересы: {config.get('interests') or 'по истории чата и вики'}.",
        rename(maxim_proactive.PROACTIVE_TASK, cases))
    aliases = config.get("aliases") or [rf"(?<![\w@]){re.escape(name)}\b"]
    call = re.compile("|".join(f"(?:{a})" for a in aliases), re.I)
    return Persona(
        name=name, title=cases["gen"], system=texts.get("system", ""), task=task,
        extract=texts.get("extract") or rename(maxim_overrides.EXTRACT_PROMPT, cases),
        wiki_rules=texts.get("wiki") or wiki_rules(name, profile.uid),
        overrides_heading=rename("## Поправки от самого Максима", cases),
        overrides_intro=rename(maxim_overrides.INTRO, cases),
        address=call, call=call, cues=False,
        top_interlocutors={x.lower() for x in config.get("top_interlocutors", [])},
        tech_keywords=config.get("tech_keywords"), approves=cases["nom"], uid=profile.uid, profile=profile,
    )


def load(path: str | None = None) -> Persona:
    path = os.getenv("PERSONA_DIR", "") if path is None else path
    return from_dir(path) if path else maxim()
