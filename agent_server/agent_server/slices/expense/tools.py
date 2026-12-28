"""경비 슬라이스의 도구. 영수증 읽기·한도 확인(L0) → 제출·예외 요청(L2, 본인 확인) → 내 청구(L0).

청구를 저장하고 결재에 올리는 일은 ClaimDesk(약속)에 맡긴다. 실제 창구는 결재 슬라이스이고,
둘은 서로 import하지 않는다 — 조립 지점(main.py)이 연결한다.
"""

from datetime import date
from typing import Annotated, Any, Literal, Protocol

from pydantic import AfterValidator, BaseModel, Field
from shared.claims import Role

from agent_server.core.harness.context import CallContext
from agent_server.core.harness.levels import Level
from agent_server.core.harness.registry import ToolRegistry, ToolSpec
from agent_server.policies.categories import CATEGORIES, known
from agent_server.policies.loader import claim_days
from agent_server.slices.expense.reason import said_by_user
from agent_server.slices.expense.receipt import ReceiptReader, verify
from agent_server.slices.expense.rules import check_limit
from agent_server.slices.expense.uploads import MAX_BYTES

STAFF: frozenset[Role] = frozenset({"employee", "team_lead", "finance", "admin"})


class ClaimDesk(Protocol):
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
    ) -> dict[str, Any]: ...

    def my_claims(self, user_id: str) -> list[dict[str, Any]]: ...

    def used_by_other(self, receipt_id: str, user_id: str) -> bool: ...


class ReceiptInput(BaseModel):
    receipt_id: str = Field(pattern=r"^r-[a-z0-9]{1,20}$", description="영수증 번호 (예: r-1124)")
    amount: int | None = Field(default=None, gt=0, description="사용자가 말한 금액(원)")


CategoryKey = Annotated[
    str,
    AfterValidator(known),
    Field(
        description="·".join(f"{c.key}({c.name})" for c in CATEGORIES.values()),
        json_schema_extra={"enum": list(CATEGORIES)},  # LLM에게 고를 수 있는 값을 알려 준다
    ),
]


class UploadInput(BaseModel):
    """올린 파일의 정보만 받는다. 파일 내용은 감사 로그에 남기지 않는다."""

    receipt_id: str = Field(pattern=r"^r-[a-z0-9]{1,20}$")
    kind: Literal["jpg", "png", "pdf"]
    size: int = Field(gt=0, le=MAX_BYTES)


class LimitInput(BaseModel):
    category: CategoryKey
    amount: int = Field(gt=0)
    people: int = Field(default=1, ge=1, le=50)
    nights: int = Field(default=1, ge=1, le=30)
    city: str = Field(default="", max_length=20)
    late_night: bool = False


class ClaimInput(LimitInput):
    receipt_id: str = Field(pattern=r"^r-[a-z0-9]{1,20}$")


class ExceptionInput(ClaimInput):
    reason: str = Field(
        min_length=5,
        max_length=300,
        description="사용자가 말한 이유를 그 말 그대로 옮긴다. 다듬거나 보태지 않는다",
    )


class NoInput(BaseModel):
    pass


def check_policy(args: LimitInput, _ctx: CallContext) -> dict[str, Any]:
    result = check_limit(
        args.category, args.amount, args.people, args.nights, args.city, args.late_night
    )
    return {
        "limit": result.limit,
        "within": result.within,
        "over_by": result.over_by,
        "basis": result.basis,
        "cite": result.cite,
        "exception_cite": result.exception_cite,
        "exception_allowed": bool(result.exception_cite),
    }


def deadline(days: int) -> str:
    """청구 기한이 지났으면 알려 줄 말, 아니면 빈 글."""
    if days <= claim_days():
        return ""
    return f"지출한 지 {days}일 지나 청구 기한({claim_days()}일)을 넘김 (경비규정 제22조)"


def register(
    registry: ToolRegistry, reader: ReceiptReader, desk: ClaimDesk, today: date | None = None
) -> None:
    def upload_receipt(args: UploadInput, _ctx: CallContext) -> dict[str, Any]:
        return {"receipt_id": args.receipt_id}  # 저장은 판정을 받은 창구가 한다

    def read_receipt(args: ReceiptInput, ctx: CallContext) -> dict[str, Any]:
        data = reader.read(args.receipt_id, ctx.user_id)
        checked = verify(data, args.amount, today or date.today())
        return {
            "receipt_id": args.receipt_id,
            "date": data.date.isoformat(),
            "merchant": data.merchant,
            "total": data.total,
            "deadline": deadline(((today or date.today()) - data.date).days),
            "verification": {
                "sum_check": checked.sum_check,
                "user_match": checked.user_match,
                "format": checked.format,
                "action": checked.action,
            },
        }

    def details(args: ClaimInput, ctx: CallContext) -> dict[str, Any]:
        """결재자가 볼 자료. LLM이 넘긴 값이 아니라 영수증과 규정에서 다시 계산한다."""
        data = reader.read(args.receipt_id, ctx.user_id)
        return {
            **check_policy(args, ctx),
            "people": args.people,
            "nights": args.nights,
            "city": args.city,
            "merchant": data.merchant,
            "receipt_date": data.date.isoformat(),
            "days": (days := ((today or date.today()) - data.date).days),
            "deadline": deadline(days),
        }

    def problems(args: ClaimInput, ctx: CallContext) -> list[str]:
        """제출 직전에 서버가 다시 검사한다. LLM이 앞 단계를 건너뛰어도 여기서 막힌다."""
        data = reader.read(args.receipt_id, ctx.user_id)
        checked = verify(data, args.amount, today or date.today())
        found = [] if checked.action == "continue" else [f"영수증 합계({data.total:,}원)와 다름"]
        if desk.used_by_other(args.receipt_id, ctx.user_id):
            found.append("다른 직원이 이미 청구에 쓴 영수증 (경비규정 제5조 3항)")
        return found

    def submit_problems(args: ClaimInput, ctx: CallContext) -> list[str]:
        found = problems(args, ctx)
        limit = check_policy(args, ctx)
        if not limit["within"]:
            over = f"한도 {limit['limit']:,}원 초과 — {limit['over_by']:,}원 넘음({limit['cite']})"
            can_ask = "사유가 있으면 예외 요청(request_exception)으로"
            found.append(f"{over}. {can_ask if limit['exception_cite'] else '예외 규정 없음'}")
        return found

    def exception_problems(args: ExceptionInput, ctx: CallContext) -> list[str]:
        found = problems(args, ctx)
        if ctx.actor == "ai" and ctx.said and not said_by_user(args.reason, ctx.said):
            found.append(
                "한도를 넘긴 이유가 확인되지 않음 — 이유를 말하지 않았으면 왜 넘었는지 물어보고, "
                "이미 말했으면 그 문장을 그대로 옮겨 다시 부르기"
            )
        limit = check_policy(args, ctx)
        if limit["within"]:
            found.append("한도 안의 금액 — 일반 제출(submit_claim)로")
        elif not limit["exception_cite"]:
            found.append(
                f"한도 {limit['limit']:,}원 초과 — {limit['over_by']:,}원 넘음({limit['cite']}). "
                "이 종류는 예외 규정 없음"
            )
        return found

    def submit_claim(args: ClaimInput, ctx: CallContext) -> dict[str, Any]:
        if found := submit_problems(args, ctx):
            return {"submitted": False, "problems": found}
        return desk.submit(
            user_id=ctx.user_id,
            dept=ctx.dept,
            category=args.category,
            amount=args.amount,
            receipt_id=args.receipt_id,
            exception=False,
            reason="",
            details=details(args, ctx),
        )

    def request_exception(args: ExceptionInput, ctx: CallContext) -> dict[str, Any]:
        if found := exception_problems(args, ctx):
            return {"submitted": False, "problems": found}
        return desk.submit(
            user_id=ctx.user_id,
            dept=ctx.dept,
            category=args.category,
            amount=args.amount,
            receipt_id=args.receipt_id,
            exception=True,
            reason=args.reason,
            details=details(args, ctx),
        )

    def get_my_claims(_args: NoInput, ctx: CallContext) -> dict[str, Any]:
        return {"claims": desk.my_claims(ctx.user_id)}  # 언제나 토큰의 본인 것만

    tools = [
        ToolSpec(
            "read_receipt",
            Level.L0,
            STAFF,
            ReceiptInput,
            read_receipt,
            "영수증 읽기·검산. 청구 전에 먼저 부른다. "
            "user_match가 fail이면 영수증 금액(total)을 알리고 어느 금액이 맞는지 묻는다. "
            "deadline에 글이 있으면 그대로 알린다",
        ),
        ToolSpec(
            "check_policy",
            Level.L0,
            STAFF,
            LimitInput,
            check_policy,
            "경비 한도 확인. 청구하기 전이나 금액이 괜찮은지 답하기 전에 부른다",
        ),
        ToolSpec(
            "submit_claim",
            Level.L2,
            STAFF,
            ClaimInput,
            submit_claim,
            "경비 청구 제출. 영수증과 금액이 같고 한도 안일 때만. 한 지출을 나눠서 제출할 수 없다",
            submit_problems,
            details,
        ),
        ToolSpec(
            "request_exception",
            Level.L2,
            STAFF,
            ExceptionInput,
            request_exception,
            "한도 초과 예외 승인 요청. 사용자가 사유를 직접 말했을 때만. 없으면 사유부터 묻는다",
            exception_problems,
            details,
        ),
        ToolSpec(
            "upload_receipt",
            Level.L0,
            STAFF,
            UploadInput,
            upload_receipt,
            "영수증 올리기 (화면 버튼 전용)",
            for_llm=False,
        ),
        ToolSpec("get_my_claims", Level.L0, STAFF, NoInput, get_my_claims, "내 청구 목록"),
    ]
    for spec in tools:
        registry.register(spec)
