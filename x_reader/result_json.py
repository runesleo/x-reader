"""Encode one source at a time so a malformed payload cannot erase a batch."""
import json
import re


def encode_result(payload: dict) -> str:
    text = json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2)
    # Lone surrogate escapes in upstream JSON must not break UTF-8 stdout.
    return re.sub(r"[\ud800-\udfff]", "\ufffd", text)


def encode_batch(rows: list[str]) -> str:
    if not rows:
        return "[]"
    # Only indent JSON formatting newlines. Unicode line separators are data.
    return "[\n  " + ",\n  ".join(row.replace("\n", "\n  ") for row in rows) + "\n]"
