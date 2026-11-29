"""Normalize task inputs and rank similar workflow signatures."""

from __future__ import annotations

import re
from collections import Counter
from math import sqrt

from jit_ui.domain.models import TaskRequest

TOKEN = re.compile(r"<[^>]+>|[\w]+")


def abstract_intent(task: TaskRequest) -> str:
    if task.site_id == "web" and task.intent_key:
        return task.intent_key
    text = task.task
    values = sorted(task.parameters.items(), key=lambda item: len(str(item[1])), reverse=True)
    for name, value in values:
        if value is None or isinstance(value, bool) or not str(value).strip():
            continue
        text = re.sub(
            r"(?<!\w)" + re.escape(str(value)) + r"(?!\w)",
            lambda _match, parameter=name: f"<{parameter}>",
            text,
            flags=re.IGNORECASE,
        )
    return f"{task.goal_id}: {' '.join(text.lower().split())}"


def similar_workflows(
    signature: str, candidates: list[tuple[str, str]], threshold: float
) -> list[str]:
    query = Counter(TOKEN.findall(signature.casefold()))
    query_norm = sqrt(sum(count ** 2 for count in query.values()))
    matches = []
    for identifier, candidate in candidates:
        tokens = Counter(TOKEN.findall(candidate.casefold()))
        norm = query_norm * sqrt(sum(count ** 2 for count in tokens.values()))
        overlap = sum(count * tokens[word] for word, count in query.items())
        score = overlap / norm if norm else 0.0
        if score >= threshold:
            matches.append((score, identifier))
    matches.sort(key=lambda match: (-match[0], match[1]))
    return [identifier for _, identifier in matches[:5]]
