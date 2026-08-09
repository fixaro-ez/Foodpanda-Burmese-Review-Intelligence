from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from ..auth import AuthUser, get_current_user
from ..models.scraping import (
    ScrapeCancelResponse,
    ScrapeDetectResponse,
    ScrapeReadiness,
    ScrapeRequest,
    ScrapeRunHistory,
    ScrapeRunResponse,
    ScrapeRunStatus,
)
from ..services.scraping import (
    ScrapeConflictError,
    ScrapeNotFoundError,
    ScrapePreflightError,
    cancel_scrape,
    delete_scrape_history_run,
    detect_scrape_target,
    get_scrape_history,
    get_scrape_readiness,
    get_scrape_status,
    start_scrape,
    stream_scrape_events,
)

router = APIRouter()


@router.post("/run", response_model=ScrapeRunResponse)
async def trigger_scrape(
    body: ScrapeRequest,
    user: AuthUser = Depends(get_current_user),
):
    """Queue a manual Foodpanda scrape."""
    try:
        run_id = await start_scrape(
            source=body.source,
            url=body.url,
            entity_name=body.entity_name,
            max_reviews=body.max_reviews,
            headless=body.headless,
            user_id=user.user_id,
            run_full_pipeline=body.run_full_pipeline,
        )
    except ScrapePreflightError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ScrapeConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return ScrapeRunResponse(
        run_id=run_id,
        status="queued",
        message=f"{body.source.capitalize()} scrape queued for '{body.entity_name}'",
    )


@router.get("/status/{run_id}", response_model=ScrapeRunStatus)
async def scrape_status(
    run_id: str,
    user: AuthUser = Depends(get_current_user),
):
    result = await get_scrape_status(run_id, user.user_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return result


@router.get("/events/{run_id}")
async def scrape_events(
    run_id: str,
    user: AuthUser = Depends(get_current_user),
):
    """Authenticated server-sent progress snapshots."""
    if await get_scrape_status(run_id, user.user_id) is None:
        raise HTTPException(status_code=404, detail="Run not found")

    async def event_stream():
        async for payload in stream_scrape_events(run_id, user.user_id):
            yield f"data: {payload}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/cancel/{run_id}", response_model=ScrapeCancelResponse)
async def cancel_run(
    run_id: str,
    user: AuthUser = Depends(get_current_user),
):
    try:
        status = await cancel_scrape(run_id, user.user_id)
    except ScrapeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ScrapeCancelResponse(
        run_id=run_id,
        status=status,
        message=(
            "Cancellation requested. The browser worker will stop at its next safe checkpoint."
            if status == "cancelling"
            else f"Run is already {status}."
        ),
    )


@router.get("/history", response_model=list[ScrapeRunHistory])
async def scrape_history(
    limit: int = Query(default=20, ge=1, le=100),
    user: AuthUser = Depends(get_current_user),
):
    return await get_scrape_history(limit=limit, user_id=user.user_id)


@router.delete("/history/{run_id}", status_code=204)
async def remove_history_run(
    run_id: str,
    user: AuthUser = Depends(get_current_user),
):
    try:
        removed = await delete_scrape_history_run(run_id, user.user_id)
    except ScrapeConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not removed:
        raise HTTPException(status_code=404, detail="Run history entry not found")
    return Response(status_code=204)


@router.get("/detect", response_model=ScrapeDetectResponse)
async def detect_source(
    url: str = Query(min_length=1, max_length=2048),
    user: AuthUser = Depends(get_current_user),
):
    return detect_scrape_target(url)


@router.get("/readiness", response_model=ScrapeReadiness)
async def scrape_readiness(
    user: AuthUser = Depends(get_current_user),
):
    return await get_scrape_readiness()
