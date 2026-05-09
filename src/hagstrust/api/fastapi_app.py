from __future__ import annotations

from hagstrust.api.services import BatchPlanningService


def create_app():
    try:
        from fastapi import FastAPI
    except ImportError as err:
        raise RuntimeError(
            "FastAPI is not installed. Add the API runtime dependency before "
            "serving hagstrust.api.fastapi_app:create_app."
        ) from err

    app = FastAPI(title="Hagstrust Enterprise API")
    planning_service = BatchPlanningService()

    @app.post("/v1/batches/plan")
    def plan_batch(payload: dict):
        return planning_service.plan_batch(payload).to_dict()

    @app.get("/v1/health")
    def health():
        return {"status": "ok"}

    return app
