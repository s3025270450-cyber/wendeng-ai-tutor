"""Local chapter detection and stable text locations. Never read OCR drafts."""

import re
from dataclasses import dataclass
from itertools import groupby

from lesson_flow import terms_for

CHAPTER = re.compile(r"第\s*([0-9零〇一二三四五六七八九十百两]{1,12})\s*([卷篇章节部回])")
TITLE = re.compile(
    r"^(?:#{1,6}\s+\S|chapter\s+\d+|[一二三四五六七八九十]+[、.]|(?:前言|序言|导言|绪论|结语|后记)$)",
    re.I,
)
OVERVIEW = re.compile("总结|梳理|概括|重点|大意|主旨|重要概念|核心|讲了什么|讲什么|主要内容")


@dataclass
class Piece:
    part: int
    page: int | None
    heading: str
    text: str
    start: bool


def heading(line):
    line = line.strip()
    if len(line) <= 72 and (TITLE.match(line) or CHAPTER.match(line)):
        return line.lstrip("# ").strip()
    return ""


def pieces(doc):
    """A PDF location has both the physical page and a text part. Plain text only has parts."""
    pages = getattr(doc, "pages", None)
    visual = pages and doc.kind != "text"
    rows = pages if pages is not None else [{"text": doc.content}]
    current = ""
    part = 0
    for n, row in enumerate(rows, 1):
        text = row["text"]
        page = n if visual else None
        chunk = ""
        start = False
        for raw in text.splitlines(keepends=True):
            title = heading(raw)
            if chunk.strip() and (title or len(chunk) + len(raw) > 1300):
                part += 1
                yield Piece(part, page, current, chunk.strip(), start)
                chunk = ""
                start = False
            if title:
                current = title
                start = True
            for pos in range(0, len(raw), 1300):
                if pos and chunk.strip():
                    part += 1
                    yield Piece(part, page, current, chunk.strip(), start)
                    chunk = ""
                    start = False
                chunk += raw[pos : pos + 1300]
        if chunk.strip() or not text.strip():
            part += 1
            yield Piece(part, page, current, chunk.strip(), start)


def numeral(s):
    if s.isascii():
        return s.lstrip("0") or "0"
    total = digit = 0
    for ch in s.replace("两", "二").replace("〇", "零"):
        if ch in "十百":
            total += (digit or 1) * (10 if ch == "十" else 100)
            digit = 0
        else:
            digit = digit * 10 + (int(ch) if ch.isdigit() else "零一二三四五六七八九".index(ch))
    return str(total + digit)


def chapter(s):
    m = CHAPTER.search(s)
    return (numeral(m[1]), m[2]) if m else None


def sample(items, limit):
    if len(items) <= limit:
        return items
    return [items[round(i * (len(items) - 1) / (limit - 1))] for i in range(limit)]


def retrieve(files, query, selected=None, part=None, page=None):
    terms = sorted(terms_for(query), key=lambda t: (-len(t), t))[:48]
    wanted = chapter(query) if not part and not page else None
    requested = re.search(r"第\s*(\d{1,5})\s*页", query)
    target = page or (int(requested[1]) if requested and not part else None)
    overview = bool(OVERVIEW.search(query))
    candidates = []
    for f in files:
        if selected and f.id != selected:
            continue
        in_chapter = False
        for p in pieces(f):
            if p.start and wanted:
                marker = chapter(p.heading)
                if marker and marker[1] == wanted[1]:
                    in_chapter = marker == wanted
            if wanted and not in_chapter:
                continue
            if target is not None and p.page != target:
                continue
            if part and p.part != part:
                continue
            if not p.text:
                continue
            body = p.text.lower()
            title = p.heading.lower()
            score = sum(3 * (t in body) + 2 * (t in title) + (t in f.title.lower()) for t in terms)
            if not (score or part or target or wanted or overview or selected):
                continue
            entry = dict(
                document=f.id,
                title=f.title,
                part=p.part,
                heading=p.heading,
                page=p.page,
                score=score,
                text=p.text,
                revision=getattr(f, "revision", 1),
            )
            candidates.append(entry)
    if not candidates:
        return []
    if overview and not (part or target):
        # Preserve document order while ensuring several sources can contribute.
        groups = [sample(list(g), 5) for _, g in groupby(candidates, key=lambda x: x["document"])]
        return [group[i] for i in range(5) for group in groups if len(group) > i][:5]
    return sorted(candidates, key=lambda x: -x["score"])[:4]


def excerpt(text, q):
    start = max(0, text.lower().find(q.lower()) - 45) if q else 0
    return (
        ("…" if start else "")
        + text[start : start + 150]
        + ("…" if len(text) > start + 150 else "")
    )
