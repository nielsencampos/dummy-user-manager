"""
Common Schemas

Pydantic models of the responses that do not belong to one resource: the health checks and the
errors.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """
    Answer of a health check that passed.
    """

    status: Literal["ok"] = Field(description="Always `ok`", default="ok")


class ErrorResponse(BaseModel):
    """
    An error with one message.
    """

    detail: str = Field(description="What went wrong", examples=["Invalid or expired token."])


class ValidationErrorItem(BaseModel):
    """
    One thing wrong with a request. It never quotes the rejected input.
    """

    type: str = Field(description="Kind of error", examples=["string_too_short"])
    loc: list[str | int] = Field(
        description="Where the error is: `body`, `query` or `path`, then the field",
        examples=[["body", "password"]],
    )
    msg: str = Field(
        description="What is wrong", examples=["String should have at least 8 characters"]
    )


class ValidationErrorResponse(BaseModel):
    """
    Every error found while validating a request.
    """

    detail: list[ValidationErrorItem] = Field(description="The errors, at least one")
