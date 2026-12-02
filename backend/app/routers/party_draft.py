"""签约方定向修订稿接口：授权片段检索、定向稿生成、授权/受理转交、

幂等外发、采纳送审与有权法务原始记录复核。业务规则全部在
``app.services.party_draft.PartyDraftService``，路由层只做参数搬运与错误映射。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.services.party_draft import PartyDraftError, party_draft_service

router = APIRouter(prefix="/api/party", tags=["签约方定向修订稿"])


def _error(exc: PartyDraftError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"ok": False, "code": exc.code, "message": exc.message},
    )


# ---------------------------------------------------------------- payloads
class GrantCreatePayload(BaseModel):
    agent_id: str
    授权签约方: str
    授权主体名称: str = ""
    关联申请编号: str = ""
    授权范围: list[str] = Field(default_factory=list)
    备注说明: str = ""


class GrantRevokePayload(BaseModel):
    reason: str = ""


class IntakeCreatePayload(BaseModel):
    合同名称: str
    甲方: str
    乙方: str
    申请编号: str = ""
    合同编号: str = ""
    标的: str = ""
    合同金额: float | None = None
    签署日期: str = ""
    合同事实: str = ""
    当前受理对象: str = "甲方"
    agent_id: str = "agent-zhang"
    经办人姓名: str = "张法务"
    备注说明: str = ""


class HandoverPayload(BaseModel):
    new_party: str
    agent_id: str = "agent-zhang"
    reason: str = ""


class GenerateDraftPayload(BaseModel):
    agent_id: str = "agent-zhang"
    intake_id: int | None = None
    application_code: str | None = None
    target_party: str | None = None
    argument_keys: list[str] = Field(default_factory=list)
    fragment_ids: list[int] | None = None
    base_draft_id: int | None = None
    inherit_quotes_from_draft_id: int | None = None


class DraftViewQuery(BaseModel):
    agent_id: str | None = None
    acting_party: str | None = None


class DispatchPayload(BaseModel):
    receiver: str
    idempotency_key: str
    agent_id: str | None = None
    acting_party: str | None = None


class AdoptPayload(BaseModel):
    agent_id: str | None = None


class SubmitReviewPayload(BaseModel):
    agent_id: str = "agent-zhang"
    draft_id: int | None = None


# ---------------------------------------------------------------- agents / seed
@router.get("/agents")
def list_agents() -> dict[str, Any]:
    items = party_draft_service.list_agents()
    return {"ok": True, "items": items, "total": len(items)}


@router.post("/scenario/reset")
def reset_scenario() -> dict[str, Any]:
    counts = party_draft_service.reset_scenario()
    return {"ok": True, "message": "场景数据已重置为初始状态", "counts": counts}


# ---------------------------------------------------------------- evidence
@router.get("/evidence")
def list_evidence(
    agent_id: str | None = Query(default=None),
    acting_party: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    argument: str | None = Query(default=None),
    include_internal: bool = Query(default=False),
) -> dict[str, Any]:
    items = party_draft_service.list_evidence(
        agent_id=agent_id,
        acting_party=acting_party,
        keyword=keyword,
        argument=argument,
        include_internal=include_internal,
    )
    return {"ok": True, "items": items, "total": len(items)}


@router.get("/evidence/search")
def search_evidence(
    agent_id: str = Query(...),
    acting_party: str = Query(...),
    argument_keys: str = Query(default=""),
    keyword: str | None = Query(default=None),
) -> dict[str, Any]:
    keys = [k.strip() for k in argument_keys.split(",") if k.strip()] or None
    items = party_draft_service.search_authorized_fragments(
        agent_id, acting_party, argument_keys=keys, keyword=keyword
    )
    return {"ok": True, "items": items, "total": len(items)}


# ---------------------------------------------------------------- grants
@router.get("/grants")
def list_grants() -> dict[str, Any]:
    items = party_draft_service.list_grants()
    return {"ok": True, "items": items, "total": len(items)}


@router.post("/grants")
def create_grant(payload: GrantCreatePayload) -> dict[str, Any]:
    try:
        grant = party_draft_service.create_grant(payload.model_dump())
    except PartyDraftError as exc:
        return _error(exc)  # type: ignore[return-value]
    return {"ok": True, "message": f"授权 {grant['授权编号']} 已登记", "grant": grant}


@router.post("/grants/{grant_id}/revoke")
def revoke_grant(grant_id: int, payload: GrantRevokePayload) -> dict[str, Any]:
    try:
        grant = party_draft_service.revoke_grant(grant_id, payload.reason)
    except PartyDraftError as exc:
        return _error(exc)  # type: ignore[return-value]
    return {"ok": True, "message": f"授权 {grant['授权编号']} 已撤销", "grant": grant}


# ---------------------------------------------------------------- intakes
@router.get("/intakes")
def list_intakes() -> dict[str, Any]:
    items = party_draft_service.list_intakes()
    return {"ok": True, "items": items, "total": len(items)}


@router.post("/intakes")
def create_intake(payload: IntakeCreatePayload) -> dict[str, Any]:
    try:
        intake = party_draft_service.create_intake(payload.model_dump())
    except PartyDraftError as exc:
        return _error(exc)  # type: ignore[return-value]
    return {"ok": True, "message": f"受理申请 {intake['申请编号']} 已登记", "intake": intake}


@router.post("/intakes/{intake_id}/handover")
def handover_intake(intake_id: int, payload: HandoverPayload) -> dict[str, Any]:
    try:
        intake = party_draft_service.handover_intake(
            intake_id,
            new_party=payload.new_party,
            agent_id=payload.agent_id,
            reason=payload.reason,
        )
    except PartyDraftError as exc:
        return _error(exc)  # type: ignore[return-value]
    return {
        "ok": True,
        "message": f"申请 {intake['申请编号']} 已转交，当前实际受理对象：{intake['当前受理对象']}",
        "intake": intake,
    }


@router.post("/intakes/{intake_id}/submit-review")
def submit_intake_review(intake_id: int, payload: SubmitReviewPayload) -> dict[str, Any]:
    try:
        package = party_draft_service.submit_intake_review(
            intake_id, agent_id=payload.agent_id, draft_id=payload.draft_id
        )
    except PartyDraftError as exc:
        return _error(exc)  # type: ignore[return-value]
    return package


# ---------------------------------------------------------------- drafts
@router.get("/drafts")
def list_drafts(intake_id: int | None = Query(default=None)) -> dict[str, Any]:
    items = party_draft_service.list_drafts(intake_id)
    return {"ok": True, "items": items, "total": len(items)}


@router.post("/drafts/generate")
def generate_draft(payload: GenerateDraftPayload) -> dict[str, Any]:
    try:
        result = party_draft_service.generate_draft(
            agent_id=payload.agent_id,
            intake_id=payload.intake_id,
            application_code=payload.application_code,
            target_party=payload.target_party,
            argument_keys=payload.argument_keys or None,
            fragment_ids=payload.fragment_ids,
            base_draft_id=payload.base_draft_id,
            inherit_quotes_from_draft_id=payload.inherit_quotes_from_draft_id,
        )
    except PartyDraftError as exc:
        return _error(exc)  # type: ignore[return-value]
    return result


@router.get("/drafts/{draft_id}")
def get_draft(
    draft_id: int,
    agent_id: str | None = Query(default=None),
    acting_party: str | None = Query(default=None),
) -> dict[str, Any]:
    try:
        return party_draft_service.view_draft(
            draft_id, agent_id=agent_id, acting_party=acting_party
        )
    except PartyDraftError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.get("/drafts/{draft_id}/original")
def review_original(draft_id: int, reviewer_agent_id: str = Query(...)) -> dict[str, Any]:
    try:
        return party_draft_service.review_original(draft_id, reviewer_agent_id)
    except PartyDraftError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.post("/drafts/{draft_id}/dispatch")
def dispatch_draft(draft_id: int, payload: DispatchPayload) -> dict[str, Any]:
    try:
        return party_draft_service.dispatch(
            draft_id,
            receiver=payload.receiver,
            idempotency_key=payload.idempotency_key,
            agent_id=payload.agent_id,
            acting_party=payload.acting_party,
        )
    except PartyDraftError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.post("/drafts/{draft_id}/adopt")
def adopt_draft(draft_id: int, payload: AdoptPayload) -> dict[str, Any]:
    try:
        return party_draft_service.adopt_draft(draft_id, payload.agent_id)
    except PartyDraftError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.get("/dispatches")
def list_dispatches(draft_id: int | None = Query(default=None)) -> dict[str, Any]:
    items = party_draft_service.list_dispatches(draft_id)
    return {"ok": True, "items": items, "total": len(items)}


@router.get("/plans")
def list_plans() -> dict[str, Any]:
    items = party_draft_service.list_plans()
    return {"ok": True, "items": items, "total": len(items)}


@router.get("/approvals/{approval_id}/review-package")
def review_package(approval_id: int) -> dict[str, Any]:
    try:
        return party_draft_service.build_review_package(approval_id)
    except PartyDraftError as exc:
        return _error(exc)  # type: ignore[return-value]
