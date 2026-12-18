"""Tokenizer shared by lexical search and the hashing embedder.

Plant documents are searched by asset tag, document number and setpoint as
often as by ordinary words, so the tokenizer keeps ``BFP-101``,
``SOP-BFP-001`` and ``0.5`` whole. A hyphenated word without a digit, such as
``high-severity``, is split so that it matches its parts.
"""

import re
from typing import Final

_TOKEN_PATTERN: Final = re.compile(r"\d+(?:\.\d+)+|[a-z0-9]+(?:-[a-z0-9]+)*")

STOPWORDS: Final = frozenset(
    {
        "a", "about", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for",
        "from", "had", "has", "have", "how", "i", "if", "in", "into", "is", "it", "its", "me",
        "my", "of", "on", "or", "our", "should", "so", "than", "that", "the", "their", "then",
        "there", "these", "this", "to", "was", "we", "were", "what", "when", "which", "who",
        "why", "will", "with", "would", "you", "your",
    }
)  # fmt: skip


def tokenize(text: str) -> list[str]:
    """Split ``text`` into lower-case terms, without stopwords.

    Tags and document numbers (hyphenated tokens that contain a digit) and
    decimal numbers stay whole. Other hyphenated words are split at the hyphen.
    """
    terms: list[str] = []
    for token in _TOKEN_PATTERN.findall(text.lower()):
        if "-" in token and not any(character.isdigit() for character in token):
            terms.extend(token.split("-"))
        else:
            terms.append(token)
    return [term for term in terms if term not in STOPWORDS]
