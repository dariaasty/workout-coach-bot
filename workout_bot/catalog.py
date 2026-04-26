from __future__ import annotations

import json
from pathlib import Path


BLOCK_LABELS = {
    "upper": "Верх",
    "lower": "Низ",
    "back": "Спина",
    "cardio": "Кардио",
}


def load_catalog() -> dict:
    path = Path(__file__).with_name("catalog_seed.json")
    return json.loads(path.read_text(encoding="utf-8"))


def exercise_by_name(name: str) -> dict | None:
    catalog = load_catalog()
    for block_name in ("upper", "lower", "back"):
        for item in catalog[block_name]:
            if item["name"] == name:
                return item
    return None


def exercise_by_index(block_type: str, index: int) -> dict | None:
    catalog = load_catalog()
    items = catalog.get(block_type, [])
    if not isinstance(items, list):
        return None
    if 0 <= index < len(items):
        return items[index]
    return None
