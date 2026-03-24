import json
from pathlib import Path
from typing import Any

import jsonschema
from jsonschema import Draft202012Validator

from app.config import settings

_validator: Draft202012Validator | None = None


def load_schema() -> dict[str, Any]:
    path = settings.resolved_schema_path()
    return json.loads(path.read_text(encoding="utf-8"))


def get_validator() -> Draft202012Validator:
    global _validator
    if _validator is None:
        schema = load_schema()
        _validator = Draft202012Validator(schema)
    return _validator


def validate_extraction(data: dict[str, Any]) -> tuple[bool, str | None]:
    try:
        get_validator().validate(data)
        return True, None
    except jsonschema.ValidationError as e:
        return False, e.message
