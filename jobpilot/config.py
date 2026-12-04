"""Loads targets.yaml and filters.yaml."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
TARGETS_FILE = ROOT / "targets.yaml"
FILTERS_FILE = ROOT / "filters.yaml"

# Block names in targets.yaml that are polled. "todo" is never polled.
POLLED_KINDS = ("workday", "greenhouse", "lever", "ashby", "smartrecruiters", "custom_json", "html")


@dataclass
class Target:
    company: str
    kind: str                       # block name in targets.yaml
    params: dict[str, Any] = field(default_factory=dict)
    disabled: bool = False
    reason: str = ""


def load_targets(path: Path = TARGETS_FILE) -> list[Target]:
    data = yaml.safe_load(path.read_text()) or {}
    targets: list[Target] = []
    seen: set[str] = set()
    for kind in POLLED_KINDS:
        for entry in data.get(kind) or []:
            entry = dict(entry)
            company = str(entry.pop("company"))
            if company in seen:
                raise ValueError(f"duplicate company in targets.yaml: {company}")
            seen.add(company)
            targets.append(Target(
                company=company,
                kind=kind,
                disabled=bool(entry.pop("disabled", False)),
                reason=str(entry.pop("reason", "") or ""),
                params=entry,
            ))
    return targets


def load_filters(path: Path = FILTERS_FILE) -> dict[str, Any]:
    return yaml.safe_load(path.read_text()) or {}
