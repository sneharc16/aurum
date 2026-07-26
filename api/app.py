"""AURUM FastAPI factory: typed, cached, observable, and repository-driven."""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Path as ApiPath, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.cache import AsyncTTLCache
from api.repository import JsonServingRepository, ServingRepository
from api.schemas import (
    CampaignUpliftReport,
    ChurnRiskResponse,
    ErrorDetail,
    ErrorEnvelope,
    HealthResponse,
    MemberSimulationRequest,
    MemberSimulationResponse,
    NudgeRecommendation,
    PortfolioBreakageResponse,
    ROISimulationRequest,
    ROISimulationResponse,
    UnclaimedResponse,
    ValueSummary,
)
from api.service import project_portfolio_roi, simulate_member_value

LOGGER = logging.getLogger("aurum.api")
MemberId = Annotated[str, ApiPath(min_length=2, max_length=64)]


class AurumAPIError(Exception):
    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, object]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def _error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, object]] | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    envelope = ErrorEnvelope(
        error=ErrorDetail(
            code=code,
            message=message,
            request_id=request_id,
            details=details,
        )
    )
    return JSONResponse(
        status_code=status_code,
        content=envelope.model_dump(mode="json"),
        headers={"X-Request-ID": request_id},
    )


def _default_repository() -> ServingRepository:
    if os.getenv("AURUM_REPOSITORY", "json").lower() == "bigquery":
        from api.bigquery_repository import BigQueryServingRepository

        project = os.getenv("GOOGLE_CLOUD_PROJECT")
        if not project:
            raise RuntimeError(
                "GOOGLE_CLOUD_PROJECT is required for AURUM_REPOSITORY=bigquery"
            )
        return BigQueryServingRepository(
            project=project,
            dataset=os.getenv("AURUM_BIGQUERY_DATASET", "aurum"),
        )
    configured_path = os.getenv("AURUM_DEMO_STORE")
    if configured_path:
        return JsonServingRepository.from_path(Path(configured_path))
    return JsonServingRepository()


def create_app(repository: ServingRepository | None = None) -> FastAPI:
    """Create an isolated app, allowing repository injection in tests."""

    repo = repository or _default_repository()
    portfolio_cache: AsyncTTLCache[dict[str, object]] = AsyncTTLCache(
        ttl_seconds=float(os.getenv("AURUM_PORTFOLIO_CACHE_TTL", "60"))
    )
    latency_samples: deque[float] = deque(maxlen=5_000)
    app = FastAPI(
        title="AURUM Benefit Value API",
        version="1.0.0",
        description=(
            "Read-only serving API over deterministic synthetic benefit-ledger "
            "and causally prioritized engagement outputs."
        ),
        openapi_tags=[
            {"name": "member", "description": "Universal member transparency."},
            {"name": "issuer", "description": "Portfolio economics and measurement."},
            {"name": "simulation", "description": "Read-only what-if projections."},
            {"name": "operations", "description": "Service health and telemetry."},
        ],
    )
    origins = [
        value.strip()
        for value in os.getenv(
            "AURUM_CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if value.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "X-Response-Time-Ms"],
    )
    app.state.repository = repo
    app.state.latency_samples = latency_samples

    @app.middleware("http")
    async def latency_and_request_id(request: Request, call_next: object) -> object:
        request_id = request.headers.get("X-Request-ID", "")
        if not request_id or len(request_id) > 128:
            request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)  # type: ignore[operator]
        duration_ms = (time.perf_counter() - started) * 1_000.0
        latency_samples.append(duration_ms)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time-Ms"] = f"{duration_ms:.2f}"
        LOGGER.info(
            json.dumps(
                {
                    "event": "request_complete",
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": round(duration_ms, 2),
                },
                sort_keys=True,
            )
        )
        return response

    @app.exception_handler(AurumAPIError)
    async def aurum_error_handler(
        request: Request,
        error: AurumAPIError,
    ) -> JSONResponse:
        return _error_response(
            request,
            status_code=error.status_code,
            code=error.code,
            message=error.message,
            details=error.details,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request,
        error: RequestValidationError,
    ) -> JSONResponse:
        details = [
            {
                "location": list(item["loc"]),
                "message": item["msg"],
                "type": item["type"],
            }
            for item in error.errors()
        ]
        return _error_response(
            request,
            status_code=422,
            code="VALIDATION_ERROR",
            message="The request did not satisfy the API contract.",
            details=details,
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(
        request: Request,
        error: Exception,
    ) -> JSONResponse:
        LOGGER.exception(
            "Unhandled AURUM API error",
            extra={"request_id": getattr(request.state, "request_id", "unknown")},
        )
        return _error_response(
            request,
            status_code=500,
            code="INTERNAL_ERROR",
            message="The service could not complete the request.",
        )

    async def member_summary_or_404(member_id: str) -> ValueSummary:
        payload = await repo.get_member_value_summary(member_id)
        if payload is None:
            raise AurumAPIError(
                status_code=404,
                code="MEMBER_NOT_FOUND",
                message=f"No serving snapshot exists for member {member_id}.",
            )
        return ValueSummary.model_validate(payload)

    async def member_unclaimed_or_404(member_id: str) -> UnclaimedResponse:
        payload = await repo.get_member_unclaimed(member_id)
        if payload is None:
            raise AurumAPIError(
                status_code=404,
                code="MEMBER_NOT_FOUND",
                message=f"No unclaimed-benefit snapshot exists for member {member_id}.",
            )
        return UnclaimedResponse.model_validate(payload)

    @app.get(
        "/healthz",
        response_model=HealthResponse,
        tags=["operations"],
        summary="Service readiness",
    )
    async def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            service="aurum-api",
            repository=repo.name,
            all_data_is_synthetic=True,
        )

    @app.get(
        "/v1/members/{member_id}/value-summary",
        response_model=ValueSummary,
        responses={404: {"model": ErrorEnvelope}},
        tags=["member"],
    )
    async def get_value_summary(member_id: MemberId) -> ValueSummary:
        return await member_summary_or_404(member_id)

    @app.get(
        "/v1/members/{member_id}/unclaimed",
        response_model=UnclaimedResponse,
        responses={404: {"model": ErrorEnvelope}},
        tags=["member"],
    )
    async def get_unclaimed(member_id: MemberId) -> UnclaimedResponse:
        return await member_unclaimed_or_404(member_id)

    @app.get(
        "/v1/members/{member_id}/nudges/next-best",
        response_model=NudgeRecommendation,
        responses={404: {"model": ErrorEnvelope}},
        tags=["member"],
    )
    async def get_next_best_nudge(member_id: MemberId) -> NudgeRecommendation:
        payload = await repo.get_next_best_nudge(member_id)
        if payload is None:
            raise AurumAPIError(
                status_code=404,
                code="NUDGE_NOT_FOUND",
                message="No positive-incremental nudge is currently queued.",
            )
        return NudgeRecommendation.model_validate(payload)

    @app.post(
        "/v1/members/{member_id}/simulate",
        response_model=MemberSimulationResponse,
        responses={404: {"model": ErrorEnvelope}, 422: {"model": ErrorEnvelope}},
        tags=["simulation"],
    )
    async def simulate_member(
        member_id: MemberId,
        simulation: MemberSimulationRequest,
    ) -> MemberSimulationResponse:
        summary = await member_summary_or_404(member_id)
        unclaimed = await member_unclaimed_or_404(member_id)
        try:
            return simulate_member_value(summary, unclaimed, simulation)
        except ValueError as exc:
            raise AurumAPIError(
                status_code=422,
                code="BENEFIT_NOT_SIMULATABLE",
                message=str(exc),
            ) from exc

    @app.get(
        "/v1/portfolio/breakage",
        response_model=PortfolioBreakageResponse,
        tags=["issuer"],
    )
    async def get_portfolio_breakage() -> PortfolioBreakageResponse:
        payload = await portfolio_cache.get_or_set(
            "portfolio_breakage",
            repo.get_portfolio_breakage,
        )
        return PortfolioBreakageResponse.model_validate(payload)

    @app.get(
        "/v1/portfolio/churn-risk",
        response_model=ChurnRiskResponse,
        tags=["issuer"],
    )
    async def get_churn_risk() -> ChurnRiskResponse:
        payload = await portfolio_cache.get_or_set(
            "portfolio_churn",
            repo.get_churn_risk,
        )
        return ChurnRiskResponse.model_validate(payload)

    @app.get(
        "/v1/campaigns/{campaign_id}/uplift-report",
        response_model=CampaignUpliftReport,
        responses={404: {"model": ErrorEnvelope}},
        tags=["issuer"],
    )
    async def get_campaign_report(
        campaign_id: Annotated[str, ApiPath(min_length=2, max_length=128)],
    ) -> CampaignUpliftReport:
        payload = await repo.get_campaign_report(campaign_id)
        if payload is None:
            raise AurumAPIError(
                status_code=404,
                code="CAMPAIGN_NOT_FOUND",
                message=f"No measured campaign exists for {campaign_id}.",
            )
        return CampaignUpliftReport.model_validate(payload)

    @app.post(
        "/v1/simulate/roi",
        response_model=ROISimulationResponse,
        tags=["simulation"],
    )
    async def simulate_roi(
        simulation: ROISimulationRequest,
    ) -> ROISimulationResponse:
        candidates = await repo.get_roi_candidates()
        return project_portfolio_roi(candidates, simulation)

    return app


app = create_app()
