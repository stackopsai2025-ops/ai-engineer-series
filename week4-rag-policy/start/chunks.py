"""Week 4: split the policy file into chunks.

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


# TODO 1: write load_chunks(path) -> list[Chunk].
#
# Read the file and make ONE Chunk for each line that starts with "## ".
#   - id:    "policy-1", "policy-2", ... in the order they appear
#   - title: the heading text without the "## "
#   - text:  the lines under that heading, stripped and joined with spaces
# Ignore anything before the first "## " heading (the file's title and intro).
#
# Hint: loop over Path(path).read_text(encoding="utf-8").splitlines(), keep a
# "current title" and a list of "current lines", and save a chunk whenever you
# reach the next heading (and once more at the end of the file).
def load_chunks(path) -> list[Chunk]:
    """Split a markdwn file into one chunk per '## ' heading."""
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
            title = line[3:].strip()  # Remove "## " and strip whitespace
            lines = []
        elif title is not None:
            lines.append(line)
    finish()
    return chunks

