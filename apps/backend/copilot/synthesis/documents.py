"""Selection of the sentences in a retrieved passage that matter for a request.

The offline synthesizer cannot paraphrase, so it quotes. This module chooses
which sentences of a passage to quote: those that mention the terms the alarm
data brought up, with a preference for sentences that give an instruction.
"""

import re
from collections.abc import Iterable, Sequence

_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
_LIST_MARKER = re.compile(r"^\s*(?:[-*+]|\d+[.)]|[a-z][.)])\s+")
_TABLE_RULE = re.compile(r":?-{2,}:?")
_WORD = re.compile(r"[a-z0-9][a-z0-9-]*")
_INSTRUCTION_STARTS = (
    "check",
    "verify",
    "confirm",
    "change over",
    "changeover",
    "stop",
    "start",
    "raise",
    "do not",
    "inspect",
    "clean",
    "notify",
    "escalate",
    "acknowledge",
    "reduce",
    "isolate",
    "open",
    "close",
    "record",
    "treat",
    "if ",
)
_OBLIGATION_WORDS = (" must ", " shall ", " immediately", " at once")
_MIN_SENTENCE_LENGTH = 25
_MIN_TERM_LENGTH = 4
_INSTRUCTION_BONUS = 2.5
_OBLIGATION_BONUS = 1.0
_SENTENCE_ENDINGS = (".", "!", "?")


def split_sentences(text: str) -> list[str]:
    """Split passage text into sentences, dropping headings and fragments.

    Documents are hard-wrapped, so a line break inside a paragraph is not a
    sentence boundary. Lines are first joined back into blocks: a blank line,
    a heading, a list item or a table row starts a new block. Each block is
    then split at sentence punctuation. A table row is read as its cells
    separated by commas.
    """
    blocks: list[str] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            blocks.append(" ".join(current))
            current.clear()

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "```")):
            flush()
        elif stripped.startswith("|"):
            flush()
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if not all(_TABLE_RULE.fullmatch(cell) for cell in cells):
                current.append(", ".join(cell for cell in cells if cell))
                flush()
        elif _LIST_MARKER.match(stripped):
            flush()
            current.append(_LIST_MARKER.sub("", stripped))
        else:
            current.append(stripped)
    flush()

    sentences: list[str] = []
    for block in blocks:
        for raw in _SENTENCE_BREAK.split(block):
            sentence = raw.strip()
            if len(sentence) >= _MIN_SENTENCE_LENGTH and not sentence.endswith(":"):
                sentences.append(sentence)
    return sentences


def term_words(terms: Iterable[str]) -> set[str]:
    """Return the distinguishing words of a set of terms, lower-cased."""
    return {
        word
        for term in terms
        for word in _WORD.findall(term.lower())
        if len(word) >= _MIN_TERM_LENGTH
    }


def matched_terms(text: str, terms: Sequence[str]) -> list[str]:
    """Return the terms whose every distinguishing word occurs in ``text``."""
    present = set(_WORD.findall(text.lower()))
    matched: list[str] = []
    for term in terms:
        words = term_words([term])
        if words and words <= present:
            matched.append(term)
    return matched


def select_excerpt(
    text: str, terms: Sequence[str], *, max_sentences: int = 2, max_characters: int = 360
) -> str:
    """Return the sentences of ``text`` most relevant to ``terms``, in their original order.

    A sentence scores one point per term word it contains, plus a bonus when
    it reads as an instruction. When nothing scores, the opening sentences are
    returned, so an excerpt is never empty for a non-empty passage.
    """
    sentences = split_sentences(text)
    if not sentences:
        return text.strip()[:max_characters]
    words = term_words(terms)
    scored = [(_score(sentence, words), index) for index, sentence in enumerate(sentences)]
    best = sorted(scored, key=lambda item: (-item[0], item[1]))[:max_sentences]
    chosen = sorted(index for score, index in best if score > 0) or list(
        range(min(max_sentences, len(sentences)))
    )
    excerpt = " ".join(_terminated(sentences[index]) for index in chosen)
    if len(excerpt) <= max_characters:
        return excerpt
    return excerpt[: max_characters - 3].rstrip() + "..."


def _terminated(sentence: str) -> str:
    """Give a list item that has no closing punctuation a full stop."""
    return sentence if sentence.endswith(_SENTENCE_ENDINGS) else f"{sentence}."


def _score(sentence: str, words: set[str]) -> float:
    lowered = f" {sentence.lower()} "
    score = float(len(words & set(_WORD.findall(lowered))))
    if lowered.lstrip().startswith(_INSTRUCTION_STARTS):
        score += _INSTRUCTION_BONUS
    if any(word in lowered for word in _OBLIGATION_WORDS):
        score += _OBLIGATION_BONUS
    return score
