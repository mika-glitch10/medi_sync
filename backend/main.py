from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api.expiry import router as expiry_router
from backend.api.explain import router as explain_router
from backend.api.forecast import router as forecast_router
from backend.api.health import router as core_router
from backend.api.optimizer import router as optimizer_router
from backend.api.proposals import router as proposals_router
from backend.config import settings
from backend.database import Base, engine


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(core_router)
app.include_router(forecast_router)
app.include_router(expiry_router)
app.include_router(optimizer_router)
app.include_router(explain_router)
app.include_router(proposals_router)
