"""Validate local Markdown links without network access."""

import re
from pathlib import Path
from urllib.parse import unquote


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LINK_PATTERN = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")


def check_links(root: Path = PROJECT_ROOT):
    failures = []
    markdown_files = [root / "README.md", root / "CONTRIBUTING.md", root / "SECURITY.md"]
    markdown_files.extend(sorted((root / "docs").rglob("*.md")))

    for document in markdown_files:
        if not document.exists():
            continue
        text = document.read_text(encoding="utf-8")
        for match in LINK_PATTERN.finditer(text):
            target = match.group(1).strip()
            if target.startswith("<") and target.endswith(">"):
                target = target[1:-1]
            if not target or target.startswith(("#", "http://", "https://", "mailto:")):
                continue
            target = unquote(target.split("#", 1)[0])
            resolved = (document.parent / target).resolve()
            if not resolved.exists():
                line = text.count("\n", 0, match.start()) + 1
                failures.append(f"{document.relative_to(root)}:{line} -> {target}")
    return failures


def main() -> int:
    failures = check_links()
    if failures:
        print("Invalid local Markdown links:")
        for failure in failures:
            print(f"- {failure}")
        return 1
    print("Local Markdown link check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
