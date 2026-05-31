from __future__ import annotations

import os

from hagstrust.api.services import (
    AdapterListingService,
    BatchPlanningService,
    BatchStatusService,
    FeedbackService,
    LinkedCandidateService,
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
        from fastapi import FastAPI, HTTPException
        from fastapi.middleware.cors import CORSMiddleware
    except ImportError as err:
        raise RuntimeError(
            "FastAPI is not installed. Add the API runtime dependency before "
            "serving hagstrust.api.fastapi_app:create_app."
        ) from err

    from hagstrust.api.routes import games as games_routes
    from hagstrust.api.routes import heatmap as heatmap_routes
    from hagstrust.api.routes import jobs as jobs_routes
    from hagstrust.api.routes import maps as maps_routes
    from hagstrust.api.routes import similarity as similarity_routes
    from hagstrust.api.state import lifespan
    from hagstrust.observability import RequestIdMiddleware, setup_metrics

    app = FastAPI(title="Hagstrust Enterprise API", lifespan=lifespan)
    app.include_router(games_routes.router)
    app.include_router(jobs_routes.router)
    app.include_router(similarity_routes.router)
    app.include_router(heatmap_routes.router)
    app.include_router(maps_routes.router)
    cors_origins = _resolve_cors_origins()
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["*"],
        )
    app.add_middleware(RequestIdMiddleware)
    setup_metrics(app)
    planning_service = BatchPlanningService()
    adapter_service = AdapterListingService(planning_service.adapter_registry)
    batch_status_service = BatchStatusService()
    linked_candidate_service = LinkedCandidateService()
    feedback_service = FeedbackService()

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

    @app.get(
        "/v1/accounts/{tenant_id}/{game_key}/{platform_key}/"
        "{external_user_id}/linked-candidates"
    )
    def list_linked_candidates(
        tenant_id: str,
        game_key: str,
        platform_key: str,
        external_user_id: str,
        limit: int = 10,
    ):
        return linked_candidate_service.list_linked_candidates(
            tenant_id=tenant_id,
            game_key=game_key,
            platform_key=platform_key,
            external_user_id=external_user_id,
            limit=limit,
        ).to_dict()

    @app.post("/v1/feedback/link")
    def submit_link_feedback(payload: dict):
        try:
            return feedback_service.submit_feedback(payload).to_dict()
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err)) from err

    @app.get("/v1/health")
    def health():
        return {"status": "ok"}

    return app
