"""JSON answers that always go out (12.63).

JSON has no "not a number" or "infinity". One such figure anywhere in an answer (an average of nothing, a reading
divided by zero, a number too big to hold) made the whole answer fail, and the screen with it. It goes out as empty.
"""

from __future__ import annotations

import math
from typing import Any

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


def finite(value: Any) -> Any:
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [finite(v) for v in value]
    return value


class SafeJSONResponse(JSONResponse):
    def render(self, content: Any) -> bytes:
        try:
            return super().render(content)
        except ValueError:
            return super().render(finite(content))


async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
    """What FastAPI says about a bad request, even when what was sent can't itself be written as JSON."""
    return SafeJSONResponse({"detail": jsonable_encoder(exc.errors())}, status_code=422)


async def too_far(_: Request, __: Exception) -> JSONResponse:
    """A date near the end of the calendar, plus a week: a bad request, not a fault."""
    return JSONResponse({"detail": "That date or number is too far out of range."}, status_code=422)
