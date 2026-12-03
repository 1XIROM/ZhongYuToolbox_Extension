"""Stable result titles and bounded, persisted question-group context."""
import re

NUMBER = re.compile(r"^([0-9]+(?:\.[0-9]+){0,10})(?=\s|$)")


def number(title):
    match = NUMBER.match(title.lstrip())
    return tuple(map(int, match[1].split("."))) if match and len(match[1]) < 80 else ()


def plain(text):
    text = re.sub(r"!?(?:\[([^\]\n]*)\])\([^\n)]*\)", r"\1", text)
    return " ".join(re.sub(r"[*`#$]", "", text).split())


def overview(draft):
    if draft.lstrip("\ufeff\n ").startswith("<!-- format: general -->"):
        heading = re.search(r"^# (.+)$", draft, re.M)
        return plain(heading[1])[:24] if heading else "回复"
    text = plain(draft)
    if "答案：无法作答" in text or "没有可读取的题图" in text:
        return "无可读题图"
    for line in draft.splitlines():
        line = plain(line)
        match = re.match(r"(?:参考)?答案\s*[:：]\s*(.+)", line)
        if match:
            value = match[1].strip()
            if value:
                return value if len(value) <= 24 else value[:23] + "…"
    return "题目解析"


def result_title(title, draft):
    return title + " " + overview(draft)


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
