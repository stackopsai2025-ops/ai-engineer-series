"""Week 4: find the chunks that best match a question.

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


# TODO 2: write tokenize(text) -> list[str].
#   1. lowercase the text
#   2. find the words:  re.findall(r"[a-z0-9]+", text)
#   3. drop any word in STOPWORDS
#   4. run the rest through stem()
# tokenize("Can I RETURN the shipped items?") should give ["return", "shipp", "item"].
def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [stem(w) for w in words if w not in STOPWORDS]

@dataclass
class Hit:
    chunk: Chunk
    score: float


# TODO 3: write retrieve(question, chunks, k=3) -> list[Hit].
#
#   query = set(tokenize(question))                 (nothing to search? return [])
#   docs  = [tokenize(c.title + " " + c.text) for c in chunks]
#
# For each chunk, start score at 0. For each term in the query:
#   count = how many times the term appears in that chunk's words
#   skip it if count is 0
#   containing = how many chunks contain the term at all
#   rarity = math.log(1 + len(chunks) / containing)       (rare word = big number)
#   score += rarity * (1 + math.log(count))
# Keep the chunk as Hit(chunk=chunk, score=score) only if score >= MIN_SCORE.
# Sort the hits best first, and return the top k.
def retrieve(question: str, chunks: list[Chunk], k: int = 3) -> list[Hit]:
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
            rarity = math.log(1 + len(chunks) / containing)
            score += rarity * (1 + math.log(count))
        if score >= MIN_SCORE:
            hits.append(Hit(chunk=chunk, score=score))

    hits.sort(key=lambda h: h.score, reverse=True)
    return hits[:k]