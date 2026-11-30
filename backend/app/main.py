from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import (
    auth,
    manuscripts,
    manuscripts_correction,
    manuscripts_summary,
    manuscripts_transcription,
    manuscripts_translation,
    model_settings,
    password,
    sharing,
)

app = FastAPI(title="Manulator API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(manuscripts.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(password.router, prefix="/api")
app.include_router(sharing.router, prefix="/api")
app.include_router(model_settings.router, prefix="/api")

app.include_router(manuscripts_transcription.router, prefix="/api")

app.include_router(manuscripts_translation.router, prefix="/api")
app.include_router(manuscripts_summary.router, prefix="/api")

app.include_router(manuscripts_correction.router, prefix="/api")


@app.get("/")
def root():
    return {"message": "Hello this is the Manulator-App"}


@app.get("/api/health")
def health():
    return {"status": "ok"}
