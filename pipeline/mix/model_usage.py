"""Extract model-reported counts without retaining raw model events."""
import json


def events(output):
    for line in output.decode("utf-8-sig", "replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            yield event


def counts(raw, fields):
    if not isinstance(raw, dict):
        return {}
    return {name: raw[source] for source, name in fields.items()
            if type(raw.get(source)) is int and raw[source] >= 0}


def report(usage):
    return {"status": "reported", "counts": usage} if usage else {"status": "unavailable"}


def aggregate(reports):
    parts = [p.get("counts", {}) for p in reports]
    populated = [p for p in parts if p]
    if not populated:
        return {"status": "unavailable"}
    common = set.intersection(*(set(p) for p in populated))
    merged = {name: sum(p[name] for p in populated) for name in sorted(common)}
    complete = len(parts) == len(populated) and all(p.get("status") == "reported" for p in reports)
    return {"status": "reported" if complete else "partial", "counts": merged}


def codex(output):
    reports = []
    for event in events(output):
        if event.get("type") != "turn.completed":
            continue
        usage = counts(event.get("usage"), {"input_tokens": "input_tokens", "output_tokens": "output_tokens",
                                             "cached_input_tokens": "cached_input_tokens",
                                             "reasoning_output_tokens": "reasoning_tokens",
                                             "total_tokens": "total_tokens"})
        if "input_tokens" in usage and "output_tokens" in usage:
            usage.setdefault("total_tokens", usage["input_tokens"] + usage["output_tokens"])
        reports.append(report(usage))
    return aggregate(reports)


def harness(output):
    text = ""
    steps = {}
    for event in events(output):
        if event.get("type") == "final" and isinstance(event.get("text"), str):
            text = event["text"]
        if event.get("type") != "status" or event.get("phase") != "step_end":
            continue
        turn, step = event.get("turn"), event.get("step")
        if type(turn) is not int or type(step) is not int:
            continue
        usage = counts(event.get("usage"), {"inputTokens": "uncached_input_tokens", "outputTokens": "output_tokens",
                                             "cacheReadTokens": "cached_input_tokens",
                                             "cacheWriteTokens": "cache_write_tokens",
                                             "reasoningTokens": "reasoning_tokens", "totalTokens": "total_tokens"})
        if "uncached_input_tokens" in usage:
            usage["input_tokens"] = (usage["uncached_input_tokens"] + usage.get("cached_input_tokens", 0)
                                     + usage.get("cache_write_tokens", 0))
            if "output_tokens" in usage:
                usage.setdefault("total_tokens", usage["input_tokens"] + usage["output_tokens"])
        steps[turn, step] = report(usage)
    return text, aggregate(list(steps.values()))


def completions(reply):
    raw = reply.get("usage")
    usage = counts(raw, {"prompt_tokens": "input_tokens", "completion_tokens": "output_tokens",
                         "total_tokens": "total_tokens", "prompt_cache_hit_tokens": "cached_input_tokens",
                         "prompt_cache_miss_tokens": "uncached_input_tokens"})
    if isinstance(raw, dict):
        usage.update(counts(raw.get("prompt_tokens_details"), {"cached_tokens": "cached_input_tokens"}))
        usage.update(counts(raw.get("completion_tokens_details"), {"reasoning_tokens": "reasoning_tokens"}))
    return report(usage)
