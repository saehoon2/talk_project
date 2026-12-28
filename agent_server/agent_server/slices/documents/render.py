"""결재 문서(경비 지출 결의서) PDF. 확정된 값만 서식에 채운다 — LLM은 쓰지 않는다(L0).

같은 청구로 다시 만들면 바이트까지 똑같은 PDF가 나오도록, 만든 날짜를 결재 시각으로 고정한다.
"""

import io
import os
from datetime import datetime
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import TableCellFillMode
from fpdf.fonts import FontFace
from PIL import Image

from agent_server.policies.categories import CATEGORIES, category_name
from agent_server.slices.documents.store import KST, DecidedClaim, HistoryLine, Scan

FONT = os.environ.get("HTK_PDF_FONT", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf")
STATUS_NAMES = {"approved": "승인", "rejected": "반려"}
STEP_NAMES = {
    "": "-",
    "submitted": "팀장 결재 대기",
    "finance_review": "재무 심사 대기",
    "needs_fix": "보완 요청",
    "approved": "승인 완료",
    "rejected": "반려",
}
ACTION_NAMES = {
    "submit": "청구",
    "approve": "팀장 승인",
    "final_approve": "최종 승인",
    "reject": "반려",
    "ask_fix": "보완 요청",
    "answer_fix": "보완 제출",
}
FILL, LINE, GRAY = (240, 238, 232), (190, 188, 180), (110, 108, 102)
SCAN_PIXELS = 900  # 영수증 그림의 긴 쪽. 원본은 보관함에 있고 문서에는 줄여서 넣는다


def new_pdf(created: datetime) -> FPDF:
    pdf = FPDF(format="A4")
    pdf.add_font("ko", fname=FONT)  # 한글이 나오려면 한글 글꼴을 넣어야 한다
    bold = Path(FONT).with_name("NanumGothicBold.ttf")
    pdf.add_font("ko", style="B", fname=bold if bold.is_file() else FONT)
    pdf.set_creation_date(created)  # 같은 내용 → 같은 바이트 → 같은 지문(SHA-256)
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_draw_color(*LINE)
    return pdf


def when(at: datetime) -> str:
    return at.astimezone(KST).strftime("%Y-%m-%d %H:%M")


def _heading(pdf: FPDF, text: str) -> None:
    pdf.ln(4)
    pdf.set_font("ko", style="B", size=11)
    pdf.cell(0, 8, text, new_x="LMARGIN", new_y="NEXT")


def _stamps(pdf: FPDF, claim: DecidedClaim) -> None:
    """오른쪽 위 결재란: 누가 언제 눌렀는지. 보완 뒤 다시 결재했다면 마지막 것."""
    last: dict[str, HistoryLine] = {}
    for line in claim.history:
        if line.action in ("submit", "approve", "final_approve", "reject"):
            last["신청" if line.action == "submit" else ACTION_NAMES[line.action]] = line
    width = 30
    left, top = pdf.w - pdf.r_margin - width * len(last), pdf.get_y()
    for n, (title, line) in enumerate(last.items()):
        x = left + width * n
        pdf.set_fill_color(*FILL)
        pdf.set_font("ko", size=8)
        pdf.set_xy(x, top)
        pdf.cell(width, 6, title, border=1, align="C", fill=True)
        pdf.set_xy(x, top + 6)
        pdf.set_font("ko", style="B", size=11)
        pdf.cell(width, 9, claim.name(line.actor), border="LR", align="C")
        pdf.set_xy(x, top + 15)
        pdf.set_font("ko", size=7)
        pdf.cell(width, 5, when(line.at), border="LRB", align="C")
    pdf.set_xy(pdf.l_margin, top + 22)


def _pairs(pdf: FPDF, rows: list[tuple[str, str]], width: float, x: float) -> None:
    margin = pdf.l_margin
    pdf.set_left_margin(x)
    pdf.set_x(x)
    pdf.set_font("ko", size=9.5)
    with pdf.table(
        width=width,
        col_widths=(28, width - 28),
        line_height=6.5,
        align="LEFT",
        first_row_as_headings=False,
        cell_fill_mode=TableCellFillMode.NONE,
    ) as table:
        for label, value in rows:
            row = table.row()
            row.cell(label, style=FontFace(fill_color=FILL))
            row.cell(value or "-")
    pdf.set_left_margin(margin)


def _application(claim: DecidedClaim) -> list[tuple[str, str]]:
    d = claim.details
    rows = [
        ("청구 번호", claim.claim_no),
        ("신청자", f"{claim.name(claim.user_id)} ({claim.dept})"),
        ("항목", category_name(claim.category)),
        ("금액", f"{claim.amount:,}원"),
    ]
    if d:
        rows.append(("사용일 · 가맹점", f"{d['receipt_date']} · {d['merchant']}"))
        kind = CATEGORIES.get(claim.category)
        if kind and kind.counts == "people":
            each = claim.amount // d["people"]
            rows.append(("참석 인원", f"{d['people']}명 (1인당 {each:,}원)"))
        if kind and kind.counts == "nights":
            rows.append(("숙박", f"{d['city'] or '그 밖의 지역'} {d['nights']}박"))
    if claim.reason:
        rows.append(("예외 사유", claim.reason))
    rows.append(("결재 결과", f"{STATUS_NAMES[claim.status]} · {when(claim.decided_at)}"))
    return rows


def _checks(claim: DecidedClaim) -> list[tuple[str, str]]:
    d = claim.details
    if not d:
        return [("규정 점검", "이 청구에는 점검 자료가 없습니다")]
    over = f"{d['over_by']:,}원 초과" if d["over_by"] else "한도 이내"
    rows = [
        ("영수증 대조", "청구 금액과 영수증 합계 일치"),
        ("한도", f"{d['limit']:,}원 ({d['basis']}) · {over}"),
        ("근거 조항", ", ".join(c for c in (d["cite"], d["exception_cite"]) if c)),
        ("청구 시점", f"지출 {d['days']}일 뒤 청구"),
    ]
    return rows


def _scan(pdf: FPDF, scan: Scan | None, width: float, height: float) -> None:
    left, top = pdf.l_margin, pdf.get_y()
    pdf.rect(left, top, width, height)
    if scan is not None and scan.media_type.startswith("image/"):
        image = Image.open(io.BytesIO(scan.content)).convert("RGB")
        image.thumbnail((SCAN_PIXELS, SCAN_PIXELS))
        pdf.image(image, left + 2, top + 2, width - 4, height - 4, keep_aspect_ratio=True)
        return
    text = "PDF 영수증은\n보관함에 있습니다" if scan is not None else "영수증 그림 없음"
    pdf.set_font("ko", size=8.5)
    pdf.set_text_color(*GRAY)
    pdf.set_xy(left, top + height / 2 - 6)
    pdf.multi_cell(width, 5, text, align="C")
    pdf.set_text_color(0)
    pdf.set_xy(left, top)


def draw_document(pdf: FPDF, doc_no: str, claim: DecidedClaim, scan: Scan | None = None) -> None:
    """문서 한 건을 그린다. 합본(bundle.py)도 이 함수를 그대로 쓴다."""
    pdf.add_page()
    pdf.set_font("ko", size=9)
    pdf.set_text_color(*GRAY)
    pdf.cell(0, 5, "우리회사 (연습용 문서)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    top = pdf.get_y()
    pdf.set_font("ko", style="B", size=19)
    pdf.cell(90, 12, "경비 지출 결의서", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("ko", size=10)
    pdf.cell(90, 6, f"문서 번호 {doc_no}")
    pdf.set_xy(pdf.l_margin, top)
    _stamps(pdf, claim)

    _heading(pdf, "신청 내용")
    _pairs(pdf, _application(claim), pdf.epw, pdf.l_margin)

    _heading(pdf, "증빙과 규정 점검")
    left, top, wide, high = pdf.l_margin, pdf.get_y(), 58.0, 66.0
    _scan(pdf, scan, wide, high)
    pdf.set_xy(left, top)
    _pairs(pdf, _checks(claim), pdf.epw - wide - 5, left + wide + 5)
    pdf.set_xy(left, max(pdf.get_y(), top + high))

    _heading(pdf, "결재 이력")
    pdf.set_font("ko", size=9)
    with pdf.table(
        col_widths=(32, 24, 24, 62, 48),
        line_height=6,
        headings_style=FontFace(emphasis="BOLD", fill_color=FILL),
    ) as table:
        table.row(("일시", "단계", "처리자", "상태", "의견"))
        for h in claim.history:
            moved = f"{STEP_NAMES.get(h.from_status, h.from_status)} → {STEP_NAMES[h.to_status]}"
            step = ACTION_NAMES.get(h.action, h.action)
            table.row((when(h.at), step, claim.name(h.actor), moved, h.comment or "-"))
    pdf.ln(3)
    pdf.set_font("ko", size=8)
    pdf.set_text_color(*GRAY)
    note = "결재가 끝날 때 확정된 값으로 자동으로 만든 문서입니다. 결정은 위 결재자가 했습니다."
    pdf.cell(0, 5, note, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)


def render_document(doc_no: str, claim: DecidedClaim, scan: Scan | None = None) -> bytes:
    pdf = new_pdf(claim.decided_at)
    draw_document(pdf, doc_no, claim, scan)
    return bytes(pdf.output())
