"""Authenticated public catalog and DB-authorized administration; no credential output."""

from fastapi import APIRouter, Depends, Request

from app.agents.media_http import MediaServiceError
from app.agents.video_options import VideoOptionsView, read_video_options
from app.auth.routes import DB, PrincipalDep, require_csrf
from app.catalog import schemas as s
from app.catalog.parameters import VIDEO_PRICE_FIELDS, read_parameters
from app.catalog.service import CatalogService
from app.common.errors import ErrorResponse
from app.common.types import Quote

router = APIRouter(
    prefix="/api/v1",
    responses={status: {"model": ErrorResponse} for status in (401, 403, 409, 422)},
)


def service(request, session):
    return CatalogService(session, mode=request.app.state.settings.mode)


@router.get("/agents", response_model=list[s.AgentVersion], operation_id="list_agents")
def agents(request: Request, session: DB, principal: PrincipalDep):
    return service(request, session).list_agents()


class PricedVideoOptions(VideoOptionsView):
    prices: dict[int, int]


@router.get("/video-options", response_model=PricedVideoOptions, operation_id="video_options")
def video_options(request: Request, session: DB, principal: PrincipalDep):
    service(request, session)._principal(principal)
    options = read_video_options(session, request.app.state.settings)
    config = read_parameters(session, request.app.state.settings.mode)
    prices = {
        seconds: price for seconds, field in VIDEO_PRICE_FIELDS.items()
        if seconds in options.duration_tiers and (price := getattr(config, field)) is not None
    }
    if not prices:
        raise MediaServiceError(public_message="当前没有可用的视频时长报价。")
    default = options.default_duration
    return PricedVideoOptions(
        prices=prices, duration_tiers=list(prices),
        default_duration=default if default in prices else min(prices),
        aspect_ratios=options.aspect_ratios,
    )


@router.post(
    "/quotes",
    response_model=Quote,
    operation_id="quote_generation",
    dependencies=[Depends(require_csrf)],
)
def quote(dto: s.QuoteRequest, request: Request, session: DB, principal: PrincipalDep):
    return service(request, session).quote_agent(principal, dto.input, dto.agent_id)


@router.get("/admin/agents", response_model=list[s.AgentVersion], operation_id="admin_agents")
def admin_agents(request: Request, session: DB, principal: PrincipalDep):
    catalog = service(request, session)
    catalog._principal(principal, admin=True)
    return catalog.list_agents(admin=True)


@router.post(
    "/admin/agents",
    response_model=s.AgentVersion,
    status_code=201,
    operation_id="publish_agent",
    dependencies=[Depends(require_csrf)],
)
def publish_agent(dto: s.AgentDraft, request: Request, session: DB, principal: PrincipalDep):
    result = service(request, session).publish_agent_version(principal, dto)
    session.commit()
    return result
