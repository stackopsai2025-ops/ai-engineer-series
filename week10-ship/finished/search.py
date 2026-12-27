"""Week 4 (finished): find the chunks that best match a question.

This is keyword search with a twist: rare words count for more than common
ones. It needs no API, no key and no database, so you can see exactly how
retrieval works. Real systems often swap this for embeddings (see the video).
"""

import math
import re
from dataclasses import dataclass

from chunks import Chunk

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "do", "does", "for",
    "from", "get", "has", "have", "how", "i", "if", "in", "is", "it", "my", "of", "on",
    "or", "our", "so", "that", "the", "to", "we", "what", "when", "will", "with", "you",
    "your", "me", "this", "there", "any", "was", "were", "not", "no",
}
MIN_SCORE = 1.0   # below this a match is just noise


def stem(word: str) -> str:
    """A crude stemmer, so 'returns', 'returned' and 'returning' all become 'return'."""
    for suffix in ("ing", "ed", "es", "s", "e"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def tokenize(text: str) -> list[str]:
    """Lowercase, split into words, drop filler words, stem the rest."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [stem(w) for w in words if w not in STOPWORDS]


@dataclass
class Hit:
    chunk: Chunk
    score: float


def retrieve(question: str, chunks: list[Chunk], k: int = 3) -> list[Hit]:
    """Return the best matching chunks, best first. Empty if nothing matches."""
    query = set(tokenize(question))
    if not query or not chunks:
        return []

    docs = [tokenize(c.title + " " + c.text) for c in chunks]

    hits = []
    for chunk, words in zip(chunks, docs):
        score = 0.0
        for term in query:
            count = words.count(term)
            if count == 0:
                continue
            containing = sum(1 for d in docs if term in d)
            rarity = math.log(1 + len(chunks) / containing)   # rare word = big number
            score += rarity * (1 + math.log(count))
        if score >= MIN_SCORE:
            hits.append(Hit(chunk=chunk, score=score))

    hits.sort(key=lambda h: h.score, reverse=True)
    return hits[:k]
