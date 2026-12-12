from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="Starter API")


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "Starter API"


@app.get("/api/health", response_model=Health)
def health() -> Health:
    return Health()
