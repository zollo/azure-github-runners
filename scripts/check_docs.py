#!/usr/bin/env python3
"""Check that docs/reference.md lists every input and output, with its default.

    python scripts/check_docs.py

Knows only the formatting that `terraform fmt` produces for variables.tf.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

BLOCK = re.compile(r'^(variable|output) "(\w+)" \{\n(.*?)^\}', re.M | re.S)
DEFAULT = re.compile(r"^  default\s+= (.+)$", re.M)
# Attributes on the first level of a variable's object type.
ATTRIBUTE = re.compile(r"^    (\w+)\s+= (.+)$", re.M)
ROW = re.compile(r"^\| `(\w+)` \| (.+?) \|", re.M)


def attribute_default(value: str) -> str:
    if not value.startswith("optional("):
        return "required"
    if value == "optional(object({":  # The default follows the nested type.
        return "?"
    _, comma, default = value.removesuffix(")").partition(", ")
    return f"`{default}`" if comma else "`null`"


def expected() -> dict[str, dict[str, str | None]]:
    """Heading in the reference -> name -> default, or None where it has no such column."""
    sections: dict[str, dict[str, str | None]] = {"required": {}, "optional": {}, "outputs": {}}
    source = (ROOT / "variables.tf").read_text() + (ROOT / "outputs.tf").read_text()
    for kind, name, body in BLOCK.findall(source):
        if kind == "output":
            sections["outputs"][name] = None
            continue
        default = DEFAULT.search(body)
        if default:
            sections["optional"][name] = f"`{default[1]}`"
        else:
            sections["required"][name] = None
        type_ = re.search(r"^  type\s+= (?:map\()?object\(\{\n(.*?)^  \}\)", body, re.M | re.S)
        if type_:
            sections[name] = {n: attribute_default(v) for n, v in ATTRIBUTE.findall(type_[1])}
    return sections


def documented() -> dict[str, dict[str, str]]:
    headings = {"Required inputs": "required", "Optional inputs": "optional", "Outputs": "outputs"}
    sections: dict[str, dict[str, str]] = {}
    current = ""
    for part in re.split(r"^(?=##)", (ROOT / "docs/reference.md").read_text(), flags=re.M):
        heading = part.partition("\n")[0].lstrip("# ")
        # Sub-headings without a name of their own belong to the section above.
        if heading in headings or heading.startswith("`"):
            current = headings.get(heading, heading.strip("`"))
        sections.setdefault(current, {}).update(ROW.findall(part))
    return sections


def main() -> int:
    problems = []
    docs = documented()
    for section, names in expected().items():
        rows = docs.get(section, {})
        problems += [f"{section}: {name} is missing" for name in names.keys() - rows.keys()]
        problems += [f"{section}: {name} doesn't exist" for name in rows.keys() - names.keys()]
        for name, default in names.items():
            if default in (None, "?") or name not in rows:
                continue
            if rows[name] != default and not (rows[name] == "none" and default == "`null`"):
                problems.append(f"{section}: {name} is {default}, not {rows[name]}")
    for problem in sorted(problems):
        print(f"docs/reference.md: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
