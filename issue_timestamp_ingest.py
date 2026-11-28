"""Parse GitHub Issue form body and append a verified timestamp into data/timestamps_bank.json."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from master_sheet import TIMESTAMPS_PATH, sync_outputs


def parse_issue_form(body: str) -> dict[str, str]:
    """Extract key/value pairs from GitHub Issue YAML form markdown."""
    sections = re.split(r"(?m)^###\s+", body or "")
    parsed: dict[str, str] = {}
    for sec in sections:
        if not sec.strip():
            continue
        lines = sec.strip().splitlines()
        heading = lines[0].strip().lower()
        val = "\n".join(line.strip() for line in lines[1:] if line.strip() and line.strip() != "_No response_")
        parsed[heading] = val
    return parsed


def ingest_timestamp_from_issue(body: str, *, bank_path: Path = TIMESTAMPS_PATH) -> dict[str, Any]:
    fields = parse_issue_form(body)
    source_name = fields.get("source video name", "").strip()
    title = fields.get("moment title", "").strip()
    layout = fields.get("recommended 9:16 layout preset", "blur_pillarbox").strip()
    hook_text = fields.get("suggested viral hook text", "").strip()
    hashtags = fields.get("suggested hashtags", "#gta6 #gtavi #gamingclips").strip()

    try:
        start_sec = float(fields.get("start second (integer or decimal)", "0"))
        end_sec = float(fields.get("end second (integer or decimal)", "0"))
    except ValueError as exc:
        raise ValueError("Start and End seconds must be valid numbers.") from exc

    if not source_name or not title or end_sec <= start_sec:
        raise ValueError("Missing source video name, moment title, or valid end_sec > start_sec.")

    bank: list[dict[str, Any]] = []
    if bank_path.exists():
        bank = json.loads(bank_path.read_text(encoding="utf-8"))

    next_id = f"TS-{len(bank) + 1:03d}"
    entry = {
        "id": next_id,
        "source_name": source_name,
        "title": title,
        "start_sec": start_sec,
        "end_sec": end_sec,
        "recommended_layout": layout or "blur_pillarbox",
        "hook_text": hook_text,
        "tags": ["community", "gta6"],
        "suggested_hashtags": hashtags,
    }
    bank.append(entry)
    bank_path.parent.mkdir(parents=True, exist_ok=True)
    bank_path.write_text(json.dumps(bank, indent=2) + "\n", encoding="utf-8")
    return entry


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest community timestamp submission issue.")
    parser.add_argument("--body", required=True)
    args = parser.parse_args()
    entry = ingest_timestamp_from_issue(args.body)
    sync_outputs()
    print(f"Added {entry['id']}: {entry['title']}")


if __name__ == "__main__":
    main()
