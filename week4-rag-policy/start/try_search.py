"""Provided: see what the search finds, before any model is involved.

    python try_search.py "How many days do I have to return an item?"
"""

import sys
from pathlib import Path

from chunks import load_chunks
from search import retrieve

question = " ".join(sys.argv[1:]) or "How many days do I have to return an item?"
chunks = load_chunks(Path(__file__).resolve().parent.parent / "policy.md")

print(f"{len(chunks)} chunks loaded.")
print(f"Question: {question}\n")

hits = retrieve(question, chunks)
if not hits:
    print("No matching chunks.")
for hit in hits:
    print(f"{hit.score:5.1f}  [{hit.chunk.id}] {hit.chunk.title}")
