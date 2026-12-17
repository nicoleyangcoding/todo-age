"""Format scan results as a table, Markdown, JSON or CSV."""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import statistics
import time

from .scan import Item

DAY = 86400
_AGE = re.compile(r"^\s*(\d+)\s*(d|w|m|mo|y)\s*$", re.IGNORECASE)
_UNIT_DAYS = {"d": 1, "w": 7, "m": 30, "mo": 30, "y": 365}
_BADGE_COLORS = ((180, "green"), (365, "yellow"), (730, "orange"))


def parse_age(text: str) -> int:
    """'90d', '6m', '2y' -> days."""
    match = _AGE.match(text)
    if not match:
        raise ValueError(f"'{text}' is not an age. Use a number with d, w, m or y, like 90d or 1y.")
    return int(match.group(1)) * _UNIT_DAYS[match.group(2).lower()]


def age_days(item: Item, now: float) -> int:
    return 0 if not item.committed else max(0, int((now - item.timestamp) // DAY))


def human_age(days: int) -> str:
    if days < 1:
        return "new"
    if days < 60:
        return f"{days}d"
    if days < 730:
        return f"{days // 30}mo"
    return f"{days / 365:.1f}y"


def summary(items: list[Item], now: float) -> str:
    if not items:
        return "No TODOs found."
    ages = [age_days(i, now) for i in items]
    noun = "marker" if len(items) == 1 else "markers"
    return (
        f"{len(items)} {noun}, median age {human_age(int(statistics.median(ages)))}, "
        f"oldest {human_age(max(ages))}"
    )


def _rows(items: list[Item], now: float) -> list[dict[str, object]]:
    return [
        {
            "age_days": age_days(i, now),
            "age": human_age(age_days(i, now)),
            "author": i.author,
            "email": i.email,
            "file": i.path,
            "line": i.line,
            "tag": i.tag,
            "text": i.text,
            "issue": i.issue,
            "commit": i.commit if i.committed else None,
        }
        for i in items
    ]


def by_author(items: list[Item], now: float) -> list[dict[str, object]]:
    """One row per author: marker count, median and oldest age. Most markers first."""
    ages: dict[str, list[int]] = {}
    for item in items:
        ages.setdefault(item.author, []).append(age_days(item, now))
    rows = [
        {
            "author": author,
            "markers": len(days),
            "median_age_days": int(statistics.median(days)),
            "oldest_age_days": max(days),
        }
        for author, days in ages.items()
    ]
    rows.sort(key=lambda r: (-r["markers"], -r["oldest_age_days"], r["author"]))
    return rows


def author_table(rows: list[dict[str, object]]) -> str:
    head = ("AUTHOR", "MARKERS", "MEDIAN", "OLDEST")
    body = [
        (
            _clip(str(r["author"]), 30),
            str(r["markers"]),
            human_age(r["median_age_days"]),
            human_age(r["oldest_age_days"]),
        )
        for r in rows
    ]
    widths = [max(len(head[n]), *(len(b[n]) for b in body)) if body else len(head[n]) for n in range(4)]
    lines = []
    for author, count, median, oldest in (head, *body):
        lines.append(f"{author:<{widths[0]}}  {count:>{widths[1]}}  {median:<{widths[2]}}  {oldest}".rstrip())
    return "\n".join(lines)


def author_markdown(rows: list[dict[str, object]], items: list[Item], now: float) -> str:
    out = [
        f"**{summary(items, now)}**",
        "",
        "| Author | Markers | Median age | Oldest |",
        "| --- | --- | --- | --- |",
    ]
    for r in rows:
        author = str(r["author"]).replace("|", "\\|")
        out.append(
            f"| {author} | {r['markers']} | {human_age(r['median_age_days'])} | "
            f"{human_age(r['oldest_age_days'])} |"
        )
    return "\n".join(out)


def author_json(rows: list[dict[str, object]], items: list[Item], now: float) -> str:
    return json.dumps({"summary": summary(items, now), "authors": rows}, indent=2)


def author_csv(rows: list[dict[str, object]]) -> str:
    buffer = io.StringIO()
    fields = ["author", "markers", "median_age_days", "oldest_age_days"]
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def _clip(text: str, width: int) -> str:
    return text if len(text) <= width else text[: max(1, width - 3)] + "..."


def table(items: list[Item], now: float, width: int | None = None) -> str:
    width = width or shutil.get_terminal_size((120, 20)).columns
    rows = [(human_age(age_days(i, now)), i.author, f"{i.path}:{i.line}", i.text) for i in items]
    head = ("AGE", "AUTHOR", "LOCATION", "TEXT")
    w_age = max(len(head[0]), *(len(r[0]) for r in rows)) if rows else 3
    w_author = min(18, max(len(head[1]), *(len(r[1]) for r in rows))) if rows else 6
    w_loc = min(48, max(len(head[2]), *(len(r[2]) for r in rows))) if rows else 8
    w_text = max(20, width - w_age - w_author - w_loc - 6)
    lines = []
    for age, author, loc, text in (head, *rows):
        lines.append(
            f"{age:<{w_age}}  {_clip(author, w_author):<{w_author}}  "
            f"{_clip(loc, w_loc):<{w_loc}}  {_clip(text, w_text)}".rstrip()
        )
    return "\n".join(lines)


def markdown(shown: list[Item], items: list[Item], now: float, repo_url: str | None = None) -> str:
    out = [
        f"**{summary(items, now)}**",
        "",
        "| Age | Author | Location | Text |",
        "| --- | --- | --- | --- |",
    ]
    for row in _rows(shown, now):
        loc = f"{row['file']}:{row['line']}"
        if repo_url and row["commit"]:
            loc = f"[{loc}]({repo_url}/blob/{row['commit']}/{row['file']}#L{row['line']})"
        text = str(row["text"]).replace("|", "\\|")
        if repo_url and row["issue"]:
            ref = f"#{row['issue']}"
            text = text.replace(ref, f"[{ref}]({repo_url}/issues/{row['issue']})", 1)
        out.append(f"| {row['age']} | {row['author']} | {loc} | {text} |")
    if len(shown) < len(items):
        out += ["", f"Showing the {len(shown)} oldest of {len(items)}."]
    return "\n".join(out)


def as_json(shown: list[Item], items: list[Item], now: float) -> str:
    return json.dumps({"summary": summary(items, now), "items": _rows(shown, now)}, indent=2)


def badge(items: list[Item], now: float) -> str:
    """JSON for a shields.io endpoint badge."""
    if not items:
        message, color = "none", "brightgreen"
    else:
        median = int(statistics.median(age_days(i, now) for i in items))
        message = human_age(median)
        color = next((c for limit, c in _BADGE_COLORS if median < limit), "red")
    return json.dumps({"schemaVersion": 1, "label": "median TODO age", "message": message, "color": color})


def as_csv(items: list[Item], now: float) -> str:
    buffer = io.StringIO()
    fields = ["age_days", "author", "email", "file", "line", "tag", "text", "commit", "issue"]
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(_rows(items, now))
    return buffer.getvalue()


def now() -> float:
    return time.time()
