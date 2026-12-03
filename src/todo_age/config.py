"""Read optional settings from [tool.todo-age] in the repo's pyproject.toml."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    tags: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    # Lines of pyproject.toml holding [tool.todo-age], so `tags = ["TODO"]` isn't reported as a marker.
    own_lines: frozenset[int] = frozenset()


def load(root: Path) -> Config:
    path = root / "pyproject.toml"
    if not path.is_file():
        return Config()
    try:
        text = path.read_text(encoding="utf-8")
        data = tomllib.loads(text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"can't read {path.name}: {exc}") from None

    section = data.get("tool", {}).get("todo-age", {})
    if not isinstance(section, dict):
        raise ConfigError("[tool.todo-age] in pyproject.toml must be a table")
    unknown = sorted(set(section) - {"tags", "exclude"})
    if unknown:
        raise ConfigError(f"unknown key in [tool.todo-age]: {', '.join(unknown)}")
    return Config(_strings(section, "tags"), _strings(section, "exclude"), _section_lines(text))


def _section_lines(text: str) -> frozenset[int]:
    lines, inside = set(), False
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("["):
            inside = stripped.replace(" ", "").replace('"', "").startswith("[tool.todo-age]")
        if inside:
            lines.add(number)
    return frozenset(lines)


def _strings(section: dict, key: str) -> tuple[str, ...]:
    value = section.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"[tool.todo-age] {key} must be a list of strings")
    return tuple(v.strip() for v in value if v.strip())
