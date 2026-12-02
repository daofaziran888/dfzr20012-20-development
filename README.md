# 合同风险条款审查台

法务、业务人员和签约方在审查台中对合同条款进行文本比对、风险提示和条款修正，系统基于本地规则匹配识别常见条款陷阱并提供替换建议。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 合同登记 | `contract` | 合同 | 合同名称、签约主体、合同金额 |
| 条款扫描 | `clause_scanner` | 扫描报告 | 被扫合同、扫描范围、扫描结果 |
| 风险记录 | `risk_entry` | 风险条目 | 风险类型、涉及条款、严重程度 |
| 修正建议 | `replacement` | 建议条目 | 原文摘录、风险说明、修正方案 |
| 审查规则 | `rule_set` | 规则 | 规则名称、适用情形、触发条件 |
| 模板管理 | `template` | 模板 | 模板名称、合同类型、版本号 |
| 版本比对 | `compare` | 比对记录 | 基准版本、对比版本、差异数量 |
| 审批流程 | `approval` | 审批节点 | 审批人、审批意见、审批时间 |
| 签章管理 | `stamp` | 签章记录 | 签章类型、用章时间、用章人员 |
| 签约方信息 | `party_info` | 签约方 | 主体名称、统一代码、法定代表人 |
| 归档记录 | `archive` | 归档 | 归档分类、保存位置、保管期限 |
| 到期提醒 | `expiry` | 提醒记录 | 关联合同、到期性质、提醒日期 |
| 条款冲突 | `conflict` | 冲突记录 | 冲突条款、冲突根源、协商方案 |
| 补充协议 | `amendment` | 补充协议 | 原始合同、补充内容、签署日期 |
| 争议案件 | `dispute` | 案件 | 案由、涉案合同、标的金额 |
| 风险统计 | `statistics` | 统计报告 | 统计周期、合同总数、风险合同数 |
| 外聘意见 | `external_opinion` | 意见书 | 律所名称、出具日期、法律意见 |
| 案例库 | `knowledge` | 案例 | 案例名称、案由分类、裁判结果 |

## 签约方定向修订稿（`party_info` 新增能力）

签约方信息模块新增“按签约方身份生成定向修订草稿”的能力，领域逻辑集中在
`backend/app/services/party_draft.py`，HTTP 接口在 `backend/app/routers/party_draft.py`
（路由先于通用资源路由注册，前缀 `/api/party`），前端入口为侧边栏「签方定向稿」（路由 `/party-draft`，
页面 `frontend/src/views/PartyDraftView.vue`，API 封装 `frontend/src/api/party-draft.ts`）。

核心规则与场景不变量：

- **授权片段检索**：`GET /api/party/evidence`（带 `agent_id`、`acting_party` 时返回当前可用性）
  与 `GET /api/party/evidence/search` 只返回当前身份下经授权的片段；片段带论点、原文版本、
  版本哈希、归属方（甲方私有 / 公开）与依据类型（如报价论点的独立公开依据）。
- **按实际受理对象确定证据范围**：`POST /api/party/drafts/generate` 以受理申请
  （`/api/party/intakes`，种子申请 `PA-2026-0001`）的“当前受理对象 + 当前有效授权”实时重算范围；
  未转交时不能按另一签约方身份生成（`ACCEPTANCE_SCOPE_MISMATCH`）。
- **旧稿不得承接受限引文**：`base_draft_id` 只借论点结构，引文一律回片段库按当前授权重新解析；
  显式 `inherit_quotes_from_draft_id` 命中当前无权片段时返回 `INHERIT_RESTRICTED_QUOTE_FORBIDDEN`（403）。
- **版本可识别、内外分离**：签方修订稿（`party_draft`）与内部方案（`party_internal_plan`）
  分别记录各自实际使用的 `片段编号 + 原文版本 + 版本哈希`；`internal_only` 内部参考摘录只进内部方案，
  生成时即被拦截，外发正文还会做一次脱敏替换，绝不把内部参考摘录塞进外发稿。
- **幂等外发**：`POST /api/party/drafts/{id}/dispatch` 必须带 `idempotency_key`；同一键只建一条
  `party_dispatch` 记录，授权变更后的重试返回首次记录（`replayed=true`）且内容快照不变；
  授权变更后用新键外发旧稿会被 `AUTHORIZATION_CHANGED`（403）拦截；接收方还必须在证据范围的
  `可签发接收方` 内（含甲方私有保密论点的稿仅可签发甲方，仅含公开报价依据的稿可签发甲、乙双方）。
- **采纳即消费证据范围**：`POST /api/party/drafts/{id}/adopt` 或
  `POST /api/party/intakes/{id}/submit-review` 把定向稿转为 `replacement` 修正建议并执行
  「采纳建议」，证据范围快照与 `可签发接收方` 随链路复制到 `approval` 审批节点；定向稿一次性消费，
  重复采纳返回同一审批，不产生第二条链路。
- **审批核对包**：`GET /api/party/approvals/{id}/review-package` 返回审批可接收的论点（含公开依据与
  版本）、被拒绝内容及原因码、合同事实（沿用原申请、无须重录）和可签发接收方；审批通过仍走既有
  `POST /api/approval/{id}/actions` 并自动生成签章记录。
- **有权法务复核原记录**：`GET /api/party/drafts/{id}/original?reviewer_agent_id=agent-wang`
  要求复核代理具备「有权法务/合规复核」角色，返回含保密与报价两个论点的原始稿件与内部证据包并写
  复核审计；普通代理经 `GET /api/party/drafts/{id}?agent_id=...&acting_party=...` 只能拿到按当前
  范围脱敏的视图（保密论点不可见）。
- `POST /api/party/scenario/reset` 可把 `party_*` 集合及本能力产生的修正建议/审批/签章链路重置为
  种子状态，供界面“一键演练完整场景”反复验收。

完整叙事场景的服务级验收见 `backend/tests/test_party_draft.py`（5 个用例，覆盖上述全部不变量）；
运行：

```bash
cd backend && .venv/bin/python -m pytest tests/ -q
```

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
