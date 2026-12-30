"""Week 4 (finished): split the policy file into chunks.

A chunk is one small, self-contained piece of the document. We search chunks,
not the whole file, so we can hand the model only the parts that matter.
"""

from dataclasses import dataclass
from pathlib import Path


@dataclass
class Chunk:
    id: str      # "policy-1", "policy-2", ... so answers can point back to a source
    title: str   # the heading, e.g. "Return window"
    text: str    # the paragraph under that heading


def load_chunks(path) -> list[Chunk]:
    """Split a markdown file into one chunk per '## ' heading."""
    chunks = []
    title = None
    lines = []

    def finish():
        if title is not None and lines:
            text = " ".join(line.strip() for line in lines if line.strip())
            if text:
                chunks.append(Chunk(id=f"policy-{len(chunks) + 1}", title=title, text=text))

    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            finish()
            title = line[3:].strip()
            lines = []
        elif title is not None:
            lines.append(line)
    finish()
    return chunks
