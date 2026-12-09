"""Build liftosaur_index.json: facts about each program in Liftosaur's free library, at one pinned version.

Only facts are kept (file, name, author, source link, days a week, experience, session minutes, goal,
and whether the write-up has the standard sections). No program text is stored.
Run it with: uv run build_liftosaur_index.py
"""

# ---------- Setup ----------
import json
import re

import requests

from tools import LIFTOSAUR_COMMIT, LIFTOSAUR_INDEX, LIFTOSAUR_RAW, PROGRAM_SECTIONS

LIST_URL = f"https://api.github.com/repos/astashov/liftosaur/contents/programs/builtin?ref={LIFTOSAUR_COMMIT}"
REQUEST_TIMEOUT_SECONDS = 30


def front_matter(markdown: str) -> dict[str, str]:
    """Read the key: value lines between the opening --- lines of a program file."""
    match = re.match(r"---\n(.*?)\n---\n", markdown, re.S)
    fields = {}
    for line in match.group(1).splitlines() if match else []:
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip().strip('"')
    return fields


def has_sections(markdown: str, wanted: list[str]) -> bool:
    """True when every heading in wanted appears as a "## " heading."""
    headings = set(re.findall(r"^## (.+?)\s*$", markdown, re.M))
    return all(heading in headings for heading in wanted)


def main() -> None:
    files = [item["name"] for item in requests.get(LIST_URL, timeout=REQUEST_TIMEOUT_SECONDS).json()]
    rows = []
    for file in sorted(name for name in files if name.endswith(".md")):
        markdown = requests.get(LIFTOSAUR_RAW + file, timeout=REQUEST_TIMEOUT_SECONDS).text
        fields = front_matter(markdown)
        days = fields.get("frequency", "")
        rows.append({
            "file": file,
            "name": fields.get("name", file),
            "author": fields.get("author", ""),
            "source_url": fields.get("url", ""),
            "days": int(days) if days.isdigit() else None,
            "experience": fields.get("age", ""),
            "minutes": fields.get("duration", ""),
            "goal": fields.get("goal", ""),
            "standard_sections": has_sections(markdown, PROGRAM_SECTIONS),
        })
    LIFTOSAUR_INDEX.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print(f"{len(rows)} programs written; {sum(r['standard_sections'] for r in rows)} have the standard sections.")


if __name__ == "__main__":
    main()
