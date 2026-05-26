import json
import os
from datetime import datetime

_HERE = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(os.getenv("DATA_DIR", os.path.join(_HERE, "data")), "settings.json")


def _load() -> dict:
    if not os.path.exists(DATA_FILE):
        return {}
    with open(DATA_FILE) as f:
        return json.load(f)


def _save(data: dict) -> None:
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)


def increment_stats(book_title: str) -> None:
    data = _load()
    stats = data.get("stats", {"total_books": 0, "last_book": "", "last_date": ""})
    stats["total_books"] += 1
    stats["last_book"] = book_title
    stats["last_date"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    data["stats"] = stats
    _save(data)


def get_stats() -> dict:
    """Retourne les stats sans les modifier."""
    data = _load()
    return data.get("stats", {"total_books": 0, "last_book": "—", "last_date": "—"})
