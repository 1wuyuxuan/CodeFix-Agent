
from fastapi import FastAPI
from pydantic import BaseModel

from app.api.routes.repositories import router as repositories_router
from app.api.routes.code_files import router as code_files_router
from app.api.routes.indexing import router as indexing_router

from app.api.routes.repair_tasks import router as repair_tasks_router

from app.api.routes.dependency_graph import (
    router as dependency_graph_router,
)

from app.api.routes.diagnosis import router as diagnosis_router

class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


app = FastAPI(
    title="CodeFix Agent API",
    description="AI-powered repository bug diagnosis and repair platform.",
    version="0.1.0",
)

app.include_router(repositories_router)

app.include_router(code_files_router)

app.include_router(indexing_router)

app.include_router(repair_tasks_router)

app.include_router(dependency_graph_router)

app.include_router(diagnosis_router)

@app.get("/")
def read_root():
    return {
        "name": "CodeFix Agent",
        "version": "0.1.0",
        "message": "CodeFix Agent API is running.",
    }


@app.get("/health", response_model=HealthResponse)
def health_check():
    return HealthResponse(
        status="ok",
        service="codefix-agent",
        version="0.1.0",
    )
