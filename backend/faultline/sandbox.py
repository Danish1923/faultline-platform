"""Optional isolated Docker controller. Never accepts code, commands or image names."""
from fastapi import FastAPI, Depends, HTTPException, Header
import os
import hmac
from threading import BoundedSemaphore
from pydantic import BaseModel, Field
from typing import Literal
from .workflow import run_trusted_case
from .runner import run_source_case

app = FastAPI(title="FAULTLINE sandbox controller")
slots = BoundedSemaphore(2)


def authenticate(x_sandbox_key: str = Header(default="")):
    key = os.getenv("SANDBOX_KEY", "")
    if len(key) < 24 or not hmac.compare_digest(key, x_sandbox_key):
        raise HTTPException(401, "Invalid sandbox key")


class Case(BaseModel):
    case: Literal["pricing-zero"]


class SourceCase(BaseModel):
    before: str = Field(max_length=100000)
    after: str = Field(max_length=100000)
    function: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,100}$")
    left: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,100}$")
    right: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,100}$")


@app.post("/verify", dependencies=[Depends(authenticate)])
def verify(case: Case | SourceCase):
    if not slots.acquire(blocking=False):
        raise HTTPException(503, "Sandbox busy")
    try:
        if isinstance(case, SourceCase):
            return run_source_case(case.model_dump())
        return run_trusted_case()
    finally:
        slots.release()
