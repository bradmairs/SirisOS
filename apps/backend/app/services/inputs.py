"""Checks shared by the routes that change saved data (12.63).

A value the screens can't read must never be saved: one impossible date or empty title used to stop a whole screen
loading, because everything in its file is read together.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import HTTPException
from pydantic import AfterValidator, BaseModel, ValidationError
from pydantic_core import PydanticUndefined


def _real_day(value: str) -> str:
    """A day that exists, in a sensible range ("2026-02-31" matches the pattern but isn't one). Empty is left alone."""
    if not value:
        return value
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{value} isn't a real date.") from None
    if not 1900 <= day.year <= 2200:
        raise ValueError(f"{value} is too far away to be right.")
    return value


# Use with Field(pattern=...) on what a route takes in, not on saved documents: those must still load. For one in the
# address or a form write `day: Annotated[IsoDay, Query(pattern=...)]`: `day: IsoDay = Query(...)` drops the check (12.67.5).
IsoDay = Annotated[str, AfterValidator(_real_day)]


def change(item: BaseModel, changes: dict[str, Any]) -> None:
    """Make `changes` to a saved item, checked against its own model first, so what's saved can always be read back.
    None clears a field that may be empty; one that may not goes back to its default, or stays as it was."""
    fields = type(item).model_fields
    wanted = item.model_dump()
    for key, value in changes.items():
        if value is None and key in fields:
            field = fields[key]
            try:
                type(item).model_validate({**wanted, key: None})
            except ValidationError:
                if field.default is PydanticUndefined:
                    continue
                value = field.default
        wanted[key] = value
    try:
        checked = type(item).model_validate(wanted)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise HTTPException(status_code=422, detail=f"{'.'.join(map(str, first['loc']))}: {first['msg']}") from None
    for key in changes:
        if key in fields:
            setattr(item, key, getattr(checked, key))
