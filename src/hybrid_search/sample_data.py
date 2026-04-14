from __future__ import annotations

import json
from typing import Any

from .config import get_settings


def load_articles() -> list[dict[str, Any]]:
    settings = get_settings()
    with settings.data_path.open("r", encoding="utf-8") as handle:
        return json.load(handle)
