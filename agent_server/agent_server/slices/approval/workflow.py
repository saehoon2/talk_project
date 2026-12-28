"""결재 흐름: 청구 접수 → 팀장 결재 → (예외 건만) 재무 심사 → 승인 완료 / 반려.

누가 어느 단계에서 무엇을 할 수 있는지는 이 표(코드)가 정한다. AI는 이 흐름을 건너뛸 수 없다.
"""

import contextlib
from collections.abc import Callable
from typing import Any, Literal

from agent_server.core.harness.registry import ToolError
from agent_server.core.notify import Notifier, NotifyError
from agent_server.slices.approval.advice import advise
from agent_server.slices.approval.store import (
    STATUS_NAMES,
    Claim,
    ClaimStore,
    DuplicateReceiptError,
    HistoryEntry,
    Status,
)

NAMES = {"kim": "김민준", "lee": "이서연", "park": "박지호", "choi": "최유나"}  # 우리회사 직원
TEAM_LEADS = {"영업팀": "lee"}  # 우리회사 조직도 (부서 → 팀장). 실제로는 인사 정보에서 가져온다
FINANCE_REVIEWER = "park"
BACKUP_REVIEWER = "choi"  # 경영지원팀장. 재무 심사자 본인의 청구를 대신 결재한다
FINAL: tuple[Status, ...] = ("approved", "rejected")  # 결재가 끝난 상태

# 결재가 끝났을 때 부를 함수 (v1.1 결재 문서화). 이 슬라이스는 그 함수가 무엇을 하는지 모른다
OnFinal = Callable[[Claim, list[HistoryEntry]], None]
Decision = Literal["approve", "reject", "ask_fix"]


class ApprovalError(ToolError):
    """이 단계에서 이 사람이 할 수 없는 결재 (역할·소속·단계가 맞지 않음)."""


def name(user_id: str) -> str:
    return NAMES.get(user_id, user_id)


def final_reviewer(user_id: str) -> str:
    """이 사람의 청구를 마지막에 심사하는 사람. 자기 청구는 자기가 결재할 수 없다."""
    return BACKUP_REVIEWER if user_id == FINANCE_REVIEWER else FINANCE_REVIEWER


def first_step(user_id: str, dept: str) -> tuple[str, Status]:
    """처음 결재할 사람과 그때의 상태 (위임전결규정 제4조 3항).

    팀장이 없는 부서이거나 팀장 본인이면 팀장 단계를 건너뛰고 바로 마지막 심사로 간다.
    """
    lead = TEAM_LEADS.get(dept)
    if lead is None or lead == user_id:
        return final_reviewer(user_id), "finance_review"
    return lead, "submitted"


def route(user_id: str, dept: str, exception: bool) -> list[str]:
    """이 청구를 누가 차례로 결재하는지 (화면에 미리 보여 준다)."""
    approver, first = first_step(user_id, dept)
    last = final_reviewer(user_id)
    final = f"{'경영지원팀' if last == BACKUP_REVIEWER else '재무팀'} {name(last)}"
    if first == "finance_review":
        return [final]
    return [f"팀장 {name(approver)}", *([final] if exception else [])]


def state_of(claim: Claim) -> str:
    if claim.status == "finance_review" and claim.user_id == FINANCE_REVIEWER:
        return "경영지원팀 심사 대기"
    return STATUS_NAMES[claim.status]


def summary(claim: Claim) -> dict[str, Any]:
    return {
        "claim_no": claim.claim_no,
        "user_id": claim.user_id,
        "dept": claim.dept,
        "category": claim.category,
        "amount": claim.amount,
        "exception": claim.exception,
        "reason": claim.reason,
        "status": claim.status,
        "status_name": state_of(claim),
        "version": claim.version,
        "receipt_id": claim.receipt_id,
        "details": claim.details,
    }


class ApprovalService:
    def __init__(
        self, store: ClaimStore, notifier: Notifier, on_final: OnFinal | None = None
    ) -> None:
        self._store = store
        self._notifier = notifier
        self._on_final = on_final

    # ── 경비 슬라이스가 쓰는 창구 (ClaimDesk 약속) ─────────────
    def submit(
        self,
        *,
        user_id: str,
        dept: str,
        category: str,
        amount: int,
        receipt_id: str,
        exception: bool,
        reason: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        existing = self._store.find_by_receipt(user_id, receipt_id)
        if existing is not None:  # 같은 영수증을 다시 제출 = 처음 것을 그대로 (멱등)
            return {"submitted": True, "created": False, **summary(existing)}
        approver, first = first_step(user_id, dept)
        try:
            claim = self._store.add(
                Claim(
                    "",
                    user_id,
                    dept,
                    category,
                    amount,
                    receipt_id,
                    exception,
                    reason,
                    first,
                    details=details or {},
                )
            )
        except DuplicateReceiptError:  # 거의 동시에 두 번 눌렀다: 먼저 저장된 것을 돌려준다
            first_one = self._store.find_by_receipt(user_id, receipt_id)
            if first_one is None:
                raise
            return {"submitted": True, "created": False, **summary(first_one)}
        kind = "예외 승인 요청" if exception else "경비 청구"
        self._notify(
            approver, f"{name(user_id)}님이 {kind} {claim.claim_no}({amount:,}원)을 올렸어요."
        )
        return {"submitted": True, "created": True, "approver": approver, **summary(claim)}

    def my_claims(self, user_id: str) -> list[dict[str, Any]]:
        return [self._mine(c) for c in self._store.list_where(user_id=user_id)]

    def used_by_other(self, receipt_id: str, user_id: str) -> bool:
        """영수증 번호는 파일 내용으로 만들므로, 같은 파일이면 누가 올려도 번호가 같다."""
        return any(
            c.receipt_id == receipt_id and c.user_id != user_id and c.status != "rejected"
            for c in self._store.list_where()
        )

    def _mine(self, claim: Claim) -> dict[str, Any]:
        asked = ""
        if claim.status == "needs_fix":
            history = self._store.history(claim.claim_no)
            asked = next(h.comment for h in reversed(history) if h.action == "ask_fix")
        return {**summary(claim), "fix_request": asked}

    # ── 결재 슬라이스의 도구가 쓰는 창구 ───────────────────────
    def inbox(self, role: str, dept: str) -> list[dict[str, Any]]:
        if role == "team_lead":
            found = [c for c in self._store.list_where(statuses=("submitted",)) if c.dept == dept]
        elif role == "finance":
            found = [c for c in self._final_waiting() if c.user_id != FINANCE_REVIEWER]
        elif role == "admin":
            found = [c for c in self._final_waiting() if c.user_id == FINANCE_REVIEWER]
        else:
            found = []
        return [self._reviewed(c) for c in found]

    def _final_waiting(self) -> list[Claim]:
        return self._store.list_where(statuses=("finance_review",))

    def _reviewed(self, claim: Claim) -> dict[str, Any]:
        advice = advise(claim, self._store.list_where())
        return {
            **summary(claim),
            "advice": advice.verdict,
            "advice_reasons": advice.reasons,
            "advice_cites": advice.cites,
        }

    def decide(
        self,
        claim_no: str,
        version: int,
        decision: Decision,
        *,
        actor: str,
        role: str,
        dept: str,
        comment: str = "",
    ) -> dict[str, Any]:
        claim = self._store.get(claim_no)
        if claim is None:
            raise ApprovalError(f"없는 청구입니다: {claim_no}")
        if claim.user_id == actor:
            raise ApprovalError("자기가 올린 청구는 직접 결재할 수 없습니다 (위임전결규정 제5조)")
        if claim.status == "submitted":
            if role != "team_lead" or claim.dept != dept:
                raise ApprovalError("팀장 결재는 같은 부서 팀장만 할 수 있습니다")
            approved: Status = "finance_review" if claim.exception else "approved"
            action = "approve"
        elif claim.status == "finance_review":
            wanted = "admin" if claim.user_id == FINANCE_REVIEWER else "finance"
            if role != wanted:
                who = "경영지원팀장" if wanted == "admin" else "재무팀"
                raise ApprovalError(f"이 청구의 마지막 심사는 {who}만 할 수 있습니다")
            approved, action = "approved", "final_approve"
        elif claim.status == "needs_fix":
            raise ApprovalError("신청자의 보완을 기다리는 청구입니다")
        else:
            raise ApprovalError(f"이미 결재가 끝난 청구입니다 ({STATUS_NAMES[claim.status]})")
        if decision == "reject":
            approved, action = "rejected", "reject"
        elif decision == "ask_fix":
            approved, action = "needs_fix", "ask_fix"
        entry = HistoryEntry(claim_no, action, actor, claim.status, approved, comment)
        # 버전이 다르면 ConflictError
        changed = self._store.change_status(claim_no, version, approved, entry)
        self._announce(changed, comment)
        if changed.status in FINAL and self._on_final is not None:
            self._on_final(changed, self._store.history(claim_no))
        return summary(changed)

    def receipt_of(self, claim_no: str, *, user_id: str, role: str, dept: str) -> dict[str, str]:
        """영수증 원본을 볼 수 있는 사람인지 확인하고, 누구의 어떤 영수증인지 알려 준다."""
        claim = self._store.get(claim_no)
        allowed = claim is not None and (
            claim.user_id == user_id
            or role in ("finance", "admin")
            or (role == "team_lead" and claim.dept == dept)
        )
        if claim is None or not allowed:  # 있는 번호인지도 알려 주지 않는다
            raise ApprovalError("볼 수 없는 영수증입니다")
        return {"receipt_id": claim.receipt_id, "user_id": claim.user_id}

    def answer_fix(self, claim_no: str, *, user_id: str, comment: str) -> dict[str, Any]:
        """보완 요청에 답하고 다시 올린다. 결재는 처음(팀장)부터 다시 받는다."""
        claim = self._store.get(claim_no)
        if claim is None or claim.user_id != user_id:
            raise ApprovalError(f"내 청구가 아닙니다: {claim_no}")
        if claim.status != "needs_fix":
            raise ApprovalError("보완 요청을 받은 청구가 아닙니다")
        approver, first = first_step(user_id, claim.dept)
        entry = HistoryEntry(claim_no, "answer_fix", user_id, claim.status, first, comment)
        changed = self._store.change_status(claim_no, claim.version, first, entry)
        text = f"{name(user_id)}님이 {claim_no}을(를) 보완해 다시 올렸어요: {comment}"
        self._notify(approver, text)
        return summary(changed)

    def history(self, claim_no: str) -> list[HistoryEntry]:
        return self._store.history(claim_no)

    def _announce(self, claim: Claim, comment: str) -> None:
        state = state_of(claim)
        note = f" — {comment}" if comment else ""
        self._notify(
            claim.user_id, f"경비 청구 {claim.claim_no}({claim.amount:,}원): {state}{note}"
        )
        if claim.status == "finance_review":
            self._notify(
                final_reviewer(claim.user_id),
                f"예외 승인 요청 {claim.claim_no}이(가) 재무 심사를 기다려요.",
            )

    def _notify(self, to: str, body: str) -> None:
        with contextlib.suppress(NotifyError):  # 알림이 실패해도 결재 결과는 그대로 남는다
            self._notifier.notify(to, body)
