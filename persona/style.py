"""Подсказки стиля: выбор фраз и цитат личности, сборка промпта. Словари — данные личности."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Collection, Sequence


@dataclass(frozen=True)
class PhraseCue:
    """A historically observed expression that may be offered to the LLM.

    observed_count is a corpus count for the expression or close variants, not
    a target frequency.  Distinctive one-offs are marked separately and get a
    lower selection weight.
    """

    text: str
    category: str
    observed_count: int
    usage: str
    trigger_patterns: tuple[str, ...] = ()
    weight: float = 1.0
    distinctive: bool = False
    requires_profanity_context: bool = False
    min_input_length: int = 0
    selectable: bool = True

    def matches(self, message: str) -> bool:
        if len(message) < self.min_input_length:
            return False
        if not self.trigger_patterns:
            return True
        return any(re.search(pattern, message, re.IGNORECASE) for pattern in self.trigger_patterns)


_PROFANITY_RE = re.compile(r"(?:хуй|хуйн|заеб|пизд|бля|ебан|ёбан|охуе)", re.IGNORECASE)


def matching_phrase_cues(
    message: str,
    excluded: Collection[str] = (),
    phrases: Sequence[PhraseCue] = (),
) -> list[PhraseCue]:
    """Return context-compatible cues, excluding recently used expressions."""

    excluded_set = set(excluded)
    has_profanity = bool(_PROFANITY_RE.search(message))
    return [
        cue
        for cue in phrases
        if cue.selectable
        and cue.text not in excluded_set
        and (not cue.requires_profanity_context or has_profanity)
        and cue.matches(message)
    ]


def choose_phrase_cue(
    message: str,
    probability: float = 0.20,
    excluded: Collection[str] = (),
    rng: random.Random | None = None,
    phrases: Sequence[PhraseCue] = (),
) -> PhraseCue | None:
    """Occasionally choose one suitable cue; never append it to the answer.

    The caller should only show the returned cue to the model as optional style
    guidance.  No cue is returned on most calls, preventing catchphrase spam.
    """

    if not 0.0 <= probability <= 1.0:
        raise ValueError("probability must be between 0 and 1")
    rng = rng or random
    if rng.random() >= probability:
        return None
    candidates = matching_phrase_cues(message, excluded, phrases)
    if not candidates:
        return None
    return rng.choices(candidates, weights=[cue.weight for cue in candidates], k=1)[0]


# ---------------------------------------------------------------------------
# Словарь крылатых фраз из советских фильмов
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FilmQuote:
    """Winged phrase from a Soviet film, with context hints."""

    text: str
    film: str
    character: str
    context_hint: str

    def __str__(self) -> str:
        return self.text


def choose_film_cues(
    probability: float = 0.12,
    count: int = 3,
    excluded: Collection[str] = (),
    rng: random.Random | None = None,
    quotes: Sequence[FilmQuote] = (),
) -> list[FilmQuote]:
    """Randomly pick 2–3 film quotes to offer the LLM as optional flavour.

    Returns an empty list most of the time.  When triggered, draws from the
    full catalogue and excludes recently used quotes.
    """

    if not 0.0 <= probability <= 1.0:
        raise ValueError("probability must be between 0 and 1")
    rng = rng or random
    if rng.random() >= probability:
        return []
    excluded_set = set(excluded)
    pool = [q for q in quotes if q.text not in excluded_set]
    if not pool:
        return []
    k = min(rng.randint(2, 3), len(pool))
    return rng.sample(pool, k=k)


def build_hints(
    cue: PhraseCue | None = None,
    film_cues: Sequence[FilmQuote] = (),
) -> str:
    """Optional per-reply hints: at most one style cue and a film-quote shortlist."""

    parts: list[str] = []
    if cue is not None:
        kind = "редкая характерная цитата" if cue.distinctive else "разговорный оборот"
        parts.append(
            "\n\n## Необязательная стилевая подсказка для этой реплики\n"
            + f"Кандидат ({kind}, категория {cue.category}): «{cue.text}»\n"
            + f"Когда уместно: {cue.usage}\n"
            + "Это не обязательное требование. Используй максимум этот один оборот, только если он естественно подходит по смыслу; иначе полностью проигнорируй."
        )
    if film_cues:
        lines: list[str] = [
            "\n\n## Крылатые фразы из советских фильмов (на выбор)",
            "Ниже даны несколько фраз — ты можешь использовать максимум одну из них, если она органично ложится в ответ и соответствует настроению реплики. Не используй насильно, не объясняй цитату и не указывай фильм в ответе. Если ни одна не подходит — просто проигнорируй.",
        ]
        for i, q in enumerate(film_cues, 1):
            lines.append(
                f"{i}. «{q.text}» — {q.film} ({q.context_hint})"
            )
        parts.append("\n".join(lines))
    return "\n".join(parts)


FINAL_INSTRUCTION = (
    "\n\nНе объясняй наличие подсказок в ответе. Верни только готовую реплику для чата "
    "или ровно SKIP, если отвечать не нужно."
)


def build_system_prompt(
    cue: PhraseCue | None = None,
    film_cues: Sequence[FilmQuote] = (),
    overrides_section: str = "",
    base: str = "",
) -> str:
    """Build the stable persona prompt with at most one optional style cue
    and an optional shortlist of film quotes for the LLM to optionally use."""

    parts: list[str] = [base]
    hints = build_hints(cue, film_cues)
    if hints:
        parts.append(hints)
    if overrides_section:
        parts.append(overrides_section)
    parts.append(FINAL_INSTRUCTION)
    return "\n".join(parts)
