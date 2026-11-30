"""Loading of versioned reference data from `data/` (4.1, 4.3)."""

import json
from pathlib import Path
from typing import Any, Final

PROJECT_ROOT: Final = Path(__file__).resolve().parent.parent
DATA_DIR: Final = PROJECT_ROOT / "data"
SCHEMA_DIR: Final = DATA_DIR / "schemas"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_data(name: str) -> Any:
    return load_json(DATA_DIR / f"{name}.json")


def load_schema(name: str) -> Any:
    return load_json(SCHEMA_DIR / f"{name}.schema.json")
