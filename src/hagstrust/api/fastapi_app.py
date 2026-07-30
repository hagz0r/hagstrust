from __future__ import annotations

import os

from sqlalchemy import text

from hagstrust.api.services import (
    AdapterListingService,
    BatchPlanningService,
    BatchStatusService,
)

_DEFAULT_DEV_ORIGINS = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
)


def _resolve_cors_origins() -> list[str]:
    raw = os.environ.get("HAGSTRUST_CORS_ORIGINS")
    if raw is None:
        return list(_DEFAULT_DEV_ORIGINS)
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins


def create_app():
    try:
        from fastapi import FastAPI
        from fastapi.middleware.cors import CORSMiddleware
    except ImportError as err:
        raise RuntimeError(
            "FastAPI is not installed. Add the API runtime dependency before "
            "serving hagstrust.api.fastapi_app:create_app."
        ) from err

    from hagstrust.api.routes import auth as auth_routes
    from hagstrust.api.routes import games as games_routes
    from hagstrust.api.routes import heatmap as heatmap_routes
    from hagstrust.api.routes import jobs as jobs_routes
    from hagstrust.api.routes import maps as maps_routes
    from hagstrust.api.routes import ml as ml_routes
    from hagstrust.api.state import lifespan
    from hagstrust.observability import RequestIdMiddleware, setup_metrics

    app = FastAPI(title="Hagstrust Enterprise API", lifespan=lifespan)
    app.include_router(auth_routes.router)
    app.include_router(games_routes.router)
    app.include_router(jobs_routes.router)
    app.include_router(heatmap_routes.router)
    app.include_router(maps_routes.router)
    app.include_router(ml_routes.router)
    cors_origins = _resolve_cors_origins()
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["*"],
            # Session cookie + Bearer flows from the frontend (5173 -> 8000)
            # rely on credentialed requests. The browser drops the response
            # when this is missing, even though the preflight returns 200.
            allow_credentials=True,
        )
    app.add_middleware(RequestIdMiddleware)
    setup_metrics(app)
    planning_service = BatchPlanningService()
    adapter_service = AdapterListingService(planning_service.adapter_registry)
    batch_status_service = BatchStatusService()

    @app.post("/v1/batches/plan")
    def plan_batch(payload: dict):
        return planning_service.plan_batch(payload).to_dict()

    @app.get("/v1/adapters")
    def list_adapters():
        return adapter_service.list_adapters().to_dict()

    @app.get("/v1/batches/{tenant_id}/{batch_external_id}/status")
    def get_batch_status(
        tenant_id: str,
        batch_external_id: str,
        game_key: str | None = None,
        platform_key: str | None = None,
    ):
        return batch_status_service.get_batch_status(
            tenant_id=tenant_id,
            batch_external_id=batch_external_id,
            game_key=game_key,
            platform_key=platform_key,
        ).to_dict()

    @app.get("/v1/health")
    def health():
        return {"status": "ok"}

    @app.get("/livez")
    def livez():
        return {"status": "alive"}

    @app.get("/readyz")
    async def readyz():
        from pathlib import Path

        from fastapi import HTTPException

        checks = {}
        overall_ok = True

        # Postgres reachable?
        try:
            session_factory = app.state.session_factory
            async with session_factory() as session:
                await session.execute(text("SELECT 1"))
            checks["postgres"] = "ok"
        except Exception as err:
            checks["postgres"] = f"fail: {type(err).__name__}"
            overall_ok = False

        # ML atlas present?
        atlas_path = (
            Path(__file__).resolve().parents[3] / "data" / "ml" / "atlas_embeddings.npz"
        )
        if atlas_path.exists():
            checks["atlas"] = "ok"
        else:
            checks["atlas"] = "missing"
            overall_ok = False

        body = {"status": "ready" if overall_ok else "not_ready", "checks": checks}
        if not overall_ok:
            raise HTTPException(status_code=503, detail=body)
        return body

    return app
