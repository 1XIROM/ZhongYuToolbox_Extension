"""Stable result titles and bounded, persisted question-group context."""
import re

NUMBER = re.compile(r"^([0-9]+(?:\.[0-9]+){0,10})(?=\s|$)")


def number(title):
    match = NUMBER.match(title.lstrip())
    return tuple(map(int, match[1].split("."))) if match and len(match[1]) < 80 else ()


def plain(text):
    text = re.sub(r"!?(?:\[([^\]\n]*)\])\([^\n)]*\)", r"\1", text)
    return " ".join(re.sub(r"[*`#$]", "", text).split())


SUMMARY = re.compile(r"^[ \t]*<!--\s*summary:[ \t]*(.*?)\s*-->[ \t]*$")


def draft_metadata(draft):
    """Read optional metadata before the first Markdown heading or paragraph."""
    lines = draft.splitlines(keepends=True)
    for i, line in enumerate(lines):
        value = line.strip().lstrip("\ufeff")
        if not value or value == "<!-- format: general -->":
            continue
        if match := SUMMARY.fullmatch(value):
            return plain(match[1]), "".join(lines[:i] + lines[i + 1:])
        break
    return "", draft


def overview(draft):
    summary, body = draft_metadata(draft)
    if summary:
        return summary
    text = plain(body)
    if "答案：无法作答" in text or "没有可读取的题图" in text:
        return "无可读题图"
    heading = re.search(r"^# (.+)$", body.lstrip("\ufeff"), re.M)
    if heading:
        topic = plain(heading[1])
        return topic.partition(" · ")[2] or topic or "题目解析"
    return "题目解析"


def result_title(title, draft):
    title = title.strip()
    summary = overview(draft)
    match = NUMBER.match(title) if number(title) else None
    if match:
        repeated = NUMBER.match(summary)
        if repeated and repeated[1] == match[1]:
            summary = summary[repeated.end():].strip() or "题目解析"
    if len(summary) > 24:
        summary = summary[:23].rstrip() + "…"
    return (match[1] if match else title) + " " + summary


def context(ledger, source, parent, title):
    group = number(title)
    if not group:
        return ""
    rows = ((tuple(row["context"]["number"]), row["context"]["text"]) for fid, row in ledger.items()
            if fid != source and row.get("context") and row["context"]["folder"] == parent
            and row["context"]["number"][0] == group[0])
    selected = sorted(rows, key=lambda item: item[0])[-8:]
    return "\n".join(text for _, text in selected)[-6400:]


def remember(entry, parent, title, draft):
    group = number(title)
    if not group or not draft or overview(draft) == "无可读题图":
        return
    lines = [line.strip() for line in draft.splitlines() if line.strip()]
    lead = "\n".join(lines[:5])[:420]
    detail = "\n".join(line for line in lines[5:] if "$" in line or "故" in line or "结论" in line)[:420]
    entry["context"] = {"folder": parent, "number": group, "text": f"{title[:120]}\n{lead}\n{detail}"}
