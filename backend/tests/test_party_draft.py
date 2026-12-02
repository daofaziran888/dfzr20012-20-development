"""签约方定向修订稿 - 场景验收测试。

完整复刻需求场景：
同一经办法务先用甲方权限生成含「保密 + 报价」两个论点的定向稿；
转交时甲方授权撤销、乙方接手同一原申请；乙方无权查看甲方私有保密论点，
但报价论点有独立公开依据；证据范围按实际受理对象重算，旧草稿不得承接受限引文；
修订稿与内部方案各自记录原文版本，内部参考摘录不进外发稿；
同一幂等重试请求在授权变更后不重复放出内容；
修正建议采纳定向稿时消费证据范围，审批包核对可签发接收方与拒绝原因；
原记录仍可由有权法务复核。
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.usefixtures("clean_db")


@pytest.fixture()
def party():
    from app.services.party_draft import PartyDraftService

    return PartyDraftService()


def test_full_party_targeted_draft_handover_scenario(party):
    from app.services.party_draft import PartyDraftError
    from app.store import store

    svc = party

    # ------------------------------------------------------------ 0. 场景种子
    evidence = {f["片段编号"]: f for f in svc.list_evidence(include_internal=True)}
    conf = evidence["EV-A-CONF-001"]
    price = evidence["EV-B-PRICE-001"]
    internal = evidence["EV-I-INTERNAL-001"]
    assert conf["密级"] == "私有" and conf["归属方"] == "甲方"
    assert conf["原文版本"] == "CONF-CLAUSE-v2.1"
    assert price["依据类型"] == "独立公开依据"
    assert "28,000" in price["原文摘录"]
    assert price["原文版本"] == "PUB-PRICE-CATALOG-2026Q3-v3"
    assert internal["internal_only"] is True
    assert "22,000" in internal["原文摘录"]

    intake = svc.list_intakes()[0]
    assert intake["申请编号"] == "PA-2026-0001"
    assert intake["当前受理对象"] == "甲方"
    assert "850,000" in intake["合同事实"]

    grant_a = next(g for g in svc.list_grants() if g["授权编号"] == "GRANT-A-2026-001")
    assert grant_a["状态"] == "有效"
    assert "保密论点" in grant_a["授权范围"]

    # ------------------------------------------- 1. 甲方权限检索授权片段并生成 D1
    search = svc.search_authorized_fragments(
        "agent-zhang", "甲方", argument_keys=["保密论点", "报价论点"]
    )
    search_codes = {f["片段编号"] for f in search}
    assert {"EV-A-CONF-001", "EV-B-PRICE-001"} <= search_codes
    assert "EV-I-INTERNAL-001" not in search_codes  # 内部参考不参与检索生成

    d1_result = svc.generate_draft(
        agent_id="agent-zhang",
        application_code="PA-2026-0001",
        argument_keys=["保密论点", "报价论点"],
    )
    assert d1_result["ok"] is True
    d1 = d1_result["draft"]
    plan1 = d1_result["internal_plan"]

    assert d1["目标签约方"] == "甲方"
    assert d1["论点列表"] == ["保密论点", "报价论点"]
    ref_by_code = {r["片段编号"]: r for r in d1["使用原文版本"]}
    assert ref_by_code["EV-A-CONF-001"]["原文版本"] == "CONF-CLAUSE-v2.1"
    assert ref_by_code["EV-A-CONF-001"]["版本哈希"].startswith("sha256:")
    assert ref_by_code["EV-B-PRICE-001"]["原文版本"] == "PUB-PRICE-CATALOG-2026Q3-v3"
    assert "客户名单" in d1["修订正文"]
    assert "28,000" in d1["修订正文"]
    # 内部参考摘录（谈判底线）不得进入签方修订稿与外发正文
    assert "22,000" not in d1["修订正文"]
    assert "22,000" not in d1["外发正文"]
    # D1 的证据范围把含甲方私有片段的整稿接收方收敛为甲方
    assert d1["可签发接收方"] == ["甲方"]

    # 内部方案记录它自己实际使用的原文版本，并留存内部参考摘录
    plan_versions = {r["片段编号"]: r for r in plan1["使用原文版本"]}
    assert plan_versions["EV-I-INTERNAL-001"]["原文版本"] == "INTERNAL-COST-v1.0"
    assert plan_versions["EV-A-CONF-001"]["版本哈希"] == ref_by_code["EV-A-CONF-001"]["版本哈希"]
    assert any(r["片段编号"] == "EV-I-INTERNAL-001" for r in plan1["内部参考摘录"])
    assert plan1["送审状态"] == "可送审"

    # ------------------------------------------- 2. 授权变更前首次外发（幂等键 K1）
    key1 = "retry-request-0001"
    send1 = svc.dispatch(
        d1["id"],
        receiver="甲方",
        idempotency_key=key1,
        agent_id="agent-zhang",
        acting_party="甲方",
    )
    assert send1["ok"] is True and send1["replayed"] is False
    dispatch1 = send1["dispatch"]
    assert dispatch1["状态"] == "已受理"
    assert dispatch1["放出次数"] == 1
    assert "客户名单" in dispatch1["外发内容快照"]
    assert "28,000" in dispatch1["外发内容快照"]
    assert len(svc.list_dispatches()) == 1

    # ------------------------------------------- 3. 转交：甲方授权撤销，乙方接手
    revoked = svc.revoke_grant(grant_a["id"], reason="转交乙方办理，甲方授权撤销")
    assert revoked["状态"] == "已撤销" and revoked["撤销时间"]
    intake_after = svc.handover_intake(
        intake["id"],
        new_party="乙方",
        agent_id="agent-zhang",
        reason="甲方授权撤销，乙方接手本次办理的范围",
    )
    assert intake_after["当前受理对象"] == "乙方"
    assert intake_after["转交记录"][-1]["转交后受理对象"] == "乙方"

    # ------------------------------------------- 4. 同一重试请求在授权变更后重放
    replay = svc.dispatch(
        d1["id"],
        receiver="甲方",
        idempotency_key=key1,
        agent_id="agent-zhang",
        acting_party="甲方",
    )
    assert replay["ok"] is True and replay["replayed"] is True
    assert replay["dispatch"]["id"] == dispatch1["id"]
    assert replay["dispatch"]["外发内容快照"] == dispatch1["外发内容快照"]
    assert replay["dispatch"]["重试次数"] == 1
    assert len(svc.list_dispatches()) == 1  # 没有用同一重试请求再放出一次

    # ------------------------------------------- 5. 新键借用旧稿外发 → 门禁拒绝
    with pytest.raises(PartyDraftError) as exc_new:
        svc.dispatch(
            d1["id"],
            receiver="甲方",
            idempotency_key="new-key-after-authorization-revoked",
            agent_id="agent-zhang",
            acting_party="甲方",
        )
    assert exc_new.value.code == "AUTHORIZATION_CHANGED"
    assert exc_new.value.status_code == 403
    assert len(svc.list_dispatches()) == 1

    # ------------------------------------------- 6. 显式用旧草稿承接受限引文 → 拒绝
    with pytest.raises(PartyDraftError) as exc_inherit:
        svc.generate_draft(
            agent_id="agent-zhang",
            application_code="PA-2026-0001",
            argument_keys=["保密论点", "报价论点"],
            inherit_quotes_from_draft_id=d1["id"],
        )
    assert exc_inherit.value.code == "INHERIT_RESTRICTED_QUOTE_FORBIDDEN"
    assert exc_inherit.value.status_code == 403
    assert len(svc.list_drafts()) == 1  # 被拒绝的承接没有产生新稿

    # ------------------------------------------- 7. 按实际受理对象（乙方）重算范围 D2
    d2_result = svc.generate_draft(
        agent_id="agent-zhang",
        application_code="PA-2026-0001",
        argument_keys=["保密论点", "报价论点"],
        base_draft_id=d1["id"],  # 只借结构，不继承引文
    )
    assert d2_result["ok"] is True
    d2 = d2_result["draft"]
    plan2 = d2_result["internal_plan"]

    assert d2["目标签约方"] == "乙方"
    assert d2["论点列表"] == ["报价论点"]  # 保密论点被剔除
    assert "28,000" in d2["修订正文"]
    assert "PUB-PRICE-CATALOG-2026Q3-v3" in d2["修订正文"]
    assert "客户名单" not in d2["修订正文"]
    assert [r["片段编号"] for r in d2["使用原文版本"]] == ["EV-B-PRICE-001"]
    price_ref = d2["使用原文版本"][0]
    assert price_ref["版本哈希"] == ref_by_code["EV-B-PRICE-001"]["版本哈希"]

    conf_excluded = next(e for e in d2["排除论点"] if e["论点"] == "保密论点")
    assert conf_excluded["片段编号"] == "EV-A-CONF-001"
    assert conf_excluded["原因码"] in {
        "ATTRIBUTION_OUT_OF_SCOPE",
        "AUTHORIZATION_REVOKED",
    }
    assert "乙方" in conf_excluded["原因"] and "甲方" in conf_excluded["原因"]
    assert any(e["原因码"] == "INTERNAL_REFERENCE_ONLY" for e in d2["排除论点"])
    assert d2["可签发接收方"] == ["甲方", "乙方"]

    # 乙方内部方案不包含甲方私有保密全文，也不挂载甲方内部参考摘录
    assert "客户名单" not in str(plan2)
    assert plan2["内部参考摘录"] == []

    # ------------------------------------------- 8. 乙方视角查看旧稿：保密论点脱敏
    view = svc.view_draft(d1["id"], agent_id="agent-zhang", acting_party="乙方")
    assert view["access"] == "redacted"
    visibility = {v["论点"]: v for v in view["visibility"]}
    assert visibility["保密论点"]["可见"] is False
    assert visibility["报价论点"]["可见"] is True
    assert "客户名单" not in view["draft"]["修订正文"]
    assert [r["片段编号"] for r in view["draft"]["使用原文版本"]] == ["EV-B-PRICE-001"]

    # ------------------------------------------- 9. 原始记录仅有权法务可复核
    with pytest.raises(PartyDraftError) as exc_review:
        svc.review_original(d1["id"], "agent-zhang")
    assert exc_review.value.code == "REVIEW_FORBIDDEN"
    assert exc_review.value.status_code == 403

    review = svc.review_original(d1["id"], "agent-wang")
    assert review["access"] == "full_original"
    original = review["draft"]
    assert original["论点列表"] == ["保密论点", "报价论点"]
    assert "客户名单" in original["修订正文"]
    assert (
        review["internal_plan"]["内部参考摘录"][0]["片段编号"]
        == "EV-I-INTERNAL-001"
    )
    assert original["复核记录"][-1]["复核人姓名"] == "王法务"

    # ------------------------------------------- 10. 乙方用原申请立即送审
    package = svc.submit_intake_review(intake["id"], agent_id="agent-zhang")
    assert package["submitted"] is True
    assert package["application"]["申请编号"] == "PA-2026-0001"
    assert "850,000" in package["application"]["合同事实"]  # 无须重新录入合同事实
    assert package["application"]["当前受理对象"] == "乙方"

    accepted = {a["论点"]: a for a in package["accepted_arguments"]}
    assert set(accepted) == {"报价论点"}
    assert accepted["报价论点"]["依据"][0]["片段编号"] == "EV-B-PRICE-001"
    assert accepted["报价论点"]["依据"][0]["依据类型"] == "独立公开依据"

    rejected = {r["论点"]: r for r in package["rejected_arguments"]}
    assert "保密论点" in rejected
    assert rejected["保密论点"]["原因码"] in {
        "ATTRIBUTION_OUT_OF_SCOPE",
        "AUTHORIZATION_REVOKED",
    }
    assert package["allowed_recipients"] == ["甲方", "乙方"]
    check = package["recipient_check"]
    assert check["可签发接收方"] == ["甲方", "乙方"]
    assert "报价" in package["review_summary"] and "保密" in package["review_summary"]

    approval_id = package["approval"]["id"]
    approval = store.find("approval", approval_id)
    assert approval is not None
    assert approval["_party_draft_id"] == d2["id"]
    assert approval["_allowed_recipients"] == ["甲方", "乙方"]
    assert approval["签发接收方"] == "甲方、乙方"
    replacement = store.find("replacement", approval["_replacement_id"])
    assert replacement["_party_draft_id"] == d2["id"]
    assert replacement["_evidence_scope"]["scope编号"] == d2["证据范围"]["scope编号"]

    d2_consumed = svc.get_draft(d2["id"])
    assert d2_consumed["证据范围已消费"] is True
    assert d2_consumed["status"] == "已采纳"
    assert d2_consumed["consumed_by_approval_id"] == approval_id

    # 证据范围一次性消费：重复采纳不生成第二条审批
    package_again = svc.adopt_draft(d2["id"])
    assert package_again["approval"]["id"] == approval_id
    linked_approvals = [
        a for a in store.rows("approval") if a.get("_replacement_id") == replacement["id"]
    ]
    assert len(linked_approvals) == 1

    # ------------------------------------------- 11. 既有审批→签章链路不受影响
    from app.services.approval import ApprovalService

    approved, msg = ApprovalService().run_action(approval_id, "审批通过")
    assert approved is not None, msg
    linked_stamps = [
        s for s in store.rows("stamp") if s.get("_approval_id") == approval_id
    ]
    assert len(linked_stamps) == 1
    assert linked_stamps[0]["签章类型"] == "合同专用章"

    # ------------------------------------------- 12. 原记录仍由有权法务复核留存
    d1_still = svc.get_draft(d1["id"])
    assert len(d1_still["论点详情"]) == 2
    assert "客户名单" in d1_still["修订正文"]
    review_again = svc.review_original(d1["id"], "agent-wang")
    assert review_again["ok"] is True
    assert len(review_again["draft"]["复核记录"]) == 2


def test_scope_mismatch_requires_handover(party):
    """未转交时不能按乙方身份生成（实际受理对象仍是甲方）。"""
    from app.services.party_draft import PartyDraftError

    with pytest.raises(PartyDraftError) as exc:
        party.generate_draft(
            agent_id="agent-zhang",
            application_code="PA-2026-0001",
            target_party="乙方",
            argument_keys=["报价论点"],
        )
    assert exc.value.code == "ACCEPTANCE_SCOPE_MISMATCH"
    assert len(party.list_drafts()) == 0


def test_submit_review_without_current_draft_rejected(party):
    """当前受理对象名下没有定向稿时，送审给出明确门禁。"""
    from app.services.party_draft import PartyDraftError

    party.revoke_grant(1, reason="甲方授权撤销")
    party.handover_intake(1, new_party="乙方", agent_id="agent-zhang", reason="转交")
    with pytest.raises(PartyDraftError) as exc:
        party.submit_intake_review(1, agent_id="agent-zhang")
    assert exc.value.code == "NO_DRAFT_FOR_CURRENT_SCOPE"


def test_dispatch_requires_idempotency_key(party):
    from app.services.party_draft import PartyDraftError

    result = party.generate_draft(
        agent_id="agent-zhang", argument_keys=["报价论点"]
    )
    draft_id = result["draft"]["id"]
    with pytest.raises(PartyDraftError) as exc:
        party.dispatch(draft_id, receiver="甲方", idempotency_key="  ")
    assert exc.value.code == "IDEMPOTENCY_KEY_REQUIRED"


def test_create_and_revoke_grant_and_intake(party):
    """授权登记/撤销与受理登记的基础接口行为。"""
    grant = party.create_grant(
        {
            "agent_id": "agent-li",
            "授权签约方": "乙方",
            "授权主体名称": "测试乙方有限公司",
            "关联申请编号": "PA-TEST-0002",
            "授权范围": ["报价论点"],
        }
    )
    assert grant["状态"] == "有效"
    revoked = party.revoke_grant(grant["id"], reason="测试撤销")
    assert revoked["状态"] == "已撤销"

    intake = party.create_intake(
        {
            "合同名称": "测试定向稿合同",
            "甲方": "测试甲方有限公司",
            "乙方": "测试乙方有限公司",
            "agent_id": "agent-li",
        }
    )
    assert intake["申请编号"] == f"PA-2026-{intake['id']:04d}"
    assert "测试甲方有限公司" in intake["合同事实"]
    handed = party.handover_intake(
        intake["id"], new_party="乙方", agent_id="agent-li", reason="测试转交"
    )
    assert handed["当前受理对象"] == "乙方"
