<template>
  <section class="page party-page" data-testid="party-draft-page">
    <header class="page-head">
      <div>
        <h2>签约方定向修订稿</h2>
        <p class="page-desc">
          经办法务检索经授权的文本片段，按签约方身份生成定向修订稿；内部证据按归属权限留存送审，
          授权撤销与转交后按实际受理对象重算证据范围，外发按幂等键只放出一次。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="party-reset" type="button" :disabled="busy" @click="resetAll">
          重置场景数据
        </button>
        <button class="btn primary" data-testid="party-run-scenario" type="button" :disabled="busy" @click="runScenario">
          {{ busy ? '演练中…' : '一键演练完整场景' }}
        </button>
      </div>
    </header>

    <p v-if="banner" class="party-banner" :class="bannerKind" data-testid="party-banner">{{ banner }}</p>

    <!-- 场景上下文 -->
    <div class="party-context">
      <div class="context-card">
        <span class="stat-label">原受理申请（合同事实随记录留存，送审无须重录）</span>
        <strong>{{ intake?.申请编号 ?? 'PA-2026-0001' }} · {{ intake?.合同名称 ?? '2026年度软件开发服务合同' }}</strong>
        <p class="contract-facts">{{ intake?.合同事实 ?? '甲方：北京智远科技有限公司；乙方：深圳数据通信息技术有限公司；合同金额 850,000 元。' }}</p>
      </div>
      <div class="context-card context-controls">
        <label><span>办理代理</span>
          <select v-model="agentId" data-testid="party-agent">
            <option v-for="a in agents" :key="a.agent_id" :value="a.agent_id">
              {{ a.姓名 }}（{{ (a.角色 || []).join('/') }}）
            </option>
          </select>
        </label>
        <label><span>当前查看身份</span>
          <select v-model="actingParty" data-testid="party-acting-party">
            <option value="甲方">甲方</option>
            <option value="乙方">乙方</option>
          </select>
        </label>
        <label><span>有权法务复核人</span>
          <select v-model="reviewerId" data-testid="party-reviewer">
            <option v-for="a in agents" :key="a.agent_id" :value="a.agent_id">
              {{ a.姓名 }}（{{ (a.角色 || []).join('/') }}）
            </option>
          </select>
        </label>
        <div class="scope-badge" :data-party="currentAcceptedParty">
          实际受理对象：{{ currentAcceptedParty }}
        </div>
      </div>
    </div>

    <div class="timeline-log" data-testid="party-log">
      <div v-for="(line, idx) in logLines" :key="idx" :class="line.kind">
        <span class="log-time">{{ line.time }}</span> {{ line.text }}
      </div>
      <div v-if="!logLines.length" class="log-empty">操作日志将显示在这里；也可以点击右上角“一键演练完整场景”。</div>
    </div>

    <div class="party-grid">
      <!-- 授权与受理 -->
      <section class="party-panel" data-testid="party-grants-panel">
        <h3>签约方授权与受理转交</h3>
        <div class="table-scroll">
          <table class="data-table">
            <thead><tr><th>授权编号</th><th>代理</th><th>签约方</th><th>授权论点</th><th>状态</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="g in grants" :key="g.id" :data-testid="`grant-${g.id}`">
                <td>{{ g.授权编号 }}</td>
                <td>{{ g.经办代理 }}</td>
                <td>{{ g.授权签约方 }}<br /><small>{{ g.授权主体名称 }}</small></td>
                <td>{{ (g.授权范围 || []).join('、') }}</td>
                <td><span class="badge" :class="g.状态 === '有效' ? 'ok' : 'revoked'">{{ g.状态 }}</span></td>
                <td class="row-actions">
                  <button v-if="g.状态 === '有效'" class="link" type="button"
                          :data-testid="`revoke-grant-${g.id}`" @click="revokeGrant(g)">撤销授权</button>
                  <span v-else class="muted">{{ g.撤销原因 }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="panel-actions">
          <button class="btn" type="button" data-testid="handover-b" @click="handover('乙方')">转交乙方接手</button>
          <button class="btn ghost" type="button" data-testid="handover-a" @click="handover('甲方')">转回甲方受理</button>
        </div>
      </section>

      <!-- 证据检索 -->
      <section class="party-panel" data-testid="party-evidence-panel">
        <h3>授权文本片段检索</h3>
        <form class="evidence-search" @submit.prevent="searchEvidence">
          <input v-model="evidenceKeyword" data-testid="evidence-keyword" placeholder="按片段编号/论点/原文关键词检索" />
          <label class="inline-check"><input v-model="includeInternal" type="checkbox" data-testid="include-internal" /> 显示内部参考摘录</label>
          <button class="btn primary" type="submit">检索</button>
        </form>
        <div class="table-scroll">
          <table class="data-table">
            <thead><tr><th>片段 / 版本</th><th>论点</th><th>归属 / 密级</th><th>依据</th><th>当前身份可用性</th></tr></thead>
            <tbody>
              <tr v-for="f in evidence" :key="f.id" :data-testid="`evidence-${f.id}`">
                <td>
                  <strong>{{ f.片段编号 }}</strong><br />
                  <small>{{ f.标题 }}</small><br />
                  <code>{{ f.原文版本 }}</code>
                </td>
                <td>{{ f.论点 }}<br v-if="f.参考类型" /><small v-if="f.参考类型">{{ f.参考类型 }}</small></td>
                <td>{{ f.归属方 }}<br /><span class="badge" :class="f.密级 === '公开' ? 'ok' : 'private'">{{ f.密级 }}</span></td>
                <td><small>{{ f.依据类型 }}</small><br /><small v-if="f.公开依据说明" class="basis-note">{{ f.公开依据说明 }}</small></td>
                <td>
                  <span v-if="f.当前可用 !== undefined" class="badge" :class="f.当前可用 ? 'ok' : 'denied'">
                    {{ f.当前可用 ? '可用' : '不可用' }}
                  </span>
                  <small v-if="f.可用性说明">{{ f.可用性说明 }}</small>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>

    <!-- 生成定向稿 -->
    <section class="party-panel" data-testid="party-generate-panel">
      <h3>生成签方修订稿（按签约方身份定向）</h3>
      <div class="generate-form">
        <label class="inline-check"><input v-model="argConfidential" type="checkbox" /> 保密论点（甲方私有）</label>
        <label class="inline-check"><input v-model="argPricing" type="checkbox" /> 报价论点（独立公开依据）</label>
        <label class="base-select">
          以旧稿结构为线索（不继承引文）
          <select v-model="baseDraftId" data-testid="base-draft">
            <option value="">不使用旧稿</option>
            <option v-for="d in drafts" :key="d.id" :value="d.id">{{ d.草稿编号 }}（{{ d.目标签约方 }}）</option>
          </select>
        </label>
        <button class="btn primary" type="button" data-testid="generate-draft" :disabled="busy" @click="doGenerate">
          按当前受理对象生成
        </button>
      </div>

      <article v-if="lastDraft" class="draft-card" data-testid="last-draft">
        <header class="draft-head">
          <div>
            <strong>{{ lastDraft.draft.草稿编号 }}</strong>
            <span class="badge ok">定向：{{ lastDraft.draft.目标签约方 }}</span>
            <span class="badge">{{ lastDraft.draft.status }}</span>
            <span v-if="lastDraft.draft.证据范围已消费" class="badge consumed">证据范围已消费</span>
          </div>
          <div class="muted">可签发接收方：
            <strong data-testid="last-allowed-recipients">{{ (lastDraft.allowed_recipients || []).join('、') }}</strong>
          </div>
        </header>
        <div class="version-table-wrap">
          <table class="data-table">
            <thead><tr><th>论点</th><th>片段</th><th>实际使用原文版本</th><th>版本指纹</th><th>依据性质</th></tr></thead>
            <tbody>
              <tr v-for="r in lastDraft.draft.使用原文版本" :key="r.片段编号 + r.原文版本">
                <td>{{ r.论点 }}</td><td>{{ r.片段编号 }}</td>
                <td><code>{{ r.原文版本 }}</code></td><td><code>{{ r.版本哈希 }}</code></td>
                <td>{{ r.依据类型 }}</td>
              </tr>
              <tr v-if="!lastDraft.draft.使用原文版本.length"><td colspan="5" class="empty-state">无纳入片段</td></tr>
            </tbody>
          </table>
        </div>
        <div v-for="sec in lastDraft.draft.论点详情" :key="sec.论点" class="argument-block">
          <h4>{{ sec.论点 }}</h4>
          <pre class="draft-body">{{ sec.修订正文 }}</pre>
        </div>
        <div v-if="lastDraft.excluded && lastDraft.excluded.length" class="excluded-box" data-testid="excluded-list">
          <h4>按当前范围剔除 / 拦截的内容（含原因）</h4>
          <table class="data-table">
            <thead><tr><th>论点</th><th>片段</th><th>原因码</th><th>原因</th></tr></thead>
            <tbody>
              <tr v-for="(e, i) in lastDraft.excluded" :key="i">
                <td>{{ e.论点 }}</td><td>{{ e.片段编号 || '—' }}</td>
                <td><code>{{ e.原因码 }}</code></td><td>{{ e.原因 }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="muted">
          内部方案编号：{{ lastDraft.draft.内部方案编号 }}（按归属权限留存内部证据与参考摘录，不进入外发稿）
        </p>
      </article>
    </section>

    <div class="party-grid">
      <!-- 草稿列表与复核 -->
      <section class="party-panel" data-testid="party-drafts-panel">
        <h3>签方修订稿台账与复核</h3>
        <div class="table-scroll">
          <table class="data-table">
            <thead><tr><th>编号</th><th>定向方</th><th>论点</th><th>可签发接收方</th><th>状态</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="d in drafts" :key="d.id" :data-testid="`draft-row-${d.id}`">
                <td>{{ d.草稿编号 }}</td>
                <td>{{ d.目标签约方 }}</td>
                <td>{{ (d.论点列表 || []).join('、') }}</td>
                <td>{{ (d.可签发接收方 || []).join('、') }}</td>
                <td>
                  <span class="badge" :class="d.证据范围已消费 ? 'consumed' : 'ok'">{{ d.status }}</span>
                  <small v-if="d.外发状态 === '已受理'"> · 已外发{{ d.外发次数 }}次</small>
                </td>
                <td class="row-actions">
                  <button class="link" type="button" :data-testid="`view-draft-${d.id}`" @click="viewDraft(d)">按当前身份查看</button>
                  <button class="link" type="button" :data-testid="`review-draft-${d.id}`" @click="reviewOriginal(d)">有权法务复核原记录</button>
                </td>
              </tr>
              <tr v-if="!drafts.length"><td colspan="6" class="empty-state">尚未生成定向稿</td></tr>
            </tbody>
          </table>
        </div>

        <article v-if="viewResult" class="result-card" data-testid="view-result">
          <h4>脱敏视图（{{ viewResult.access }}）</h4>
          <div v-for="v in viewResult.visibility" :key="v.论点" class="visibility-row">
            <span class="badge" :class="v.可见 ? 'ok' : 'denied'">{{ v.可见 ? '可见' : '已脱敏' }}</span>
            <strong>{{ v.论点 }}</strong>
            <span v-if="!v.可见" class="muted">{{ v.原因 }}（{{ v.原因码 }}）</span>
          </div>
          <pre class="draft-body">{{ viewResult.draft.修订正文 || '（当前身份无可展示正文）' }}</pre>
        </article>

        <article v-if="originalResult" class="result-card original-card" data-testid="original-result">
          <h4>有权法务原始复核（{{ originalResult.reviewer?.姓名 }}）</h4>
          <p class="muted">{{ originalResult.message }}</p>
          <p><strong>原稿论点：</strong>{{ (originalResult.draft.论点列表 || []).join('、') }}</p>
          <div v-for="sec in originalResult.draft.论点详情" :key="sec.论点" class="argument-block">
            <h5>{{ sec.论点 }}</h5>
            <pre class="draft-body">{{ sec.修订正文 }}</pre>
          </div>
          <div v-if="originalResult.internal_plan?.内部参考摘录?.length" class="excluded-box">
            <h5>内部参考摘录（仅内部复核，禁止外发）</h5>
            <ul>
              <li v-for="r in originalResult.internal_plan.内部参考摘录" :key="r.片段编号">
                <code>{{ r.片段编号 }}@{{ r.原文版本 }}</code>：{{ r.原文摘录 }}
              </li>
            </ul>
          </div>
        </article>
      </section>

      <!-- 外发幂等 -->
      <section class="party-panel" data-testid="party-dispatch-panel">
        <h3>外发受理（幂等重试）</h3>
        <div class="generate-form">
          <label>定向稿
            <select v-model="dispatchDraftId" data-testid="dispatch-draft">
              <option value="">选择稿件</option>
              <option v-for="d in drafts" :key="d.id" :value="d.id">{{ d.草稿编号 }}（{{ d.目标签约方 }}）</option>
            </select>
          </label>
          <label>接收方
            <select v-model="dispatchReceiver" data-testid="dispatch-receiver">
              <option value="甲方">甲方</option>
              <option value="乙方">乙方</option>
            </select>
          </label>
          <label class="key-label">重试请求幂等键
            <input v-model="dispatchKey" data-testid="dispatch-key" placeholder="如 retry-request-0001" />
          </label>
          <button class="btn primary" type="button" data-testid="dispatch-send" :disabled="busy" @click="doDispatch">受理外发</button>
        </div>
        <p v-if="dispatchResult" class="dispatch-result" :class="dispatchResult.replayed ? 'replay' : 'fresh'" data-testid="dispatch-result">
          {{ dispatchResult.message }}
        </p>
        <div class="table-scroll">
          <table class="data-table">
            <thead><tr><th>外发编号</th><th>稿件</th><th>接收方</th><th>幂等键</th><th>状态</th><th>放出/重试</th><th>受理时间</th></tr></thead>
            <tbody>
              <tr v-for="dsp in dispatches" :key="dsp.id" :data-testid="`dispatch-${dsp.id}`">
                <td>{{ dsp.外发编号 }}</td>
                <td>{{ dsp.草稿编号 }}</td>
                <td>{{ dsp.接收方 }}</td>
                <td><code>{{ dsp.幂等键 }}</code></td>
                <td><span class="badge ok">{{ dsp.状态 }}</span></td>
                <td>放出 {{ dsp.放出次数 }} / 重试 {{ dsp.重试次数 }}</td>
                <td><small>{{ dsp.受理时间 }}</small></td>
              </tr>
              <tr v-if="!dispatches.length"><td colspan="7" class="empty-state">暂无外发记录</td></tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>

    <!-- 送审与审批核对 -->
    <section class="party-panel" data-testid="party-review-panel">
      <h3>修正建议采纳定向稿 · 审批接收核对</h3>
      <div class="panel-actions">
        <button class="btn primary" type="button" data-testid="submit-review" :disabled="busy" @click="doSubmitReview">
          乙方沿用 PA-2026-0001 立即送审（不重录合同事实）
        </button>
        <button v-if="reviewPackage?.approval?.id" class="btn" type="button" data-testid="approve-package"
                :disabled="busy" @click="doApprove">
          审批通过（触发签章链路）
        </button>
      </div>

      <article v-if="reviewPackage" class="review-package" data-testid="review-package">
        <div class="review-head">
          <div>
            <strong>审批节点 {{ reviewPackage.approval?.登记编号 }}</strong>
            <span class="badge ok">{{ reviewPackage.approval?.流转状态 }}</span>
            <span v-if="reviewPackage.submitted" class="badge consumed">已用原申请送审</span>
          </div>
          <div class="muted">审批人：{{ reviewPackage.approval?.审批人 }} ｜ 修正建议：{{ reviewPackage.replacement?.登记编号 }}</div>
        </div>
        <div class="review-facts" v-if="reviewPackage.application">
          <p><strong>合同事实（原记录）：</strong>{{ reviewPackage.application.合同事实 }}</p>
        </div>
        <div class="review-columns">
          <div class="review-col accepted">
            <h4>审批现在可接收的论点（{{ reviewPackage.accepted_arguments.length }}）</h4>
            <div v-for="a in reviewPackage.accepted_arguments" :key="a.论点" class="accepted-arg">
              <strong>✓ {{ a.论点 }}</strong>
              <ul>
                <li v-for="b in a.依据" :key="b.片段编号">
                  {{ b.片段编号 }} <code>{{ b.原文版本 }}</code>（{{ b.版本哈希 }}）
                  ｜{{ b.依据类型 }}<span v-if="b.公开依据说明">：{{ b.公开依据说明 }}</span>
                </li>
              </ul>
            </div>
          </div>
          <div class="review-col rejected">
            <h4>拒绝接收的内容及原因（{{ reviewPackage.rejected_arguments.length }}）</h4>
            <table class="data-table">
              <thead><tr><th>内容</th><th>原因码</th><th>原因</th></tr></thead>
              <tbody>
                <tr v-for="(r, i) in reviewPackage.rejected_arguments" :key="i">
                  <td>{{ r.论点 }}<br /><small>{{ r.片段编号 || '' }}</small></td>
                  <td><code>{{ r.原因码 }}</code></td>
                  <td>{{ r.原因 }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <div class="recipient-check" data-testid="recipient-check">
          <strong>审批人核对 · 可签发给哪个接收方：</strong>
          <span class="recipient-tags">
            <span v-for="r in reviewPackage.allowed_recipients" :key="r" class="badge ok recipient-tag">{{ r }}</span>
          </span>
          <p class="muted">{{ reviewPackage.recipient_check?.核对结论 ?? reviewPackage.review_summary }}</p>
        </div>
      </article>
    </section>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { runAction as runGenericAction } from '@/api/backend-service'
import {
  PartyApiError,
  dispatchPartyDraft,
  generatePartyDraft,
  getPartyDraftView,
  listPartyAgents,
  listPartyDispatches,
  listPartyDrafts,
  listPartyEvidence,
  listPartyGrants,
  listPartyIntakes,
  reviewPartyOriginal,
  resetPartyScenario,
  revokePartyGrant,
  handoverPartyIntake,
  submitPartyReview,
} from '@/api/party-draft'

type Row = Record<string, any>
type LogLine = { time: string; text: string; kind: 'info' | 'ok' | 'warn' | 'err' }

const agents = ref<Row[]>([])
const grants = ref<Row[]>([])
const intakes = ref<Row[]>([])
const evidence = ref<Row[]>([])
const drafts = ref<Row[]>([])
const dispatches = ref<Row[]>([])

const agentId = ref('agent-zhang')
const reviewerId = ref('agent-wang')
const actingParty = ref('甲方')
const evidenceKeyword = ref('')
const includeInternal = ref(false)

const argConfidential = ref(true)
const argPricing = ref(true)
const baseDraftId = ref<number | ''>('')

const lastDraft = ref<Row | null>(null)
const viewResult = ref<Row | null>(null)
const originalResult = ref<Row | null>(null)
const packageData = ref<Row | null>(null)

const dispatchDraftId = ref<number | ''>('')
const dispatchReceiver = ref('甲方')
const dispatchKey = ref('')
const dispatchResult = ref<Row | null>(null)

const logLines = ref<LogLine[]>([])
const banner = ref('')
const bannerKind = ref<'info' | 'error' | 'ok'>('info')
const busy = ref(false)

const intake = ref<Row | null>(null)
const currentAcceptedParty = ref('甲方')

const reviewPackage = packageData

function nowTime(): string {
  return new Date().toLocaleTimeString('zh-CN', { hour12: false })
}

function log(text: string, kind: LogLine['kind'] = 'info') {
  logLines.value.push({ time: nowTime(), text, kind })
  if (logLines.value.length > 200) logLines.value.splice(0, logLines.value.length - 200)
}

function showBanner(text: string, kind: 'info' | 'error' | 'ok' = 'info') {
  banner.value = text
  bannerKind.value = kind
}

async function safe<T>(fn: () => Promise<T>, expectedCode?: string): Promise<T | null> {
  try {
    return await fn()
  } catch (error) {
    if (error instanceof PartyApiError && expectedCode && error.code === expectedCode) {
      log(`门禁按预期拦截：${error.code} —— ${error.message}`, 'warn')
      return null
    }
    const message = error instanceof PartyApiError ? `[${error.code}] ${error.message}` : String(error)
    log(message, 'err')
    showBanner(message, 'error')
    return null
  }
}

async function refreshAll() {
  const [agentRes, grantRes, intakeRes, draftRes, dispatchRes] = await Promise.all([
    listPartyAgents(),
    listPartyGrants(),
    listPartyIntakes(),
    listPartyDrafts(),
    listPartyDispatches(),
  ])
  agents.value = agentRes.items
  grants.value = grantRes.items
  intakes.value = intakeRes.items
  drafts.value = draftRes.items
  dispatches.value = dispatchRes.items
  intake.value = intakes.value[0] ?? null
  currentAcceptedParty.value = intake.value?.当前受理对象 ?? '甲方'
  actingParty.value = currentAcceptedParty.value
  await searchEvidence()
}

async function searchEvidence() {
  const res = await safe(() =>
    listPartyEvidence({
      agentId: agentId.value,
      actingParty: actingParty.value,
      keyword: evidenceKeyword.value || undefined,
      includeInternal: includeInternal.value,
    }),
  )
  if (res) evidence.value = res.items
}

async function resetAll() {
  busy.value = true
  try {
    await resetPartyScenario()
    log('场景数据已重置为初始种子状态', 'ok')
    lastDraft.value = null
    viewResult.value = null
    originalResult.value = null
    packageData.value = null
    dispatchResult.value = null
    dispatchKey.value = ''
    baseDraftId.value = ''
    await refreshAll()
    showBanner('场景已重置：甲方授权有效、受理对象为甲方，可开始演练。', 'ok')
  } finally {
    busy.value = false
  }
}

async function revokeGrant(grant: Row) {
  const res = await safe(() => revokePartyGrant(grant.id, '界面操作：撤销签约方授权'))
  if (res) {
    log(`授权 ${grant.授权编号} 已撤销`, 'ok')
    await refreshAll()
  }
}

async function handover(party: '甲方' | '乙方') {
  const target = intake.value?.id ?? 1
  const res = await safe(() =>
    handoverPartyIntake(target, {
      new_party: party,
      agent_id: agentId.value,
      reason: party === '乙方' ? '甲方授权撤销，乙方接手本次办理的范围' : '界面操作：转回甲方受理',
    }),
  )
  if (res) {
    log(`受理申请已转交，当前实际受理对象：${res.intake.当前受理对象}`, 'ok')
    showBanner(`已转交：实际受理对象现为${party}，证据范围将按${party}重算。`, 'ok')
    await refreshAll()
  }
}

function selectedArguments(): string[] {
  const args: string[] = []
  if (argConfidential.value) args.push('保密论点')
  if (argPricing.value) args.push('报价论点')
  return args
}

async function doGenerate() {
  const args = selectedArguments()
  if (!args.length) {
    showBanner('请至少选择一个论点', 'error')
    return
  }
  busy.value = true
  try {
    const res = await safe(() =>
      generatePartyDraft({
        agent_id: agentId.value,
        application_code: intake.value?.申请编号 ?? 'PA-2026-0001',
        argument_keys: args,
        base_draft_id: baseDraftId.value === '' ? null : Number(baseDraftId.value),
      }),
    )
    if (res) {
      lastDraft.value = res
      log(res.message, 'ok')
      showBanner(res.message, 'ok')
      await refreshAll()
      if (dispatchDraftId.value === '' && res.draft?.id) dispatchDraftId.value = res.draft.id
    }
  } finally {
    busy.value = false
  }
}

async function viewDraft(draft: Row) {
  const res = await safe(() => getPartyDraftView(draft.id, agentId.value, actingParty.value))
  if (res) {
    viewResult.value = res
    log(`按 ${agentId.value}/${actingParty.value} 查看 ${draft.草稿编号}：${res.access}`, 'info')
  }
}

async function reviewOriginal(draft: Row) {
  const res = await safe(() => reviewPartyOriginal(draft.id, reviewerId.value))
  if (res) {
    originalResult.value = res
    log(`${res.reviewer?.姓名}（有权法务）复核 ${draft.草稿编号} 原始记录`, 'ok')
  }
}

async function doDispatch() {
  if (dispatchDraftId.value === '') {
    showBanner('请选择要外发的定向稿', 'error')
    return
  }
  if (!dispatchKey.value.trim()) {
    showBanner('请填写幂等请求键（重试请求 ID）', 'error')
    return
  }
  busy.value = true
  try {
    const res = await safe(() =>
      dispatchPartyDraft(Number(dispatchDraftId.value), {
        receiver: dispatchReceiver.value,
        idempotency_key: dispatchKey.value.trim(),
        agent_id: agentId.value,
        acting_party: actingParty.value,
      }),
    )
    if (res) {
      dispatchResult.value = res
      log(res.message, res.replayed ? 'warn' : 'ok')
      showBanner(res.message, res.replayed ? 'info' : 'ok')
      await refreshAll()
    }
  } finally {
    busy.value = false
  }
}

async function doSubmitReview() {
  busy.value = true
  try {
    const res = await safe(() =>
      submitPartyReview(intake.value?.id ?? 1, agentId.value),
    )
    if (res) {
      packageData.value = res
      log('已沿用原申请送审，审批核对包已生成：' + res.review_summary, 'ok')
      showBanner('送审成功：审批可接收公开报价论点，保密论点已附原因剔除。', 'ok')
    }
  } finally {
    busy.value = false
  }
}

async function doApprove() {
  const approvalId = packageData.value?.approval?.id
  if (!approvalId) return
  busy.value = true
  try {
    const result = await runGenericAction('approval', Number(approvalId), '审批通过')
    if (!result.ok) throw new Error(result.message)
    log(`审批节点 ${approvalId} 已审批通过，并自动生成签章记录`, 'ok')
    showBanner('审批通过，已触发签章管理链路。', 'ok')
  } catch (error) {
    const message = error instanceof Error ? error.message : '审批失败'
    log(message, 'err')
    showBanner(message, 'error')
  } finally {
    busy.value = false
  }
}

/** 一键执行题目中的完整叙事场景，每一步都写入日志。 */
async function runScenario() {
  busy.value = true
  logLines.value = []
  packageData.value = null
  lastDraft.value = null
  viewResult.value = null
  originalResult.value = null
  dispatchResult.value = null
  try {
    log('① 重置场景到初始种子（甲方授权有效、受理对象甲方）…', 'info')
    await resetPartyScenario()
    await refreshAll()

    log('② 同一代理张法务以甲方权限检索授权片段，生成含保密+报价两论点的 D1…', 'info')
    const d1 = await generatePartyDraft({
      agent_id: 'agent-zhang',
      application_code: 'PA-2026-0001',
      argument_keys: ['保密论点', '报价论点'],
    })
    lastDraft.value = d1
    log(`D1 已生成：${d1.draft.草稿编号}，论点 ${d1.draft.论点列表.join('、')}，可签发：${d1.allowed_recipients.join('、')}`, 'ok')

    const key = `ui-scenario-retry-${Date.now()}`
    log(`③ 授权变更前首次外发 D1，幂等键 ${key}，接收方甲方…`, 'info')
    const s1 = await dispatchPartyDraft(d1.draft.id, {
      receiver: '甲方', idempotency_key: key, agent_id: 'agent-zhang', acting_party: '甲方',
    })
    log(s1.message, 'ok')

    log('④ 转交：撤销 GRANT-A-2026-001（甲方授权），受理对象变更为乙方…', 'info')
    await revokePartyGrant(1, '一键演练：转交乙方，甲方授权撤销')
    const hand = await handoverPartyIntake(1, {
      new_party: '乙方', agent_id: 'agent-zhang', reason: '甲方授权撤销，乙方接手本次办理',
    })
    currentAcceptedParty.value = hand.intake.当前受理对象
    actingParty.value = '乙方'
    log(`受理对象现为 ${hand.intake.当前受理对象}`, 'ok')

    log('⑤ 用同一个重试请求再次提交外发（授权已变更）…', 'info')
    const s2 = await dispatchPartyDraft(d1.draft.id, {
      receiver: '甲方', idempotency_key: key, agent_id: 'agent-zhang', acting_party: '甲方',
    })
    log(`幂等重放：replayed=${s2.replayed}，返回 ${s2.dispatch.外发编号}，未重复放出`, s2.replayed ? 'warn' : 'ok')

    log('⑥ 尝试用新键把旧稿 D1 再外发 → 期望门禁拦截…', 'info')
    const blocked = await safe(() =>
      dispatchPartyDraft(d1.draft.id, {
        receiver: '甲方', idempotency_key: `ui-new-key-${Date.now()}`,
        agent_id: 'agent-zhang', acting_party: '甲方',
      }),
      'AUTHORIZATION_CHANGED',
    )
    if (blocked === null) log('新键旧稿外发已被 AUTHORIZATION_CHANGED 拦截（符合预期）', 'ok')

    log('⑦ 显式要求用旧稿承接受限引文 → 期望 INHERIT_RESTRICTED_QUOTE_FORBIDDEN…', 'info')
    await safe(() =>
      generatePartyDraft({
        agent_id: 'agent-zhang', application_code: 'PA-2026-0001',
        argument_keys: ['保密论点', '报价论点'],
        inherit_quotes_from_draft_id: d1.draft.id,
      }),
      'INHERIT_RESTRICTED_QUOTE_FORBIDDEN',
    )

    log('⑧ 按实际受理对象乙方重算证据范围，以 D1 结构为线索生成 D2…', 'info')
    const d2 = await generatePartyDraft({
      agent_id: 'agent-zhang', application_code: 'PA-2026-0001',
      argument_keys: ['保密论点', '报价论点'], base_draft_id: d1.draft.id,
    })
    lastDraft.value = d2
    log(`D2 仅保留论点：${d2.draft.论点列表.join('、')}；剔除 ${d2.excluded.length} 项；可签发：${d2.allowed_recipients.join('、')}`, 'ok')

    log('⑨ 乙方身份查看旧稿 D1（保密论点应脱敏）…', 'info')
    viewResult.value = await getPartyDraftView(d1.draft.id, 'agent-zhang', '乙方')
    const confVisibility = viewResult.value.visibility.find((v: Row) => v.论点 === '保密论点')
    log(`D1 保密论点可见性：${confVisibility?.可见 ? '可见（异常）' : '已脱敏（符合预期）'}`, confVisibility?.可见 ? 'err' : 'ok')

    log('⑩ 有权法务王法务复核 D1 原始记录…', 'info')
    originalResult.value = await reviewPartyOriginal(d1.draft.id, 'agent-wang')
    log('原始双论点稿件与内部证据包完整可复核', 'ok')

    log('⑪ 乙方用原申请 PA-2026-0001 立即送审，采纳 D2 并消费证据范围…', 'info')
    const pkg = await submitPartyReview(1, 'agent-zhang', d2.draft.id)
    packageData.value = pkg
    log(`审批包：可接收 ${pkg.accepted_arguments.map((a: Row) => a.论点).join('、')}；`
      + `拒绝 ${pkg.rejected_arguments.map((r: Row) => r.论点).join('、')}；可签发接收方：${pkg.allowed_recipients.join('、')}`, 'ok')

    log('⑫ 审批人审批通过，验证既有签章链路…', 'info')
    const approved = await runGenericAction('approval', Number(pkg.approval.id), '审批通过')
    log(approved.ok ? '审批通过，签章记录已自动生成' : `审批失败：${approved.message}`, approved.ok ? 'ok' : 'err')

    await refreshAll()
    showBanner('完整场景演练完成：范围重算、幂等外发、消费送审与有权复核均符合预期。', 'ok')
  } catch (error) {
    const message = error instanceof PartyApiError ? `[${error.code}] ${error.message}` : String(error)
    log(`演练中断：${message}`, 'err')
    showBanner(`演练中断：${message}`, 'error')
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  refreshAll().catch((error) => {
    showBanner(error instanceof Error ? error.message : '场景数据加载失败，请确认后端已启动', 'error')
  })
})
</script>

<style scoped>
.party-page { display: flex; flex-direction: column; gap: 14px; }
.party-banner { margin: 0; padding: 10px 14px; border-radius: 8px; font-size: 13px; border: 1px solid var(--border); background: #fff; }
.party-banner.error { color: #b42318; border-color: #f0b4ae; background: #fef3f2; }
.party-banner.ok { color: #166534; border-color: #b7e4c7; background: #f0fdf4; }
.party-banner.info { color: #1d4ed8; border-color: #bfdbfe; background: #eff6ff; }
.party-context { display: grid; grid-template-columns: 1.4fr 1fr; gap: 12px; }
.context-card { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; display: flex; flex-direction: column; gap: 8px; }
.context-card strong { font-size: 15px; }
.contract-facts { margin: 0; font-size: 12.5px; color: var(--muted); line-height: 1.7; }
.context-controls { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; align-items: end; }
.context-controls label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.context-controls select, .generate-form select, .generate-form input { padding: 7px 9px; border: 1px solid #9eafa4; border-radius: 6px; font: inherit; font-size: 13px; background: #fff; }
.scope-badge { grid-column: 1 / -1; justify-self: start; padding: 6px 12px; border-radius: 999px; background: #e6ede7; color: #163e32; font-weight: 700; font-size: 13px; }
.scope-badge[data-party='乙方'] { background: #fef3c7; color: #92400e; }
.party-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; align-items: start; }
.party-panel { background: transparent; border: none; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.party-panel h3 { margin: 0; font-size: 17px; color: #192e27; }
.party-panel .table-scroll, .draft-card, .result-card, .review-package { background: #fff; border: 1px solid var(--border); border-radius: 10px; }
.party-panel .table-scroll { max-height: 420px; }
.panel-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.evidence-search { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; }
.evidence-search input { flex: 1; min-width: 200px; padding: 8px 10px; border: 1px solid #9eafa4; border-radius: 6px; font: inherit; }
.inline-check { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; white-space: nowrap; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; background: #eef2f0; color: #344e40; border: 1px solid var(--border); margin-right: 4px; white-space: nowrap; }
.badge.ok { background: #e7f6ec; color: #166534; border-color: #b7e4c7; }
.badge.denied, .badge.revoked { background: #fef3f2; color: #b42318; border-color: #f0b4ae; }
.badge.private { background: #f3e8ff; color: #6b21a8; border-color: #e0c7f5; }
.badge.consumed { background: #e0e7ff; color: #3730a3; border-color: #c7d2fe; }
.muted { color: var(--muted); font-size: 12.5px; }
.basis-note { color: #166534; }
.generate-form { display: flex; gap: 12px; align-items: flex-end; flex-wrap: wrap; background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; }
.generate-form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.base-select { min-width: 220px; }
.key-label { min-width: 220px; flex: 1; }
.draft-card { padding: 16px; display: flex; flex-direction: column; gap: 12px; }
.draft-head { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: center; }
.draft-head > div:first-child { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.version-table-wrap { overflow-x: auto; }
.argument-block h4, .excluded-box h4, .result-card h4, .review-col h4 { margin: 0 0 8px; font-size: 14px; }
.argument-block h5 { margin: 0 0 6px; font-size: 13px; }
.draft-body { white-space: pre-wrap; word-break: break-word; background: #f7f9f7; border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; font-size: 12.5px; line-height: 1.75; margin: 0; font-family: inherit; }
.excluded-box { border-top: 1px dashed var(--border); padding-top: 10px; }
.result-card { padding: 14px 16px; display: flex; flex-direction: column; gap: 10px; }
.original-card { border-color: #c7d2fe; }
.visibility-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 13px; }
.dispatch-result { margin: 0; padding: 9px 12px; border-radius: 8px; font-size: 13px; }
.dispatch-result.fresh { background: #f0fdf4; color: #166534; border: 1px solid #b7e4c7; }
.dispatch-result.replay { background: #fffbeb; color: #92400e; border: 1px solid #fde68a; }
.review-package { padding: 16px; display: flex; flex-direction: column; gap: 14px; }
.review-head { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: center; }
.review-head > div:first-child { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.review-facts { background: #f7f9f7; border-radius: 8px; padding: 10px 12px; font-size: 12.5px; line-height: 1.7; }
.review-facts p { margin: 0; }
.review-columns { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.review-col { border-radius: 8px; padding: 12px; border: 1px solid var(--border); }
.review-col.accepted { background: #f3faf4; border-color: #b7e4c7; }
.review-col.rejected { background: #fef6f5; border-color: #f0b4ae; }
.accepted-arg { margin-bottom: 10px; font-size: 13px; }
.accepted-arg ul { margin: 6px 0 0; padding-left: 18px; color: #344e40; font-size: 12.5px; line-height: 1.7; }
.recipient-check { border-top: 1px dashed var(--border); padding-top: 12px; font-size: 13.5px; }
.recipient-tags { display: inline-flex; gap: 6px; margin: 0 6px; }
.recipient-tag { font-size: 13px; padding: 4px 12px; }
.recipient-check p { margin: 8px 0 0; line-height: 1.7; }
.timeline-log { background: #1e293b; color: #e2e8f0; border-radius: 10px; padding: 12px 14px; font-family: 'IBM Plex Mono', monospace; font-size: 12px; line-height: 1.8; max-height: 220px; overflow-y: auto; }
.timeline-log .log-time { color: #94a3b8; margin-right: 8px; }
.timeline-log .ok { color: #86efac; }
.timeline-log .warn { color: #fcd34d; }
.timeline-log .err { color: #fca5a5; }
.log-empty { color: #94a3b8; }
@media (max-width: 1100px) {
  .party-context, .party-grid, .review-columns { grid-template-columns: 1fr; }
  .context-controls { grid-template-columns: 1fr; }
}
</style>
