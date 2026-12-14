"""Page text as the fact extractor sees it: fewer tokens, same facts.

- a repeated header/footer (the same line opening or closing at least half of the pages) is sent once,
  on the first page that has it (a repeated line can be content: it is never lost);
- page-number lines ("Page 3 of 10", "- 3 -", "পৃষ্ঠা ৩") are dropped;
- runs of spaces and blank lines are collapsed;
- pages left empty are skipped; a page whose text repeats an earlier page is sent once.

Only the prompt changes: quotes are still checked against the stored page text (whitespace-insensitive,
app.rag.quote_locator), so a quote copied from the cleaned text still locates on the original page.
"""

import hashlib
import re
from collections import Counter
from dataclasses import replace

from app.facts.extractor import PageInput
from app.rag.text import nfc

EDGE_LINES = 3  # lines at the top and bottom of a page that may be a running header or footer
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_PAGE_NUMBER = re.compile(
    r"^\s*(?:page|pg\.?|p\.|পৃষ্ঠা|পাতা)?\s*[-–—(\[]?\s*\d{1,4}\s*(?:(?:/|of|এর মধ্যে)\s*\d{1,4})?\s*[-–—)\]]?\s*$",
    re.IGNORECASE)


def text_hash(value: str) -> str:
    return hashlib.sha256(" ".join(nfc(value).split()).encode()).hexdigest()


def _key(line: str) -> str:
    """Exact line (spacing and case ignored). Lines that differ only by a number are content, not headers;
    page numbers are removed by _PAGE_NUMBER instead."""
    return " ".join(line.split()).lower()


def _edges(lines: list[str]) -> list[str]:
    content = [ln for ln in lines if ln.strip()]
    return content[:EDGE_LINES] + content[-EDGE_LINES:]


def _collapse(value: str) -> str:
    value = re.sub(r"[ \t ]+", " ", value)
    value = re.sub(r" *\n *", "\n", value)
    return re.sub(r"\n{3,}", "\n\n", value).strip()


def clean_pages(pages: list[PageInput]) -> list[PageInput]:
    """Pages with `prompt_text` set; empty and repeated pages removed (order kept)."""
    split = {p.page_id: nfc(p.text).splitlines() for p in pages}
    counts = Counter(k for p in pages for k in {_key(ln) for ln in _edges(split[p.page_id])} if k)
    threshold = max(3, (len(pages) + 1) // 2)
    repeated = {k for k, n in counts.items() if n >= threshold} if len(pages) >= 3 else set()
    seen: set[str] = set()
    sent_once: set[str] = set()  # a repeated line is kept on the first page that has it: never lost, sent once
    out: list[PageInput] = []
    for page in pages:
        lines = split[page.page_id]
        edges = set(_edges(lines))
        kept, body, first_seen = [], [], set()  # body: without repeated lines, to recognise a repeated page
        for line in lines:
            key = _key(line)
            if _PAGE_NUMBER.match(line.translate(_BN_DIGITS)):
                continue
            if line in edges and key in repeated:
                if key in sent_once or key in first_seen:
                    continue
                first_seen.add(key)
            else:
                body.append(line)
            kept.append(line)
        digest = text_hash("\n".join(body))
        if not _collapse("\n".join(body)) or digest in seen:
            continue  # empty (or only headers/footers) or a repeat: its repeated lines go with a later page
        seen.add(digest)
        sent_once |= first_seen
        out.append(replace(page, prompt_text=_collapse("\n".join(kept))))
    return out
