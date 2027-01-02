"""Fail when the Claude instructions loaded for an area of work outgrow their budget.

Counts only what lives in this repo. `CLAUDE.md`, rules without `paths:` and skill descriptions
load at session start; a rule with `paths:` joins the first time Claude touches a matching file
and stays for the rest of the session. An area is measured by its heaviest file; a session that
touches several loads the union of their rules, which can be more. Run from the repo root:
`make context-budget`.
"""

import re
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

SESSION_START_BUDGET = 20_500
CANON_DIR = Path.home() / ".claude" / "optional"
OVER_BUDGET_STEPS = """Over budget. In this order:
  1. Read every unmarked file listed above, largest first, including files this change did not
     touch. Remove text that repeats another loaded file or that the code already states.
  2. Only if step 1 found nothing to remove, raise the budget in AREAS, and say in the commit
     which files were searched."""
FRONTMATTER_PATHS = re.compile(r'\A---\npaths:\n((?:  - "[^"]+"\n)+)---\n')
SKILL_DESCRIPTION = re.compile(r"^description:.*$", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class Rule:
    name: str
    size: int
    globs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Area:
    budget: int
    include: tuple[str, ...]
    exclude: tuple[str, ...] = ()


AREAS: dict[str, Area] = {
    "backend app": Area(budget=58_300, include=("backend/app/**/*",), exclude=("backend/app/shared/**",)),
    "backend shared": Area(budget=61_000, include=("backend/app/shared/**/*",)),
    "backend tests": Area(budget=38_000, include=("backend/tests/**/*",)),
    "frontend src": Area(
        budget=31_000,
        include=("frontend/src/**/*",),
        exclude=("frontend/src/**/*.test.*", "frontend/src/test/**"),
    ),
    "frontend tests": Area(
        budget=42_000,
        include=("frontend/src/**/*.test.*", "frontend/src/test/**/*", "frontend/e2e/**/*"),
    ),
}


def read_globs(text: str) -> tuple[str, ...]:
    match = FRONTMATTER_PATHS.match(text)
    return tuple(re.findall(r'"([^"]+)"', match.group(1))) if match else ()


def load_rules(root: Path) -> tuple[Rule, ...]:
    return tuple(
        Rule(name=str(path.relative_to(root)), size=path.stat().st_size, globs=read_globs(path.read_text()))
        for path in sorted(root.glob(".claude/rules/**/*.md"))
    )


def session_start_files(*, root: Path, rules: tuple[Rule, ...]) -> dict[str, int]:
    descriptions = {
        f"{path.relative_to(root)} (description)": len(SKILL_DESCRIPTION.search(path.read_text()).group().encode())
        for path in sorted(root.glob(".claude/skills/*/SKILL.md"))
    }
    always_on_rules = {rule.name: rule.size for rule in rules if not rule.globs}
    return {"CLAUDE.md": (root / "CLAUDE.md").stat().st_size} | always_on_rules | descriptions


def is_canon_copy(name: str) -> bool:
    relative = PurePosixPath(name).relative_to(".claude") if name.startswith(".claude/") else None
    return relative is not None and (CANON_DIR / relative).is_file()


def matching_rules(*, path: PurePosixPath, rules: tuple[Rule, ...]) -> dict[str, int]:
    return {rule.name: rule.size for rule in rules if any(path.full_match(glob) for glob in rule.globs)}


def area_files(*, root: Path, area: Area) -> tuple[PurePosixPath, ...]:
    found = {
        PurePosixPath(path.relative_to(root))
        for glob in area.include
        for path in root.glob(glob)
        if path.is_file() and "__pycache__" not in path.parts
    }
    return tuple(sorted(path for path in found if not any(path.full_match(glob) for glob in area.exclude)))


def report(line: str) -> None:
    sys.stdout.write(f"{line}\n")


def report_area(*, name: str, files: dict[str, int], budget: int, heaviest: str) -> bool:
    total = sum(files.values())
    report(f"  {name:<15} {total:>7,} / {budget:,} B{heaviest}")
    if total <= budget:
        return True

    report(f"      over by {total - budget:,} B")
    for file_name, size in sorted(files.items(), key=lambda item: -item[1]):
        marker = "  [canon copy: trim in ~/.claude/optional, not here]" if is_canon_copy(file_name) else ""
        report(f"      {size:>7,}  {file_name}{marker}")

    return False


def main() -> int:
    root = Path.cwd()
    rules = load_rules(root)
    start = session_start_files(root=root, rules=rules)
    is_passed = report_area(name="session start", files=start, budget=SESSION_START_BUDGET, heaviest="")

    for name, area in AREAS.items():
        loaded = {path: matching_rules(path=path, rules=rules) for path in area_files(root=root, area=area)}
        if not any(loaded.values()):
            report(f"  {name}: no rule matches any file — the area globs or the frontmatter parsing is broken")
            is_passed = False
            continue

        heaviest = max(loaded, key=lambda path: sum(loaded[path].values()))
        is_passed &= report_area(
            name=name,
            files=start | loaded[heaviest],
            budget=area.budget,
            heaviest=f"  ({heaviest})",
        )

    if not is_passed:
        report(OVER_BUDGET_STEPS)

    return 0 if is_passed else 1


if __name__ == "__main__":
    sys.exit(main())
