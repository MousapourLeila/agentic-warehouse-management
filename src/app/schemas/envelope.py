from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class EnvelopeSuccess(BaseModel):
    ok: bool = True
    data: object


class EnvelopeErrorDetail(BaseModel):
    type: str
    message: str
    details: Optional[dict] = None


class EnvelopeError(BaseModel):
    ok: bool = False
    error: EnvelopeErrorDetail


def success(data: object) -> EnvelopeSuccess:
    return EnvelopeSuccess(data=data)


def error(kind: str, message: str, details: Optional[dict] = None) -> EnvelopeError:
    return EnvelopeError(error=EnvelopeErrorDetail(type=kind, message=message, details=details))
