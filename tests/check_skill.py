"""Check that a skill folder is complete and safe to publish.

Run as `python tests/check_skill.py skills/hacker-news-search`. It exits
non-zero and says why if the folder breaks a rule.
"""

import re
import sys
from pathlib import Path

import yaml

MAX_DESCRIPTION = 200
MAX_BYTES = 1_000_000
ALLOWED_SUFFIXES = {".md", ".py", ".txt", ".json", ".yaml", ".yml"}


def check(folder: Path) -> list[str]:
    """Find problems with a skill folder.

    Args:
        folder: The skill folder, which must hold a SKILL.md.

    Returns:
        A list of plain-language problems. Empty means the folder passes.

    Example:
        >>> check(Path("/nonexistent"))
        ['/nonexistent has no SKILL.md']
    """
    note = folder / "SKILL.md"
    if not note.is_file():
        return [f"{folder} has no SKILL.md"]
    problems = []
    text = note.read_text(encoding="utf-8")
    parts = re.split(r"^---[ \t]*$", text, maxsplit=2, flags=re.MULTILINE)
    if len(parts) != 3 or parts[0].strip() or not parts[2].strip():
        return ["SKILL.md needs YAML front matter and instructions"]
    info = yaml.safe_load(parts[1])
    if not isinstance(info, dict):
        return ["SKILL.md front matter must be a mapping"]
    if info.get("name") != folder.name:
        problems.append(f"name must match the folder name '{folder.name}'")
    description = info.get("description")
    if not isinstance(description, str) or not 1 <= len(description) <= MAX_DESCRIPTION:
        problems.append(f"description must be 1 to {MAX_DESCRIPTION} characters")
    if info.get("license") != "MIT":
        problems.append("front matter must say license: MIT")
    for ref in re.findall(r"\{baseDir\}/([\w./-]+)", parts[2]):
        if not (folder / ref).is_file():
            problems.append(f"SKILL.md names a missing file: {ref}")
    for path in sorted(folder.rglob("*")):
        if path.is_dir() or "__pycache__" in path.parts:
            continue
        if path.suffix not in ALLOWED_SUFFIXES:
            problems.append(f"unexpected file type: {path.relative_to(folder)}")
        elif path.stat().st_size > MAX_BYTES:
            problems.append(f"file too large: {path.relative_to(folder)}")
    return problems


def main(argv: list[str]) -> int:
    """Check each folder named on the command line.

    Args:
        argv: Folder paths.

    Returns:
        0 if every folder passes, 1 otherwise, 2 for a missing argument.
    """
    if not argv:
        print("Usage: check_skill.py <skill-folder>...", file=sys.stderr)
        return 2
    failed = False
    for name in argv:
        for problem in check(Path(name)):
            print(f"{name}: {problem}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
