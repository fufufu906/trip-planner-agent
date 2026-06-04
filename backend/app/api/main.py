"""FastAPI main application"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from ..config import get_settings, validate_config, print_config
from .routes import trip, poi, map as map_routes

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ==========================================
    # 🟢 yield 之前的代码：相当于原本的 "startup"
    # ==========================================
    print("\n" + "=" * 60)
    print(f"[Start] {settings.app_name} v{settings.app_version}")
    print("=" * 60)
    print_config()

    try:
        validate_config()
        print("\n[OK] Config validation passed")
    except ValueError as e:
        print(f"\n[ERR] Config validation failed:\n{e}")
        raise

    print("\n" + "=" * 60)
    print("API Docs: http://localhost:8000/docs")
    print("ReDoc: http://localhost:8000/redoc")
    print("=" * 60 + "\n")

    # ⏸️ 挂起：服务器正式启动，开始接收 HTTP 请求
    yield

    # ==========================================
    # 🔴 yield 之后的代码：相当于原本的 "shutdown"
    # ==========================================
    print("\n" + "=" * 60)
    print("[Shutdown] Application shutting down...")
    print("=" * 60 + "\n")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="LangGraph-based intelligent travel planner API",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.get_cors_origins_list(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(trip.router, prefix="/api")
app.include_router(poi.router, prefix="/api")
app.include_router(map_routes.router, prefix="/api")


@app.get("/")
async def root():
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "status": "running",
        "framework": "LangGraph",
        "docs": "/docs",
        "redoc": "/redoc"
    }


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": settings.app_name,
        "version": settings.app_version
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.api.main:app",
        host=settings.host,
        port=settings.port,
        reload=True
    )
