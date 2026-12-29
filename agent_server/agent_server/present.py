"""도구 결과를 화면용 카드와 문장으로 바꾼다.

숫자와 상태는 LLM의 글이 아니라 도구 결과에서만 온다.
"""

from collections.abc import Callable
from typing import Any

from shared.agent_api import ActionResult, Card, CardRow, ClaimOut, PendingOut

from agent_server.core.agent.loop import ToolUse, TurnResult
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.runner import HarnessResult
from agent_server.policies.categories import CATEGORIES
from agent_server.slices.approval.org import Org
from agent_server.slices.expense.rules import check_limit

DECIDE = {"approve_claim": "승인", "reject_claim": "반려", "ask_fix": "보완 요청"}
LIMIT_KEYS = ("category", "amount", "people", "nights", "city", "late_night")


def won(amount: int) -> str:
    return f"{amount:,}원"


def claim_out(c: dict[str, Any], org: Org) -> ClaimOut:
    d = c["details"]
    kind = CATEGORIES.get(c["category"])
    title = kind.title if kind else c["category"]
    if kind and kind.counts == "nights" and d.get("city"):
        title = f"{d['city']} {title}"
    approvers = [title for title, _ in org.approvers(c["user_id"], c["dept"], c["exception"])]
    steps = ["제출", *approvers, "완료"]
    at = {"submitted": 1, "finance_review": len(steps) - 2, "approved": len(steps) - 1}
    limit = ""
    if d:
        over = f", {won(d['over_by'])} 초과" if d["over_by"] else ""
        limit = f"한도 {won(d['limit'])}{over}"
    return ClaimOut(
        claim_no=c["claim_no"],
        user_id=c["user_id"],
        user_name=org.name(c["user_id"]),
        title=title,
        amount=c["amount"],
        exception=c["exception"],
        reason=c["reason"],
        status=c["status"],
        status_name=c["status_name"],
        version=c["version"],
        merchant=d.get("merchant", ""),
        receipt_date=d.get("receipt_date", ""),
        limit_text=limit,
        advice=c.get("advice", ""),
        advice_reasons=c.get("advice_reasons", []),
        cites=c.get("advice_cites", []),
        steps=steps,
        step=at.get(c["status"], 0),
        doc_no="DOC-" + c["claim_no"][3:] if c["status"] in ("approved", "rejected") else "",
        fix_request=c.get("fix_request", ""),
    )


def cards_of(turn: TurnResult, org: Org) -> list[Card]:
    done = {u.tool: u for u in turn.uses if u.result.output}  # 같은 도구는 마지막 결과
    cards = []
    if receipt := done.get("read_receipt"):
        cards.append(_receipt_card(receipt.result.output, done.get("check_policy")))
    if (policy := done.get("check_policy")) and not policy.result.output["within"]:
        cards.append(_over_card(policy))
    for tool, title in (("get_my_claims", "내 청구"), ("get_team_claims", "결재함")):
        deciding = turn.pending is not None and turn.pending.tool in DECIDE
        if (listed := done.get(tool)) and not deciding:
            claims = [claim_out(c, org) for c in listed.result.output["claims"]]
            cards.append(Card(title=title, note=f"{len(claims)}건", claims=claims))
    return cards


def _receipt_card(r: dict[str, Any], policy: ToolUse | None) -> Card:
    checked = r["verification"]
    same = {"pass": ("일치", "ok"), "fail": ("말한 금액과 다름", "bad"), "skip": ("", "")}
    badge, tone = same[checked["user_match"]]
    if checked["sum_check"] == "fail":
        badge, tone = "항목 합계가 다름", "bad"
    rows = [
        CardRow(
            label="날짜",
            value=r["date"],
            badge="미래 날짜"
            if checked["format"] == "fail"
            else ("청구 기한 지남" if r["deadline"] else ""),
            tone="bad",
        ),
        CardRow(label="가맹점", value=r["merchant"]),
        CardRow.model_validate(
            {"label": "금액", "value": won(r["total"]), "badge": badge, "tone": tone}
        ),
    ]
    cites = []
    if policy is not None and policy.result.output["within"]:
        out, args = policy.result.output, policy.args
        people = args.get("people", 1)
        per_person = CATEGORIES[args["category"]].counts == "people"
        value = (
            f"{won(args['amount'] // people)} ({people}명)" if per_person else won(args["amount"])
        )
        text = f"{value} — 한도 {out['basis']}"
        label = "1인당" if per_person else "한도"
        rows.append(CardRow(label=label, value=text, badge="규정 충족", tone="ok"))
        cites = [out["cite"]]
    return Card(title="영수증 인식 결과", note="청구 내용과 대조", rows=rows, cites=cites)


def _over_card(policy: ToolUse) -> Card:
    out = policy.result.output
    can_ask = bool(out["exception_cite"])
    rows = [
        CardRow(label="청구 금액", value=won(policy.args["amount"])),
        CardRow(
            label="규정 한도",
            value=f"{won(out['limit'])} — {won(out['over_by'])} 초과",
            badge="한도 초과",
            tone="bad",
        ),
        CardRow(
            label="예외 조항",
            value="불가피한 사유가 있으면 재무팀 승인으로 지급 가능" if can_ask else "없음",
        ),
    ]
    return Card(
        title="규정 점검 결과",
        note="한도 초과 · 예외 승인 가능" if can_ask else "한도 초과 · 예외 규정 없음",
        tone="warn",
        rows=rows,
        cites=[c for c in (out["cite"], out["exception_cite"]) if c],
    )


def cites_of(turn: TurnResult) -> list[str]:
    """규정을 찾아 답했다면, 찾은 조항 중 답에 실제로 나온 것만 근거로 보여 준다."""
    found = [
        str(c["cite"])
        for u in turn.uses
        if u.tool == "search_policy"
        for c in u.result.output.get("citations", [])
    ]
    return [c for c in dict.fromkeys(found) if c in turn.reply or c.split(" ", 1)[1] in turn.reply]


def pending_of(turn: TurnResult, ctx: CallContext, org: Org) -> tuple[str, PendingOut | None]:
    """(할 말, 확인 카드). 사람이 버튼을 누르기 전에 무엇이 실행되는지 모두 보여 준다."""
    p = turn.pending
    if p is None:
        return turn.reply, None
    labels, text, rows = ("확인하고 실행", "취소"), "아래 내용으로 실행할까요?", _plain(p.args)
    if p.tool in ("submit_claim", "request_exception"):
        exception = p.tool == "request_exception"
        seen = turn.uses[-1].result.output if turn.uses else {}
        text, rows = _claim_text(exception), _claim_rows(p.args, ctx, exception, org)
        if seen:
            rows.insert(
                0, CardRow(label="영수증", value=f"{seen['receipt_date']} · {seen['merchant']}")
            )
        if late := seen.get("deadline"):
            text = (
                "청구 기한이 지난 영수증이에요. 올릴 수는 있지만 반려될 수 있어요. 그래도 올릴까요?"
            )
            rows.append(CardRow(label="청구 기한", value=late, badge="기한 지남", tone="bad"))
        labels = ("예외 승인 요청" if exception else "제출", "취소")
    elif p.tool in DECIDE:
        word = DECIDE[p.tool]
        text = f"결정은 담당자가 직접 해요. 이 청구를 {word}할까요?"
        text = text.replace("요청할까요", "할까요") if p.tool == "ask_fix" else text
        rows, labels = _decide_rows(p.args, turn, org), (word, "취소")
    elif p.tool == "answer_fix":
        text, labels = "보완 내용을 붙여 다시 올릴까요?", ("다시 제출", "취소")
        rows = [
            CardRow(label="청구 번호", value=p.args["claim_no"]),
            CardRow(label="보완 내용", value=p.args["comment"]),
        ]
    return text, PendingOut(
        action_id=p.action_id,
        tool=p.tool,
        args=p.args,
        decision=p.decision,
        rows=rows,
        confirm_label=labels[0],
        cancel_label=labels[1],
    )


def _claim_text(exception: bool) -> str:
    if exception:
        return "한도를 넘어서 예외 승인 요청으로 올려요. 사유가 하신 말씀과 같은지 확인해 주세요."
    return "규정 안의 건이에요. 아래 내용으로 청구서를 제출할까요?"


def _claim_rows(args: dict[str, Any], ctx: CallContext, exception: bool, org: Org) -> list[CardRow]:
    kind = CATEGORIES[args["category"]]
    limit = check_limit(**{k: args[k] for k in LIMIT_KEYS if k in args})
    rows = [
        CardRow(label="항목", value=kind.name),
        CardRow(label="금액", value=won(args["amount"])),
    ]
    if kind.counts == "people":
        rows.append(CardRow(label="참석", value=f"{args.get('people', 1)}명"))
    if kind.counts == "nights":
        place = args.get("city") or "그 밖의 지역"
        rows.append(CardRow(label="숙박", value=f"{place} {args.get('nights', 1)}박"))
    over = f" — {won(limit.over_by)} 초과" if limit.over_by else ""
    rows.append(CardRow(label="한도", value=f"{won(limit.limit)}{over} ({limit.cite})"))
    if exception:
        rows.append(CardRow(label="사유", value=args["reason"], badge="확인 필요", tone="warn"))
    steps = org.approvers(ctx.user_id, ctx.dept, exception)
    rows.append(CardRow(label="결재", value=" → ".join(" ".join(step) for step in steps)))
    return rows


def _decide_rows(args: dict[str, Any], turn: TurnResult, org: Org) -> list[CardRow]:
    rows = [CardRow(label="청구 번호", value=args["claim_no"])]
    seen = [c for u in turn.uses for c in u.result.output.get("claims", [])]
    if claim := next((claim_out(c, org) for c in seen if c["claim_no"] == args["claim_no"]), None):
        rows += [
            CardRow(label="신청자", value=claim.user_name),
            CardRow(label="내용", value=f"{claim.title} · {won(claim.amount)}"),
            CardRow(label="검토 의견", value=f"{claim.advice}: {' / '.join(claim.advice_reasons)}"),
        ]
    if args.get("comment"):
        rows.append(CardRow(label="의견", value=args["comment"]))
    return rows


def _plain(args: dict[str, Any]) -> list[CardRow]:
    names = {"to": "받는 사람", "text": "내용"}
    return [CardRow(label=names.get(k, k), value=str(v)) for k, v in args.items()]


def _submitted(out: dict[str, Any]) -> str:
    if not out.get("created", True):
        return f"이미 청구한 영수증이에요. 청구 번호 {out['claim_no']} · {out['status_name']}"
    return (
        f"제출했어요. 청구 번호 {out['claim_no']} · {out['status_name']}. "
        "결재가 끝나면 메신저 알림으로 알려 드릴게요."
    )


SAY: dict[str, Callable[[dict[str, Any]], str]] = {
    "submitted": _submitted,
    "done": lambda out: f"처리했어요. {out['claim_no']} · {out['status_name']}",
}


def action_result(result: HarnessResult) -> ActionResult:
    out = result.output
    message = f"실행하지 못했어요. {result.reason}".strip() if result.reason else "실행했어요."
    for key, say in SAY.items():
        if out.get(key) is True:
            message = say(out)
        elif out.get(key) is False:
            why = ", ".join(out.get("problems") or [out.get("problem", "")])
            message = f"처리하지 못했어요. {why}"
    return ActionResult(decision=result.decision, reason=result.reason, output=out, message=message)
