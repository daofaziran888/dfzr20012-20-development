/** 签约方定向修订稿能力的接口封装：/api/party/*。 */

import { request } from './client'

export class PartyApiError extends Error {
  status: number
  code: string
  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

type Json = Record<string, any>

async function partyRequest<T = Json>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  const payload = (await response.json().catch(() => ({}))) as Json
  if (!response.ok || payload.ok === false) {
    throw new PartyApiError(
      response.status,
      String(payload.code ?? 'HTTP_ERROR'),
      String(payload.message ?? `接口返回 ${response.status}`),
    )
  }
  return payload as T
}

function jsonBody(body: unknown): RequestInit {
  return { method: 'POST', body: JSON.stringify(body) }
}

export function resetPartyScenario(): Promise<Json> {
  return partyRequest('/api/party/scenario/reset', jsonBody({}))
}

export function listPartyAgents(): Promise<{ items: Json[]; total: number }> {
  return partyRequest('/api/party/agents')
}

export function listPartyEvidence(params: {
  agentId?: string
  actingParty?: string
  keyword?: string
  argument?: string
  includeInternal?: boolean
} = {}): Promise<{ items: Json[]; total: number }> {
  const query = new URLSearchParams()
  if (params.agentId) query.set('agent_id', params.agentId)
  if (params.actingParty) query.set('acting_party', params.actingParty)
  if (params.keyword) query.set('keyword', params.keyword)
  if (params.argument) query.set('argument', params.argument)
  if (params.includeInternal) query.set('include_internal', 'true')
  const suffix = query.toString() ? `?${query.toString()}` : ''
  return partyRequest(`/api/party/evidence${suffix}`)
}

export function listPartyGrants(): Promise<{ items: Json[]; total: number }> {
  return partyRequest('/api/party/grants')
}

export function revokePartyGrant(grantId: number, reason: string): Promise<Json> {
  return partyRequest(`/api/party/grants/${grantId}/revoke`, jsonBody({ reason }))
}

export function listPartyIntakes(): Promise<{ items: Json[]; total: number }> {
  return partyRequest('/api/party/intakes')
}

export function handoverPartyIntake(
  intakeId: number,
  payload: { new_party: string; agent_id: string; reason: string },
): Promise<Json> {
  return partyRequest(`/api/party/intakes/${intakeId}/handover`, jsonBody(payload))
}

export interface GenerateDraftRequest {
  agent_id: string
  intake_id?: number | null
  application_code?: string | null
  target_party?: string | null
  argument_keys: string[]
  base_draft_id?: number | null
  inherit_quotes_from_draft_id?: number | null
}

export function generatePartyDraft(payload: GenerateDraftRequest): Promise<Json> {
  return partyRequest('/api/party/drafts/generate', jsonBody(payload))
}

export function listPartyDrafts(intakeId?: number): Promise<{ items: Json[]; total: number }> {
  const suffix = intakeId ? `?intake_id=${intakeId}` : ''
  return partyRequest(`/api/party/drafts${suffix}`)
}

export function getPartyDraftView(
  draftId: number,
  agentId?: string,
  actingParty?: string,
): Promise<Json> {
  const query = new URLSearchParams()
  if (agentId) query.set('agent_id', agentId)
  if (actingParty) query.set('acting_party', actingParty)
  const suffix = query.toString() ? `?${query.toString()}` : ''
  return partyRequest(`/api/party/drafts/${draftId}${suffix}`)
}

export function reviewPartyOriginal(draftId: number, reviewerAgentId: string): Promise<Json> {
  return partyRequest(
    `/api/party/drafts/${draftId}/original?reviewer_agent_id=${encodeURIComponent(reviewerAgentId)}`,
  )
}

export function dispatchPartyDraft(
  draftId: number,
  payload: { receiver: string; idempotency_key: string; agent_id?: string; acting_party?: string },
): Promise<Json> {
  return partyRequest(`/api/party/drafts/${draftId}/dispatch`, jsonBody(payload))
}

export function adoptPartyDraft(draftId: number, agentId?: string): Promise<Json> {
  return partyRequest(`/api/party/drafts/${draftId}/adopt`, jsonBody({ agent_id: agentId ?? null }))
}

export function submitPartyReview(
  intakeId: number,
  agentId: string,
  draftId?: number | null,
): Promise<Json> {
  return partyRequest(
    `/api/party/intakes/${intakeId}/submit-review`,
    jsonBody({ agent_id: agentId, draft_id: draftId ?? null }),
  )
}

export function getPartyReviewPackage(approvalId: number): Promise<Json> {
  return partyRequest(`/api/party/approvals/${approvalId}/review-package`)
}

export function listPartyDispatches(): Promise<{ items: Json[]; total: number }> {
  return partyRequest('/api/party/dispatches')
}

export function listPartyPlans(): Promise<{ items: Json[]; total: number }> {
  return partyRequest('/api/party/plans')
}
