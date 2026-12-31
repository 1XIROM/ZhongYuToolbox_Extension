"""Stable result titles and bounded, persisted question-group context."""
import re

NUMBER = re.compile(r"^(?:\[fa\]\s*|fa\s+)?([0-9]+(?:\.[0-9]+){0,10})(?=\s|$)", re.I)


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


def without_ellipsis(text):
    return re.sub(r"(?:…+|\.{3,})[ \t]*$", "", text.rstrip()).rstrip()


def bounded_overview(summary, limit):
    cleaned = without_ellipsis(summary)
    return without_ellipsis(cleaned[:limit]) or "题目解析"


def result_title(title, draft, *, distinguish=False, preserve_overview=False):
    title = without_ellipsis(title)
    summary = overview(draft)
    match = NUMBER.match(title) if number(title) else None
    if match:
        repeated = NUMBER.match(summary)
        if repeated and repeated[1] == match[1]:
            summary = summary[repeated.end():].strip() or "题目解析"
    if distinguish and match:
        # Keep the method or distinguishing keyword at the front of the short list title.
        summary = re.sub(r"^(?:答[·：: ]+|(?:题目|习题)(?:解析)?[：: ·]+)", "", summary).strip() or "题目解析"
        summary = bounded_overview(summary, None if preserve_overview else 14)
        return f"{match[1]} 答·{summary}"
    summary = bounded_overview(summary, None if preserve_overview else 24)
    return f"{match[1] if match else title} {summary}".strip()


def context(ledger, source, parent, title, mode="summary"):
    if mode == "off":
        return ""
    group = number(title)
    if not group:
        return ""
    field = "solution" if mode == "solution" else "text"
    rows = ((tuple(row["context"]["number"]), row["context"].get(field) or row["context"].get("text", "")) for fid, row in ledger.items()
            if row.get("source_id", fid) != source and row.get("context") and row["context"]["folder"] == parent
            and row["context"]["number"][0] == group[0])
    ordered = sorted(rows, key=lambda item: item[0])
    earlier = [item for item in ordered if item[0] < group]
    selected = (earlier or ordered)[-8:]
    return "\n".join(text for _, text in selected)[-6400:]


def remember(entry, parent, title, draft):
    group = number(title)
    if not group or not draft or overview(draft) == "无可读题图":
        return
    _, body = draft_metadata(draft)
    lines = [line.strip() for line in body.splitlines()
             if line.strip() and not line.lstrip().startswith(("<!--", "```"))]
    excerpt = "\n".join(lines)[:680]
    detail = "\n".join(line for line in lines[5:] if "$" in line or "故" in line or "结论" in line)
    if detail and detail not in excerpt:
        excerpt = (excerpt + "\n" + detail)[:800]
    solution_lines = [line for line in lines if (line.startswith("### 步骤") or
                     line.startswith("### 本题思路") or "故" in line or "结论" in line)]
    solution = "\n".join(solution_lines)[:1800]
    entry["context"] = {"folder": parent, "number": group,
                        "text": f"来源笔记 {title[:120]}\n已校验答复：\n{excerpt}",
                        "solution": f"来源笔记 {title[:120]}\n前序思路与结论：\n{solution}" if solution else ""}
