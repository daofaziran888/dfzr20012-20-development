"""签约方定向修订草稿领域服务。

为「签约方信息」模块补齐按签约方身份（甲方/乙方）生成定向修订草稿的能力：

* 经办法务检索“经过授权的文本片段”，据此生成签方修订稿；
* 同时按归属权限保留能送审的内部证据包（内部方案）；
* 授权撤销 / 转交后，证据范围按“实际受理对象 + 当前有效授权”实时重算，
  旧草稿不得作为受限引文的承接来源；
* 签方修订稿与内部方案分别记录各自实际使用的原文版本（版本号 + 哈希）；
* 内部参考摘录只进入内部方案，绝不进入外发稿与外发快照；
* 外发按幂等请求键受理：同一重试请求只放出一次，授权变更后的重试返回原记录；
* 修正建议采纳定向稿时消费其证据范围快照，审批包给出“可签发接收方”与剔除原因；
* 原始记录对有权法务保持完整可复核，无权方只能看到按当前范围脱敏的视图。

数据落在 store 的 party_* 集合中，与通用 18 个业务模块共用同一 sqlite 仓库。
"""
from __future__ import annotations

import copy
import hashlib
from datetime import datetime
from typing import Any

from app.store import store

PARTY_A = "甲方"
PARTY_B = "乙方"
PARTIES = [PARTY_A, PARTY_B]

CLAIM_CONFIDENTIAL = "保密论点"
CLAIM_PRICING = "报价论点"
DEFAULT_ARGUMENTS = [CLAIM_CONFIDENTIAL, CLAIM_PRICING]

# 只有具备这些角色的代理才能复核含受限引文的原始记录。
PRIVILEGED_REVIEW_ROLES = {"有权法务", "合规复核", "合规部", "系统管理员"}

AGENT_MODULE = "party_agent"
GRANT_MODULE = "party_grant"
EVIDENCE_MODULE = "party_evidence"
INTAKE_MODULE = "party_intake"
DRAFT_MODULE = "party_draft"
PLAN_MODULE = "party_internal_plan"
DISPATCH_MODULE = "party_dispatch"


class PartyDraftError(Exception):
    """业务门禁错误：code 供接口/测试断言，status_code 决定 HTTP 语义。"""

    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def fragment_version_hash(fragment: dict[str, Any]) -> str:
    """同一「片段编号 + 原文版本 + 摘录文本」对应稳定的版本指纹。"""
    raw = "|".join(
        str(fragment.get(key, ""))
        for key in ("片段编号", "原文版本", "原文摘录")
    )
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# 场景种子：甲方私有保密论点、具有独立公开依据的报价论点、甲方内部参考摘录、
# 代理与授权、以及“PA-2026-0001 原申请”（合同事实随受理记录留存）。
# ---------------------------------------------------------------------------
SCENARIO_SEED: dict[str, list[dict[str, Any]]] = {
    AGENT_MODULE: [
        {
            "id": 1,
            "agent_id": "agent-zhang",
            "姓名": "张法务",
            "角色": ["经办法务"],
            "所属部门": "法务部",
            "状态": "在职",
            "登记编号": "AGENT-001",
            "负责人": "张法务",
            "生效版本": "v1",
            "备注说明": "本笔申请的经办法务，先后按甲方、乙方身份办理",
        },
        {
            "id": 2,
            "agent_id": "agent-wang",
            "姓名": "王法务",
            "角色": ["有权法务", "合规复核"],
            "所属部门": "合规部",
            "状态": "在职",
            "登记编号": "AGENT-002",
            "负责人": "王法务",
            "生效版本": "v1",
            "备注说明": "有权复核含签约方私有论点的原始记录与内部证据包",
        },
        {
            "id": 3,
            "agent_id": "agent-li",
            "姓名": "李法务",
            "角色": ["经办法务"],
            "所属部门": "法务部",
            "状态": "在职",
            "登记编号": "AGENT-003",
            "负责人": "李法务",
            "生效版本": "v1",
            "备注说明": "备用经办法务",
        },
    ],
    GRANT_MODULE: [
        {
            "id": 1,
            "登记编号": "GRANT-A-2026-001",
            "授权编号": "GRANT-A-2026-001",
            "agent_id": "agent-zhang",
            "经办代理": "张法务",
            "授权签约方": PARTY_A,
            "授权主体名称": "北京智远科技有限公司",
            "关联申请编号": "PA-2026-0001",
            "授权范围": [CLAIM_CONFIDENTIAL, CLAIM_PRICING],
            "状态": "有效",
            "授权时间": "2026-11-20 09:30:00",
            "撤销时间": "",
            "撤销原因": "",
            "负责人": "张法务",
            "生效版本": "v1",
            "备注说明": "甲方就原申请 PA-2026-0001 授权张法务检索其私有文本片段并生成定向修订稿",
        },
        {
            "id": 2,
            "登记编号": "GRANT-B-2026-001",
            "授权编号": "GRANT-B-2026-001",
            "agent_id": "agent-zhang",
            "经办代理": "张法务",
            "授权签约方": PARTY_B,
            "授权主体名称": "深圳数据通信息技术有限公司",
            "关联申请编号": "PA-2026-0001",
            "授权范围": [CLAIM_PRICING],
            "状态": "有效",
            "授权时间": "2026-11-28 14:00:00",
            "撤销时间": "",
            "撤销原因": "",
            "负责人": "张法务",
            "生效版本": "v1",
            "备注说明": "转交后乙方就同一原申请授权张法务按乙方受理范围办理（报价论点另有公开依据）",
        },
    ],
    EVIDENCE_MODULE: [
        {
            "id": 1,
            "登记编号": "EVD-A-CONF-001",
            "片段编号": "EV-A-CONF-001",
            "标题": "甲方保密信息范围与期限原文",
            "论点": CLAIM_CONFIDENTIAL,
            "论点键": "confidentiality",
            "原文版本": "CONF-CLAUSE-v2.1",
            "版本日期": "2026-10-12",
            "原文摘录": (
                "甲方在本项目磋商及履行中披露的客户名单、报价底限、技术文档与接口资料"
                "均为甲方商业秘密；接收方未经甲方书面同意不得向第三方披露，"
                "保密义务自信息披露之日起持续五年。"
            ),
            "归属方": PARTY_A,
            "归属主体": "北京智远科技有限公司",
            "密级": "私有",
            "依据类型": "甲方私有证据",
            "公开依据说明": "",
            "许可身份": [PARTY_A],
            "internal_only": False,
            "状态": "已授权",
            "负责人": "张法务",
            "生效版本": "CONF-CLAUSE-v2.1",
            "备注说明": "甲方私有保密论点原文，仅在甲方有效授权且实际受理对象为甲方时可引用",
        },
        {
            "id": 2,
            "登记编号": "EVD-B-PRICE-001",
            "片段编号": "EV-B-PRICE-001",
            "标题": "软件开发人月单价公开报价依据",
            "论点": CLAIM_PRICING,
            "论点键": "pricing_public",
            "原文版本": "PUB-PRICE-CATALOG-2026Q3-v3",
            "版本日期": "2026-09-30",
            "原文摘录": (
                "《2026年度软件服务公开报价目录》第3章载明：软件开发高级工程师人月单价"
                "为人民币28,000元，该目录由行业协会软件服务报价平台公开发布，"
                "任何缔约方均可独立检索核验。"
            ),
            "归属方": "公开",
            "归属主体": "行业协会软件服务公开报价目录",
            "密级": "公开",
            "依据类型": "独立公开依据",
            "公开依据说明": (
                "公开来源：行业协会软件服务报价平台，目录编号 PUB-PRICE-2026Q3；"
                "不依赖任何签约方授权，乙方可独立核验"
            ),
            "许可身份": [PARTY_A, PARTY_B],
            "internal_only": False,
            "状态": "已授权",
            "负责人": "张法务",
            "生效版本": "PUB-PRICE-CATALOG-2026Q3-v3",
            "备注说明": "报价论点具有独立公开依据，甲方授权撤销不影响该片段的使用",
        },
        {
            "id": 3,
            "登记编号": "EVD-I-INTERNAL-001",
            "片段编号": "EV-I-INTERNAL-001",
            "标题": "报价谈判底线内部参考摘录",
            "论点": CLAIM_PRICING,
            "论点键": "pricing_internal",
            "参考类型": "内部参考摘录",
            "原文版本": "INTERNAL-COST-v1.0",
            "版本日期": "2026-11-18",
            "原文摘录": (
                "内部谈判参考：本项目报价人月成本约21,000元，对外谈判底线为22,000元，"
                "低于该价格不得签约。"
            ),
            "归属方": PARTY_A,
            "归属主体": "北京智远科技有限公司内部",
            "密级": "内部参考",
            "依据类型": "内部参考",
            "公开依据说明": "",
            "许可身份": [],
            "internal_only": True,
            "状态": "已授权",
            "负责人": "张法务",
            "生效版本": "INTERNAL-COST-v1.0",
            "备注说明": "内部参考摘录，只进入内部方案证据包供有权法务复核，禁止进入任何外发稿",
        },
    ],
    INTAKE_MODULE: [
        {
            "id": 1,
            "登记编号": "PA-2026-0001",
            "申请编号": "PA-2026-0001",
            "合同名称": "2026年度软件开发服务合同",
            "合同编号": "CONT-0001",
            PARTY_A: "北京智远科技有限公司",
            PARTY_B: "深圳数据通信息技术有限公司",
            "标的": "软件开发服务（含接口对接与验收）",
            "合同金额": 850000.0,
            "签署日期": "2026-09-01",
            "合同事实": (
                "合同名称：2026年度软件开发服务合同；合同编号：CONT-0001；"
                "甲方：北京智远科技有限公司；乙方：深圳数据通信息技术有限公司；"
                "标的：软件开发服务（含接口对接与验收）；合同金额：人民币850,000元；"
                "签署日期：2026-09-01；生效版本：v1.0。"
            ),
            "当前受理对象": PARTY_A,
            "受理状态": "已受理",
            "经办代理": "agent-zhang",
            "经办人姓名": "张法务",
            "受理时间": "2026-11-20 09:35:00",
            "转交记录": [],
            "送审状态": "未送审",
            "当前审批_id": None,
            "当前审批编号": "",
            "最近送审时间": "",
            "负责人": "张法务",
            "生效版本": "v1.0",
            "备注说明": "原申请：原稿含甲方私有保密论点与公开报价论点；转交后乙方沿用本申请送审",
        },
    ],
    DRAFT_MODULE: [],
    PLAN_MODULE: [],
    DISPATCH_MODULE: [],
}


class PartyDraftService:
    """签约方定向修订稿领域服务（无状态骨架之外的全部业务规则在此）。"""

    # ------------------------------------------------------------------ seed
    def __init__(self) -> None:
        self._ensure_seed()

    def _ensure_seed(self) -> None:
        """首次使用时写入场景基础数据；已存在则不覆盖（运行期数据由 reset 重建）。"""
        if store.rows(EVIDENCE_MODULE):
            return
        for module, rows in SCENARIO_SEED.items():
            if not rows:
                # 空集合也要确保模块行存在，便于后续 upsert。
                with store.edit(module):
                    store.rows(module)
                continue
            with store.edit(module):
                current = store.rows(module)
                if not current:
                    current.extend(copy.deepcopy(rows))

    def reset_scenario(self) -> dict[str, int]:
        """清空 party_* 集合并重建场景种子；同时清理由定向稿产生的关联链路。"""
        counts: dict[str, int] = {}
        for module, rows in SCENARIO_SEED.items():
            with store.edit(module):
                records = store.rows(module)
                records.clear()
                records.extend(copy.deepcopy(rows))
            counts[module] = len(rows)
        # 清理本能力产生的修正建议 / 审批 / 签章链路，保证场景可反复演练。
        party_repl_ids: set[int] = set()
        with store.edit("replacement"):
            repl_rows = store.rows("replacement")
            party_repl_ids = {
                int(r["id"]) for r in repl_rows if r.get("_party_draft_id") is not None
            }
            repl_rows[:] = [r for r in repl_rows if r.get("_party_draft_id") is None]
        party_approval_ids: set[int] = set()
        with store.edit("approval"):
            appr_rows = store.rows("approval")
            party_approval_ids = {
                int(a["id"])
                for a in appr_rows
                if a.get("_party_draft_id") is not None
                or a.get("_replacement_id") in party_repl_ids
            }
            appr_rows[:] = [
                a
                for a in appr_rows
                if a.get("_party_draft_id") is None
                and a.get("_replacement_id") not in party_repl_ids
            ]
        with store.edit("stamp"):
            stamp_rows = store.rows("stamp")
            stamp_rows[:] = [
                s for s in stamp_rows if s.get("_approval_id") not in party_approval_ids
            ]
        return counts

    # ------------------------------------------------------------- lookups
    def list_agents(self) -> list[dict[str, Any]]:
        return copy.deepcopy(store.rows(AGENT_MODULE))

    def _agent(self, agent_id: str | int) -> dict[str, Any]:
        agent = next(
            (
                a
                for a in store.rows(AGENT_MODULE)
                if a.get("agent_id") == agent_id or str(a.get("id")) == str(agent_id)
            ),
            None,
        )
        if agent is None:
            raise PartyDraftError(
                "AGENT_NOT_FOUND", f"经办代理「{agent_id}」未登记", 404
            )
        return agent

    def _intake(self, intake_id: int | None, application_code: str | None) -> dict[str, Any]:
        rows = store.rows(INTAKE_MODULE)
        intake = None
        if intake_id is not None:
            intake = next((r for r in rows if int(r["id"]) == int(intake_id)), None)
        elif application_code:
            intake = next((r for r in rows if r.get("申请编号") == application_code), None)
        else:
            intake = rows[0] if rows else None
        if intake is None:
            raise PartyDraftError("INTAKE_NOT_FOUND", "受理申请（原申请）不存在", 404)
        return intake

    def get_draft(self, draft_id: int) -> dict[str, Any]:
        draft = store.find(DRAFT_MODULE, int(draft_id))
        if draft is None:
            raise PartyDraftError(
                "DRAFT_NOT_FOUND", f"签方修订稿 {draft_id} 不存在", 404
            )
        return draft

    def list_drafts(self, intake_id: int | None = None) -> list[dict[str, Any]]:
        rows = store.rows(DRAFT_MODULE)
        if intake_id is not None:
            rows = [r for r in rows if r.get("intake_id") == int(intake_id)]
        return copy.deepcopy(sorted(rows, key=lambda r: int(r.get("id", 0))))

    def list_plans(self) -> list[dict[str, Any]]:
        return copy.deepcopy(store.rows(PLAN_MODULE))

    def list_dispatches(self, draft_id: int | None = None) -> list[dict[str, Any]]:
        rows = store.rows(DISPATCH_MODULE)
        if draft_id is not None:
            rows = [r for r in rows if r.get("草稿_id") == int(draft_id)]
        return copy.deepcopy(sorted(rows, key=lambda r: int(r.get("id", 0))))

    def list_grants(self) -> list[dict[str, Any]]:
        return copy.deepcopy(store.rows(GRANT_MODULE))

    def list_intakes(self) -> list[dict[str, Any]]:
        return copy.deepcopy(store.rows(INTAKE_MODULE))

    # ------------------------------------------------------- authorization
    @staticmethod
    def _arg_matches(fragment: dict[str, Any], argument: str) -> bool:
        return fragment.get("论点") == argument or fragment.get("论点键") == argument

    def _active_grant(
        self,
        agent_id: str,
        party: str,
        application_code: str | None = None,
    ) -> dict[str, Any] | None:
        for grant in store.rows(GRANT_MODULE):
            if grant.get("agent_id") != agent_id or grant.get("授权签约方") != party:
                continue
            if grant.get("状态") != "有效":
                continue
            linked = grant.get("关联申请编号")
            if application_code and linked and linked != application_code:
                continue
            return grant
        return None

    def _fragment_access(
        self,
        fragment: dict[str, Any],
        agent_id: str,
        party: str,
        application_code: str | None = None,
    ) -> tuple[bool, str, str]:
        """判断某片段在「当前受理身份 + 当前授权」下是否可用于生成定向稿。"""
        if fragment.get("internal_only"):
            return (
                False,
                "INTERNAL_REFERENCE_ONLY",
                "内部参考摘录按归属权限只保留在内部方案中，不得用于生成签方修订稿或进入外发稿",
            )
        if fragment.get("状态") != "已授权":
            return False, "FRAGMENT_DISABLED", f"片段 {fragment.get('片段编号')} 已停用"
        is_public = fragment.get("密级") == "公开" or fragment.get("依据类型") == "独立公开依据"
        if is_public:
            return (
                True,
                "PUBLIC_BASIS",
                "报价论点具有独立公开依据，任何签约方均可检索核验并引用，不受甲方授权撤销影响",
            )
        owner = fragment.get("归属方", "")
        if party != owner:
            return (
                False,
                "ATTRIBUTION_OUT_OF_SCOPE",
                f"该片段归属{owner}私有（{fragment.get('片段编号')}），"
                f"当前实际受理对象为{party}，按受理对象重算的证据范围不含此受限引文",
            )
        grant = self._active_grant(agent_id, party, application_code)
        if grant is None:
            return (
                False,
                "AUTHORIZATION_REVOKED",
                f"{party}对经办代理 {agent_id} 的授权已撤销或不存在，"
                f"不能使用归属{party}的私有片段 {fragment.get('片段编号')}",
            )
        scopes = grant.get("授权范围") or []
        argument = fragment.get("论点", "")
        if scopes and argument not in scopes and fragment.get("论点键") not in scopes:
            return (
                False,
                "GRANT_SCOPE_LIMITED",
                f"授权 {grant.get('授权编号')} 的范围未包含论点「{argument}」",
            )
        return (
            True,
            "PARTY_GRANT",
            f"经{party}有效授权（{grant.get('授权编号')}），可按归属权限引用",
        )

    def list_evidence(
        self,
        *,
        agent_id: str | None = None,
        acting_party: str | None = None,
        keyword: str | None = None,
        argument: str | None = None,
        include_internal: bool = False,
    ) -> list[dict[str, Any]]:
        """检索文本片段；带身份上下文时附加当前可用性判定。"""
        rows = store.rows(EVIDENCE_MODULE)
        if argument:
            rows = [r for r in rows if r.get("论点") == argument or r.get("论点键") == argument]
        if keyword:
            word = keyword.casefold()
            rows = [
                r
                for r in rows
                if word in str(r.get("标题", "")).casefold()
                or word in str(r.get("原文摘录", "")).casefold()
                or word in str(r.get("片段编号", "")).casefold()
                or word in str(r.get("论点", "")).casefold()
            ]
        items: list[dict[str, Any]] = []
        for fragment in rows:
            if fragment.get("internal_only") and not include_internal:
                continue
            item = copy.deepcopy(fragment)
            if agent_id and acting_party:
                allowed, code, reason = self._fragment_access(
                    fragment, agent_id, acting_party
                )
                item["当前可用"] = allowed
                item["可用性码"] = code
                item["可用性说明"] = reason
            items.append(item)
        return items

    def search_authorized_fragments(
        self,
        agent_id: str,
        acting_party: str,
        *,
        argument_keys: list[str] | None = None,
        keyword: str | None = None,
    ) -> list[dict[str, Any]]:
        """经办法务检索“经过授权的文本片段”：只返回当前身份下可用的片段。"""
        self._agent(agent_id)
        requested = argument_keys or DEFAULT_ARGUMENTS
        result = []
        for fragment in self.list_evidence(keyword=keyword, include_internal=True):
            if not any(
                fragment.get("论点") == arg or fragment.get("论点键") == arg
                for arg in requested
            ):
                continue
            allowed, _code, _reason = self._fragment_access(fragment, agent_id, acting_party)
            if allowed:
                result.append(fragment)
        return result

    # ------------------------------------------------------------- grants
    def create_grant(self, values: dict[str, Any]) -> dict[str, Any]:
        agent = self._agent(str(values.get("agent_id", "")))
        party = values.get("授权签约方") or values.get("party")
        if party not in PARTIES:
            raise PartyDraftError("PARTY_INVALID", f"授权签约方必须是 {'/'.join(PARTIES)}", 400)
        with store.edit(GRANT_MODULE):
            rows = store.rows(GRANT_MODULE)
            gid = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            code = values.get("授权编号") or f"GRANT-{gid:04d}"
            grant = {
                "id": gid,
                "登记编号": code,
                "授权编号": code,
                "agent_id": agent["agent_id"],
                "经办代理": agent.get("姓名", ""),
                "授权签约方": party,
                "授权主体名称": values.get("授权主体名称", ""),
                "关联申请编号": values.get("关联申请编号") or values.get("application_code", ""),
                "授权范围": values.get("授权范围") or values.get("scope_arguments") or DEFAULT_ARGUMENTS,
                "状态": "有效",
                "授权时间": now_text(),
                "撤销时间": "",
                "撤销原因": "",
                "负责人": agent.get("姓名", ""),
                "生效版本": "v1",
                "备注说明": values.get("备注说明", "经接口登记的签约方授权"),
            }
            rows.append(grant)
        return grant

    def revoke_grant(self, grant_id: int, reason: str = "") -> dict[str, Any]:
        with store.edit(GRANT_MODULE):
            grant = store.find(GRANT_MODULE, int(grant_id))
            if grant is None:
                raise PartyDraftError("GRANT_NOT_FOUND", f"授权 {grant_id} 不存在", 404)
            if grant.get("状态") != "已撤销":
                grant["状态"] = "已撤销"
                grant["撤销时间"] = now_text()
                grant["撤销原因"] = reason or "授权变更：撤销该签约方对经办代理的授权"
        return copy.deepcopy(grant)

    # ------------------------------------------------------------ intakes
    def create_intake(self, values: dict[str, Any]) -> dict[str, Any]:
        self._ensure_seed()
        contract_name = str(values.get("合同名称") or "").strip()
        party_a = str(values.get(PARTY_A) or values.get("甲方主体") or "").strip()
        party_b = str(values.get(PARTY_B) or values.get("乙方主体") or "").strip()
        if not contract_name or not party_a or not party_b:
            raise PartyDraftError(
                "INTAKE_FIELDS_MISSING",
                "受理申请必须包含合同名称、甲方主体、乙方主体（合同事实随原申请留存，后续送审无须重录）",
                400,
            )
        with store.edit(INTAKE_MODULE):
            rows = store.rows(INTAKE_MODULE)
            iid = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            code = values.get("申请编号") or f"PA-2026-{iid:04d}"
            facts = values.get("合同事实") or (
                f"合同名称：{contract_name}；甲方：{party_a}；乙方：{party_b}；"
                f"标的：{values.get('标的', '')}；合同金额：{values.get('合同金额', '')}；"
                f"签署日期：{values.get('签署日期', '')}。"
            )
            intake = {
                "id": iid,
                "登记编号": code,
                "申请编号": code,
                "合同名称": contract_name,
                "合同编号": values.get("合同编号", ""),
                PARTY_A: party_a,
                PARTY_B: party_b,
                "标的": values.get("标的", ""),
                "合同金额": values.get("合同金额"),
                "签署日期": values.get("签署日期", ""),
                "合同事实": facts,
                "当前受理对象": values.get("当前受理对象") or PARTY_A,
                "受理状态": "已受理",
                "经办代理": values.get("agent_id", "agent-zhang"),
                "经办人姓名": values.get("经办人姓名", "张法务"),
                "受理时间": now_text(),
                "转交记录": [],
                "送审状态": "未送审",
                "当前审批_id": None,
                "当前审批编号": "",
                "最近送审时间": "",
                "负责人": values.get("经办人姓名", "张法务"),
                "生效版本": values.get("生效版本", "v1.0"),
                "备注说明": values.get("备注说明", ""),
            }
            rows.append(intake)
        return intake

    def handover_intake(
        self,
        intake_id: int,
        *,
        new_party: str,
        agent_id: str,
        reason: str = "",
    ) -> dict[str, Any]:
        self._agent(agent_id)
        if new_party not in PARTIES:
            raise PartyDraftError("PARTY_INVALID", f"接手签约方必须是 {'/'.join(PARTIES)}", 400)
        with store.edit(INTAKE_MODULE):
            intake = store.find(INTAKE_MODULE, int(intake_id))
            if intake is None:
                raise PartyDraftError("INTAKE_NOT_FOUND", f"受理申请 {intake_id} 不存在", 404)
            old_party = intake.get("当前受理对象")
            log = intake.setdefault("转交记录", [])
            log.append(
                {
                    "转交前受理对象": old_party,
                    "转交后受理对象": new_party,
                    "经办代理": agent_id,
                    "时间": now_text(),
                    "原因": reason or f"办理范围转交至{new_party}",
                }
            )
            intake["当前受理对象"] = new_party
            intake["受理状态"] = "已转交" if old_party != new_party else intake.get("受理状态", "已受理")
            intake["更新时间"] = now_text()
        return copy.deepcopy(intake)

    # ------------------------------------------------------------- drafts
    def _recipients_for(self, included: list[dict[str, Any]]) -> list[str]:
        """证据范围决定可签发接收方：公开片段不限制；私有片段把接收方收敛到归属方。"""
        allowed = set(PARTIES)
        for fragment in included:
            if fragment.get("密级") == "私有":
                allowed &= {fragment.get("归属方")}
        return [party for party in PARTIES if party in allowed]

    def _source_ref(self, fragment: dict[str, Any], *, used_as: str = "draft") -> dict[str, Any]:
        return {
            "片段id": fragment["id"],
            "片段编号": fragment.get("片段编号", ""),
            "标题": fragment.get("标题", ""),
            "论点": fragment.get("论点", ""),
            "原文版本": fragment.get("原文版本", ""),
            "版本日期": fragment.get("版本日期", ""),
            "版本哈希": fragment_version_hash(fragment),
            "原文摘录": fragment.get("原文摘录", ""),
            "归属方": fragment.get("归属方", ""),
            "密级": fragment.get("密级", ""),
            "依据类型": fragment.get("依据类型", ""),
            "公开依据说明": fragment.get("公开依据说明", ""),
            "使用方式": used_as,
        }

    def _section_text(
        self, scope_party: str, argument: str, fragments: list[dict[str, Any]]
    ) -> str:
        quotes = "\n".join(
            f"  · 引用片段 {f.get('片段编号')}（原文版本 {f.get('原文版本')}）：{f.get('原文摘录')}"
            for f in fragments
        )
        if argument == CLAIM_CONFIDENTIAL:
            return (
                f"【{argument}·定向修订建议｜定向身份：{scope_party}】\n"
                "建议将保密条款修订为：“保密信息范围以披露方书面或可识别方式标注的信息为准，"
                "包括客户名单、报价底限、技术文档与接口资料；接收方应采取不低于保护自身同类信息的"
                "保管措施，未经披露方书面同意不得向第三方披露，保密期限自披露之日起不少于五年。”\n"
                f"该论点按{scope_party}的归属权限检索授权片段生成，实际使用原文如下：\n{quotes}"
            )
        if argument == CLAIM_PRICING:
            public_note = "；".join(
                f.get("公开依据说明", "") for f in fragments if f.get("公开依据说明")
            )
            return (
                f"【{argument}·定向修订建议｜定向身份：{scope_party}】\n"
                "建议在费用条款中写入可独立核验的公开计价依据：“软件开发人月单价按"
                "《2026年度软件服务公开报价目录》（2026Q3版）第3章执行，为人民币28,000元/人月；"
                "公开目录更新的，以缔约时有效版本为准。”\n"
                "该论点具有独立公开依据，不依赖任一签约方的私有授权，可由双方独立核验。\n"
                f"公开依据：{public_note or '见所引公开目录'}\n"
                f"实际使用原文如下：\n{quotes}"
            )
        return (
            f"【{argument}·定向修订建议｜定向身份：{scope_party}】\n"
            f"依据经授权的文本片段形成修订表述，实际使用原文如下：\n{quotes}"
        )

    def _guard_inherit(
        self,
        base_draft_id: int,
        agent_id: str,
        scope_party: str,
        application_code: str,
    ) -> None:
        """显式要求沿用旧稿引文时，逐片段按当前范围复核；受限即拒绝承接。"""
        base = self.get_draft(base_draft_id)
        fragments = store.rows(EVIDENCE_MODULE)
        for ref in base.get("使用原文版本", []):
            fragment = next((f for f in fragments if f["id"] == ref.get("片段id")), None)
            if fragment is None:
                continue
            allowed, code, reason = self._fragment_access(
                fragment, agent_id, scope_party, application_code
            )
            if not allowed:
                raise PartyDraftError(
                    "INHERIT_RESTRICTED_QUOTE_FORBIDDEN",
                    f"旧稿 {base.get('草稿编号')} 含当前办理范围外的受限引文"
                    f"（{ref.get('片段编号')}·{ref.get('论点')}：{reason}）。"
                    "刚失去资格的代理不能用旧草稿承接受限引文，"
                    "请按实际受理对象重新检索经过授权的文本片段生成新稿",
                    403,
                )

    def generate_draft(
        self,
        *,
        agent_id: str,
        intake_id: int | None = None,
        application_code: str | None = None,
        target_party: str | None = None,
        argument_keys: list[str] | None = None,
        fragment_ids: list[int] | None = None,
        base_draft_id: int | None = None,
        inherit_quotes_from_draft_id: int | None = None,
    ) -> dict[str, Any]:
        """按当前实际受理对象生成签方修订稿，并同步留存内部证据方案。"""
        self._ensure_seed()
        agent = self._agent(agent_id)
        intake = self._intake(intake_id, application_code)
        accepted_party = intake.get("当前受理对象")
        if accepted_party not in PARTIES:
            raise PartyDraftError(
                "INTAKE_SCOPE_INVALID",
                f"受理对象「{accepted_party}」不是甲方/乙方，无法确定证据范围",
                409,
            )
        if target_party is not None and target_party != accepted_party:
            raise PartyDraftError(
                "ACCEPTANCE_SCOPE_MISMATCH",
                f"当前实际受理对象为{accepted_party}，不能按{target_party}身份生成定向稿；"
                "请先办理转交/受理，再按新的实际受理对象生成",
                409,
            )
        scope_party = accepted_party
        application_code = intake["申请编号"]
        requested = list(argument_keys or DEFAULT_ARGUMENTS)

        if inherit_quotes_from_draft_id is not None:
            self._guard_inherit(
                inherit_quotes_from_draft_id, agent_id, scope_party, application_code
            )

        base_note = ""
        if base_draft_id is not None:
            base = self.get_draft(base_draft_id)
            base_note = (
                f"以旧稿 {base.get('草稿编号')} 的论点结构为线索；"
                "全部原文版本回片段库按当前授权重新解析，未复制旧稿中的受限引文"
            )

        fragments = store.rows(EVIDENCE_MODULE)
        explicit = bool(fragment_ids)
        if explicit:
            wanted = set(fragment_ids or [])
            pool = [f for f in fragments if int(f["id"]) in wanted]
            if len(pool) != len(wanted):
                raise PartyDraftError(
                    "FRAGMENT_NOT_FOUND", "部分指定文本片段不存在", 404
                )
        else:
            pool = [
                f
                for f in fragments
                if any(self._arg_matches(f, arg) for arg in requested)
            ]

        included: list[dict[str, Any]] = []
        excluded: list[dict[str, Any]] = []
        for fragment in pool:
            allowed, code, reason = self._fragment_access(
                fragment, agent_id, scope_party, application_code
            )
            if allowed:
                included.append(fragment)
            else:
                excluded.append(
                    {
                        "论点": fragment.get("论点", ""),
                        "片段id": fragment.get("id"),
                        "片段编号": fragment.get("片段编号", ""),
                        "原文版本": fragment.get("原文版本", ""),
                        "归属方": fragment.get("归属方", ""),
                        "密级": fragment.get("密级", ""),
                        "原因码": code,
                        "原因": reason,
                    }
                )

        if not explicit:
            candidate_arguments = {f.get("论点") for f in pool}
            for argument in requested:
                if argument not in candidate_arguments:
                    excluded.append(
                        {
                            "论点": argument,
                            "片段id": None,
                            "片段编号": "",
                            "原文版本": "",
                            "归属方": "",
                            "密级": "",
                            "原因码": "NO_AUTHORIZED_FRAGMENT",
                            "原因": f"片段库中没有检索到「{argument}」对应的文本片段",
                        }
                    )

        # 组装修订稿：按请求论点顺序分节，每节标注实际使用的原文版本。
        def order_key(name: str) -> int:
            return requested.index(name) if name in requested else 99

        sections: list[dict[str, Any]] = []
        refs: list[dict[str, Any]] = []
        for argument in sorted({f.get("论点", "") for f in included}, key=order_key):
            frags = [f for f in included if f.get("论点") == argument]
            section_text = self._section_text(scope_party, argument, frags)
            section_refs = [self._source_ref(f) for f in frags]
            refs.extend(section_refs)
            sections.append(
                {
                    "论点": argument,
                    "修订正文": section_text,
                    "依据片段": section_refs,
                    "依据性质": sorted({f.get("依据类型", "") for f in frags if f.get("依据类型")}),
                }
            )

        header = f"签方修订稿（按签约方身份定向：{scope_party}）\n申请编号：{application_code}\n"
        body = header + "\n" + "\n\n".join(s["修订正文"] for s in sections)
        body = body.strip()
        # 外发稿防御性清洗：任何内部参考摘录原文都不得出现在外发正文中。
        external_body = body
        for internal in fragments:
            if internal.get("internal_only") and internal.get("原文摘录"):
                external_body = external_body.replace(
                    internal["原文摘录"], "〔内部参考摘录已按归属权限剔除〕"
                )

        allowed_recipients = self._recipients_for(included)
        active_grant = self._active_grant(agent_id, scope_party, application_code)

        # 先从已提交数据计算编号，再把内部方案与签方修订稿分别写入各自集合，
        # 避免跨集合共享事务上下文导致其中一个集合未落库。
        did = max((int(r.get("id", 0)) for r in store.rows(DRAFT_MODULE)), default=0) + 1
        pid = max((int(r.get("id", 0)) for r in store.rows(PLAN_MODULE)), default=0) + 1
        draft_code = f"PD-{did:04d}"
        plan_code = f"IP-{pid:04d}"
        now = now_text()

        scope = {
            "scope编号": f"ESCOPE-{did:04d}",
            "申请编号": application_code,
            "实际受理对象": scope_party,
            "定向签约方": scope_party,
            "经办代理": agent_id,
            "经办人姓名": agent.get("姓名", ""),
            "范围判定规则": (
                "按实际受理对象与当前有效授权实时重算；不继承旧草稿权限，"
                "不复制旧稿引文；公开依据不受授权撤销影响"
            ),
            "生成时间": now,
            "使用授权编号": active_grant.get("授权编号") if active_grant else "公开依据/无私有授权",
            "纳入片段": refs,
            "剔除内容": excluded,
            "可签发接收方": allowed_recipients,
        }

        internal_entries = [
            self._source_ref(f, used_as="内部证据-修订稿引用") for f in included
        ]
        internal_refs = [
            f
            for f in fragments
            if f.get("internal_only")
            and f.get("归属方") == scope_party
            and f.get("状态") == "已授权"
        ]
        internal_reference_refs = [
            self._source_ref(f, used_as="内部参考摘录") for f in internal_refs
        ]
        plan = {
            "id": pid,
            "登记编号": plan_code,
            "方案编号": plan_code,
            "草稿_id": did,
            "关联草稿编号": draft_code,
            "申请编号": application_code,
            "目标签约方": scope_party,
            "归属权限说明": (
                "内部证据按片段归属方保留："
                + "、".join(
                    sorted(
                        {
                            f.get("归属方", "")
                            for f in included + internal_refs
                            if f.get("归属方")
                        }
                    )
                )
            ),
            "内部证据": internal_entries,
            "内部参考摘录": internal_reference_refs,
            "剔除决策": excluded,
            "使用原文版本": internal_entries + internal_reference_refs,
            "送审状态": "可送审",
            "复核角色": sorted(PRIVILEGED_REVIEW_ROLES),
            "status": "草稿",
            "pending": True,
            "abnormal": False,
            "负责人": agent.get("姓名", ""),
            "经办代理": agent_id,
            "生效版本": "v1",
            "创建时间": now,
            "备注说明": (
                "按归属权限保留的内部证据包，可随修正建议送审；"
                "内部参考摘录仅供有权法务复核，禁止进入外发稿"
            ),
        }

        draft = {
            "id": did,
            "登记编号": draft_code,
            "草稿编号": draft_code,
            "申请编号": application_code,
            "intake_id": intake["id"],
            "合同名称": intake.get("合同名称", ""),
            "目标签约方": scope_party,
            "实际受理对象": accepted_party,
            "经办代理": agent_id,
            "经办人姓名": agent.get("姓名", ""),
            "使用授权编号": scope["使用授权编号"],
            "论点列表": [s["论点"] for s in sections],
            "论点详情": sections,
            "修订正文": body,
            "外发正文": external_body,
            "使用原文版本": refs,
            "证据范围": scope,
            "排除论点": excluded,
            "可签发接收方": allowed_recipients,
            "内部方案_id": pid,
            "内部方案编号": plan_code,
            "base_draft_id": base_draft_id,
            "继承说明": base_note,
            "版本": "v1",
            "status": "草稿",
            "pending": True,
            "abnormal": False,
            "创建时间": now,
            "更新时间": now,
            "外发状态": "未外发",
            "外发次数": 0,
            "最近外发编号": "",
            "证据范围已消费": False,
            "consumed_by_replacement_id": None,
            "consumed_by_replacement_code": "",
            "consumed_by_approval_id": None,
            "consumed_at": "",
            "复核记录": [],
            "负责人": agent.get("姓名", ""),
            "生效版本": "v1",
            "备注说明": f"按{scope_party}身份定向生成；证据范围以实际受理对象为准",
        }

        with store.edit(PLAN_MODULE):
            plan_rows = store.rows(PLAN_MODULE)
            plan_rows.append(plan)
        with store.edit(DRAFT_MODULE):
            draft_rows = store.rows(DRAFT_MODULE)
            draft_rows.append(draft)

        return {
            "ok": True,
            "message": (
                f"已按{scope_party}身份生成定向稿 {draft_code}："
                f"纳入论点 {len(sections)} 个、授权片段 {len(included)} 个，"
                f"剔除/拦截 {len(excluded)} 项；可签发接收方：{'、'.join(allowed_recipients)}"
            ),
            "draft": draft,
            "internal_plan": plan,
            "scope": scope,
            "included": refs,
            "excluded": excluded,
            "allowed_recipients": allowed_recipients,
        }

    # ------------------------------------------------------------- views
    def view_draft(
        self,
        draft_id: int,
        *,
        agent_id: str | None = None,
        acting_party: str | None = None,
    ) -> dict[str, Any]:
        """按当前代理身份返回脱敏视图；无身份上下文时返回完整记录（服务间调用）。"""
        draft = self.get_draft(draft_id)
        if not agent_id:
            return {
                "ok": True,
                "access": "full",
                "draft": draft,
                "visibility": [
                    {"论点": argument, "可见": True} for argument in draft.get("论点列表", [])
                ],
            }
        self._agent(agent_id)
        party = acting_party or draft.get("目标签约方")
        fragments = store.rows(EVIDENCE_MODULE)
        visibility: list[dict[str, Any]] = []
        redacted_sections: list[dict[str, Any]] = []
        visible_texts: list[str] = []
        visible_refs: list[dict[str, Any]] = []
        for section in draft.get("论点详情", []):
            checks: list[tuple[bool, str, str]] = []
            for ref in section.get("依据片段", []):
                fragment = next((f for f in fragments if f["id"] == ref.get("片段id")), None)
                if fragment is None:
                    checks.append((False, "FRAGMENT_MISSING", "原文片段已不存在"))
                else:
                    checks.append(
                        self._fragment_access(
                            fragment, agent_id, party, draft.get("申请编号")
                        )
                    )
            visible = bool(section.get("依据片段")) and all(ok for ok, _c, _r in checks)
            if visible:
                redacted_sections.append(copy.deepcopy(section))
                visible_texts.append(section.get("修订正文", ""))
                visible_refs.extend(copy.deepcopy(section.get("依据片段", [])))
                visibility.append(
                    {"论点": section["论点"], "可见": True, "原因码": "ACCESS_GRANTED"}
                )
            else:
                primary = next(((code, reason) for ok, code, reason in checks if not ok),
                               ("ACCESS_DENIED", "当前身份无权查看该论点"))
                redacted_sections.append(
                    {
                        "论点": section["论点"],
                        "修订正文": f"（该论点的原文证据不在{party}当前受理/授权范围内，已脱敏）",
                        "依据片段": [],
                        "依据性质": [],
                        "可见": False,
                        "原因码": primary[0],
                        "原因": primary[1],
                    }
                )
                visibility.append(
                    {
                        "论点": section["论点"],
                        "可见": False,
                        "原因码": primary[0],
                        "原因": primary[1],
                    }
                )

        view = {k: v for k, v in draft.items() if k not in ("论点详情", "修订正文", "外发正文", "使用原文版本", "证据范围")}
        view["论点详情"] = redacted_sections
        view["修订正文"] = "\n\n".join(visible_texts)
        view["外发正文"] = "\n\n".join(visible_texts)
        view["使用原文版本"] = visible_refs
        scope = copy.deepcopy(draft.get("证据范围", {}))
        scope["纳入片段"] = visible_refs
        scope["查看方式"] = "按当前身份脱敏"
        view["证据范围"] = scope
        return {"ok": True, "access": "redacted", "draft": view, "visibility": visibility}

    def review_original(
        self, draft_id: int, reviewer_agent_id: str
    ) -> dict[str, Any]:
        """有权法务复核：返回原始完整稿件（含受限论点）与内部证据包，并写复核审计。"""
        draft = self.get_draft(draft_id)
        reviewer = self._agent(reviewer_agent_id)
        roles = set(reviewer.get("角色") or [])
        if not (roles & PRIVILEGED_REVIEW_ROLES):
            raise PartyDraftError(
                "REVIEW_FORBIDDEN",
                f"代理 {reviewer.get('姓名')}（角色：{'、'.join(sorted(roles)) or '无'}）"
                "不具备有权法务/合规复核角色，不能复核含受限引文的原始记录",
                403,
            )
        plan = next(
            (p for p in store.rows(PLAN_MODULE) if p.get("草稿_id") == draft_id), None
        )
        record = {
            "复核代理": reviewer_agent_id,
            "复核人姓名": reviewer.get("姓名", ""),
            "角色": sorted(roles),
            "复核时间": now_text(),
            "复核动作": "复核原始签方修订稿与内部证据包（含甲方私有保密论点）",
        }
        with store.edit(DRAFT_MODULE):
            row = store.find(DRAFT_MODULE, draft_id)
            row.setdefault("复核记录", []).append(record)
        # 重新读取，确保返回的原始记录包含本次复核审计痕迹。
        persisted_draft = self.get_draft(draft_id)
        return {
            "ok": True,
            "access": "full_original",
            "draft": persisted_draft,
            "internal_plan": plan,
            "reviewer": reviewer,
            "review_record": record,
            "message": "有权法务复核通过：原始稿件（含保密与报价两个论点）及内部证据包完整可查",
        }

    # ----------------------------------------------------------- dispatch
    def dispatch(
        self,
        draft_id: int,
        *,
        receiver: str,
        idempotency_key: str,
        agent_id: str | None = None,
        acting_party: str | None = None,
    ) -> dict[str, Any]:
        """外发定向稿；同一幂等键只受理一次，重试返回原记录且不重复放出内容。"""
        self._ensure_seed()
        if not idempotency_key or not str(idempotency_key).strip():
            raise PartyDraftError(
                "IDEMPOTENCY_KEY_REQUIRED", "外发必须携带幂等请求键（重试请求ID）", 400
            )
        key = str(idempotency_key).strip()
        if receiver not in PARTIES:
            raise PartyDraftError(
                "RECEIVER_INVALID", f"接收方必须是 {'/'.join(PARTIES)}", 400
            )
        draft = self.get_draft(draft_id)

        with store.edit(DISPATCH_MODULE):
            rows = store.rows(DISPATCH_MODULE)
            existing = next((r for r in rows if r.get("幂等键") == key), None)
            if existing is not None:
                # 重试命中：只记录重试痕迹，绝不新建外发记录、绝不再次放出内容。
                existing["重试次数"] = int(existing.get("重试次数", 0)) + 1
                existing["最近重试时间"] = now_text()
                return {
                    "ok": True,
                    "replayed": True,
                    "dispatch": copy.deepcopy(existing),
                    "message": (
                        f"幂等命中：重试请求「{key}」已于 {existing.get('受理时间')} 首次受理"
                        f"（{existing.get('外发编号')} → {existing.get('接收方')}），"
                        "返回首次外发记录，未重复放出内容"
                    ),
                }

            allowed = draft.get("可签发接收方") or []
            if receiver not in allowed:
                raise PartyDraftError(
                    "RECEIVER_NOT_ALLOWED",
                    f"定向稿 {draft.get('草稿编号')} 的证据范围仅允许签发接收方："
                    f"{'、'.join(allowed) or '无'}；不能外发给{receiver}",
                    403,
                )

            # 授权变更后，“新的”外发请求不得用旧稿放出当前范围外的受限引文。
            if agent_id:
                self._agent(agent_id)
                party = acting_party or draft.get("目标签约方")
                blocked: list[dict[str, str]] = []
                fragments = store.rows(EVIDENCE_MODULE)
                for ref in draft.get("使用原文版本", []):
                    fragment = next(
                        (f for f in fragments if f["id"] == ref.get("片段id")), None
                    )
                    if fragment is None:
                        continue
                    ok, code, reason = self._fragment_access(
                        fragment, agent_id, party, draft.get("申请编号")
                    )
                    if not ok:
                        blocked.append(
                            {
                                "片段编号": ref.get("片段编号", ""),
                                "原因码": code,
                                "原因": reason,
                            }
                        )
                if blocked:
                    detail = "；".join(f"{b['片段编号']}：{b['原因']}" for b in blocked)
                    raise PartyDraftError(
                        "AUTHORIZATION_CHANGED",
                        "授权已变更：该旧稿含当前办理范围外的受限引文，"
                        "不能以新外发请求放出；请按实际受理对象重新生成定向稿。" + detail,
                        403,
                    )

            did = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            now = now_text()
            dispatch_record = {
                "id": did,
                "登记编号": f"DSP-{did:04d}",
                "外发编号": f"DSP-{did:04d}",
                "草稿_id": int(draft_id),
                "草稿编号": draft.get("草稿编号", ""),
                "申请编号": draft.get("申请编号", ""),
                "接收方": receiver,
                "幂等键": key,
                "外发内容快照": draft.get("外发正文") or draft.get("修订正文", ""),
                "证据范围快照": {
                    "scope编号": (draft.get("证据范围") or {}).get("scope编号", ""),
                    "实际受理对象": draft.get("实际受理对象", ""),
                    "纳入片段": [r.get("片段编号") for r in draft.get("使用原文版本", [])],
                    "可签发接收方": allowed,
                },
                "状态": "已受理",
                "status": "已受理",
                "pending": False,
                "abnormal": False,
                "放出次数": 1,
                "重试次数": 0,
                "首次请求时间": now,
                "受理时间": now,
                "最近重试时间": "",
                "经办代理": agent_id or draft.get("经办代理", ""),
                "负责人": draft.get("经办人姓名", ""),
                "生效版本": draft.get("版本", "v1"),
                "备注说明": f"定向稿 {draft.get('草稿编号')} 外发给{receiver}，幂等键 {key}",
            }
            rows.append(dispatch_record)

        with store.edit(DRAFT_MODULE):
            row = store.find(DRAFT_MODULE, int(draft_id))
            row["外发状态"] = "已受理"
            row["外发次数"] = int(row.get("外发次数", 0)) + 1
            row["最近外发编号"] = dispatch_record["外发编号"]
            row["状态"] = "已外发"
            row["更新时间"] = now_text()

        return {
            "ok": True,
            "replayed": False,
            "dispatch": copy.deepcopy(dispatch_record),
            "message": (
                f"外发请求「{key}」已受理：{dispatch_record['外发编号']} → {receiver}，"
                "内容仅放出一次"
            ),
        }

    # ------------------------------------------- replacement / approval link
    def create_replacement_from_draft(
        self, draft_id: int
    ) -> tuple[dict[str, Any], bool]:
        """把定向稿转化为修正建议（携带证据范围快照），不重复创建。"""
        draft = self.get_draft(draft_id)
        existing = next(
            (r for r in store.rows("replacement") if r.get("_party_draft_id") == int(draft_id)),
            None,
        )
        if existing is not None:
            return copy.deepcopy(existing), True
        with store.edit("replacement"):
            rows = store.rows("replacement")
            rid = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            replacement = {
                "id": rid,
                "status": "草稿",
                "pending": True,
                "abnormal": False,
                "原文摘录": "；".join(
                    f"{ref.get('片段编号')}@{ref.get('原文版本')}"
                    for ref in draft.get("使用原文版本", [])
                ),
                "风险说明": (
                    f"签约方定向稿 {draft.get('草稿编号')}（定向身份：{draft.get('目标签约方')}）"
                    f"采纳为修正建议；论点：{'、'.join(draft.get('论点列表', []))}"
                ),
                "修正方案": draft.get("修订正文", ""),
                "增补条款": f"可签发接收方：{'、'.join(draft.get('可签发接收方', []))}",
                "登记编号": f"REPL-{rid:04d}",
                "负责人": draft.get("经办人姓名", ""),
                "生效版本": draft.get("版本", "v1"),
                "备注说明": f"由签方修订稿 {draft.get('草稿编号')} 转化，采纳时消费其证据范围快照",
                "_party_draft_id": int(draft_id),
                "_party_draft_code": draft.get("草稿编号", ""),
                "_evidence_scope": draft.get("证据范围", {}),
                "_allowed_recipients": draft.get("可签发接收方", []),
                "_target_party": draft.get("目标签约方", ""),
            }
            rows.append(replacement)
        return copy.deepcopy(replacement), False

    def build_review_package(self, approval_id: int) -> dict[str, Any]:
        """审批核对包：审批人据此确认能接收哪些论点、拒绝哪些内容及可签发接收方。"""
        approval = store.find("approval", int(approval_id))
        if approval is None:
            raise PartyDraftError("APPROVAL_NOT_FOUND", f"审批节点 {approval_id} 不存在", 404)
        repl_id = approval.get("_replacement_id")
        replacement = store.find("replacement", int(repl_id)) if repl_id else None
        draft_id = approval.get("_party_draft_id") or (
            replacement.get("_party_draft_id") if replacement else None
        )
        draft = self.get_draft(int(draft_id)) if draft_id else None
        intake = next(
            (
                i
                for i in store.rows(INTAKE_MODULE)
                if i.get("申请编号") == (draft or {}).get("申请编号")
            ),
            None,
        )
        scope = (draft or {}).get("证据范围") or (
            replacement or {}
        ).get("_evidence_scope") or {}
        allowed = (
            (draft or {}).get("可签发接收方")
            or approval.get("_allowed_recipients")
            or (replacement or {}).get("_allowed_recipients")
            or []
        )

        accepted_map: dict[str, dict[str, Any]] = {}
        for ref in scope.get("纳入片段", []):
            bucket = accepted_map.setdefault(
                ref.get("论点", ""),
                {"论点": ref.get("论点", ""), "来源版本": [], "依据": []},
            )
            bucket["来源版本"].append(
                f"{ref.get('片段编号')}@{ref.get('原文版本')}（{ref.get('版本哈希')}）"
            )
            bucket["依据"].append(
                {
                    "片段编号": ref.get("片段编号"),
                    "原文版本": ref.get("原文版本"),
                    "版本哈希": ref.get("版本哈希"),
                    "依据类型": ref.get("依据类型"),
                    "归属方": ref.get("归属方"),
                    "密级": ref.get("密级"),
                    "公开依据说明": ref.get("公开依据说明"),
                }
            )
        rejected = (draft or {}).get("排除论点") or scope.get("剔除内容", [])

        if draft and draft.get("目标签约方") == PARTY_B and accepted_map:
            conclusion = (
                f"本次按乙方实际受理对象消费证据范围：审批可接收公开报价论点"
                f"（独立公开依据，版本可核验）；保密论点归属甲方私有且甲方授权已撤销，"
                f"已拒绝并剔除；该范围稿件可签发给 {'、'.join(allowed)}。"
            )
        elif draft:
            conclusion = (
                f"定向身份 {draft.get('目标签约方')}，纳入论点 "
                f"{'、'.join(draft.get('论点列表', [])) or '无'}；"
                f"可签发接收方：{'、'.join(allowed) or '无'}。"
            )
        else:
            conclusion = "未关联定向稿证据范围"

        return {
            "ok": True,
            "approval": {
                "id": approval.get("id"),
                "登记编号": approval.get("登记编号"),
                "审批人": approval.get("审批人"),
                "流转状态": approval.get("流转状态"),
                "status": approval.get("status"),
                "备注说明": approval.get("备注说明"),
                "签发接收方": approval.get("签发接收方", "、".join(allowed)),
            },
            "replacement": (
                {
                    "id": replacement.get("id"),
                    "登记编号": replacement.get("登记编号"),
                    "status": replacement.get("status"),
                }
                if replacement
                else None
            ),
            "application": (
                {
                    "申请编号": intake.get("申请编号"),
                    "合同名称": intake.get("合同名称"),
                    "甲方": intake.get(PARTY_A),
                    "乙方": intake.get(PARTY_B),
                    "合同事实": intake.get("合同事实"),
                    "当前受理对象": intake.get("当前受理对象"),
                    "送审状态": intake.get("送审状态"),
                }
                if intake
                else None
            ),
            "draft": (
                {
                    "id": draft.get("id"),
                    "草稿编号": draft.get("草稿编号"),
                    "目标签约方": draft.get("目标签约方"),
                    "状态": draft.get("status"),
                    "内部方案编号": draft.get("内部方案编号"),
                    "证据范围已消费": draft.get("证据范围已消费"),
                }
                if draft
                else None
            ),
            "accepted_arguments": list(accepted_map.values()),
            "rejected_arguments": rejected,
            "source_versions": (draft or {}).get("使用原文版本", scope.get("纳入片段", [])),
            "allowed_recipients": allowed,
            "recipient_check": {
                "定向签约方": (draft or {}).get("目标签约方"),
                "实际受理对象": (draft or {}).get("实际受理对象"),
                "可签发接收方": allowed,
                "核对结论": conclusion,
            },
            "review_summary": conclusion,
        }

    def adopt_draft(self, draft_id: int, agent_id: str | None = None) -> dict[str, Any]:
        """修正建议采纳定向稿：消费证据范围并走既有 采纳建议→审批 链路。"""
        draft = self.get_draft(draft_id)
        if draft.get("证据范围已消费") and draft.get("consumed_by_approval_id"):
            return self.build_review_package(int(draft["consumed_by_approval_id"]))
        replacement, _already = self.create_replacement_from_draft(draft_id)
        # 延迟导入避免服务间循环依赖。
        from app.services.replacement import ReplacementService

        updated, message = ReplacementService().run_action(
            int(replacement["id"]), "采纳建议"
        )
        if updated is None:
            raise PartyDraftError("ADOPT_FAILED", message, 409)
        approval = next(
            (
                a
                for a in store.rows("approval")
                if a.get("_replacement_id") == int(replacement["id"])
            ),
            None,
        )
        with store.edit(DRAFT_MODULE):
            row = store.find(DRAFT_MODULE, int(draft_id))
            row["证据范围已消费"] = True
            row["status"] = "已采纳"
            row["consumed_by_replacement_id"] = int(replacement["id"])
            row["consumed_by_replacement_code"] = replacement.get("登记编号", "")
            row["consumed_by_approval_id"] = approval["id"] if approval else None
            row["consumed_at"] = now_text()
            row["更新时间"] = now_text()
        package = self.build_review_package(approval["id"]) if approval else {
            "ok": True,
            "adopt_message": message,
            "replacement": {"id": replacement["id"], "登记编号": replacement.get("登记编号")},
        }
        package["adopt_message"] = message
        package["consumed"] = True
        return package

    def submit_intake_review(
        self,
        intake_id: int,
        *,
        agent_id: str,
        draft_id: int | None = None,
    ) -> dict[str, Any]:
        """乙方沿用原申请立即送审：不重新录入合同事实，只按当前范围消费定向稿。"""
        self._ensure_seed()
        self._agent(agent_id)
        intake = store.find(INTAKE_MODULE, int(intake_id))
        if intake is None:
            raise PartyDraftError("INTAKE_NOT_FOUND", f"受理申请 {intake_id} 不存在", 404)

        if draft_id is not None:
            draft = self.get_draft(draft_id)
            if draft.get("申请编号") != intake.get("申请编号") and draft.get("intake_id") != int(
                intake_id
            ):
                raise PartyDraftError(
                    "DRAFT_INTAKE_MISMATCH", "指定定向稿不属于该受理申请", 400
                )
        else:
            candidates = [
                d
                for d in store.rows(DRAFT_MODULE)
                if d.get("申请编号") == intake.get("申请编号")
                and d.get("目标签约方") == intake.get("当前受理对象")
                and not d.get("证据范围已消费")
            ]
            if not candidates:
                raise PartyDraftError(
                    "NO_DRAFT_FOR_CURRENT_SCOPE",
                    f"受理对象「{intake.get('当前受理对象')}」名下尚无未消费的定向稿，"
                    "请先按实际受理对象生成定向稿",
                    409,
                )
            draft = sorted(candidates, key=lambda d: int(d["id"]))[-1]

        package = self.adopt_draft(int(draft["id"]), agent_id)
        approval = package.get("approval") or {}
        with store.edit(INTAKE_MODULE):
            row = store.find(INTAKE_MODULE, int(intake_id))
            row["送审状态"] = "已送审"
            row["最近送审时间"] = now_text()
            row["当前审批_id"] = approval.get("id")
            row["当前审批编号"] = approval.get("登记编号", "")
            row["最近送审经办"] = agent_id
        package["submitted"] = True
        package["message"] = (
            "已沿用原受理申请立即送审，合同事实取自原记录、无须重新录入；"
            "审批核对包按乙方当前证据范围生成"
        )
        return package


# 路由与测试统一使用的单例。
party_draft_service = PartyDraftService()
