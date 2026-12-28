"""결재 문서 PDF 만들기. 확정된 값만 서식에 채운다 — LLM은 쓰지 않는다(L0).

같은 청구로 다시 만들면 바이트까지 똑같은 PDF가 나오도록, 만든 날짜를 결재 시각으로 고정한다.
"""

import os
from datetime import datetime

from fpdf import FPDF

from agent_server.slices.documents.store import KST, DecidedClaim

FONT = os.environ.get("HTK_PDF_FONT", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf")
CATEGORY_NAMES = {"meal": "식대", "taxi": "택시비", "lodging": "숙박비"}
STATUS_NAMES = {"approved": "승인", "rejected": "반려"}
ACTION_NAMES = {
    "submit": "청구",
    "approve": "팀장 결재",
    "final_approve": "재무 승인",
    "reject": "반려",
    "ask_fix": "보완 요청",
    "answer_fix": "보완 제출",
}


def new_pdf(created: datetime) -> FPDF:
    pdf = FPDF(format="A4")
    pdf.add_font("ko", fname=FONT)  # 한글이 나오려면 한글 글꼴을 넣어야 한다
    pdf.set_creation_date(created)  # 같은 내용 → 같은 바이트 → 같은 지문(SHA-256)
    pdf.set_auto_page_break(auto=True, margin=15)
    return pdf


def draw_document(pdf: FPDF, doc_no: str, claim: DecidedClaim) -> None:
    """문서 한 장을 그린다. 합본(bundle.py)도 이 함수를 그대로 쓴다."""
    pdf.add_page()
    pdf.set_font("ko", size=18)
    pdf.cell(0, 12, "경비 청구 결재 문서", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.set_font("ko", size=10)
    pdf.cell(
        0,
        6,
        f"문서 번호 {doc_no} · 우리회사 (연습용 문서)",
        new_x="LMARGIN",
        new_y="NEXT",
        align="C",
    )
    pdf.ln(4)
    rows = [
        ("청구 번호", claim.claim_no),
        ("신청자", f"{claim.user_id} ({claim.dept})"),
        ("종류", CATEGORY_NAMES.get(claim.category, claim.category)),
        ("금액", f"{claim.amount:,}원"),
        ("한도 초과 예외", "예" if claim.exception else "아니오"),
        ("사유", claim.reason or "-"),
        ("결재 결과", STATUS_NAMES.get(claim.status, claim.status)),
        ("결재 완료", claim.decided_at.astimezone(KST).strftime("%Y-%m-%d %H:%M (KST)")),
    ]
    pdf.set_font("ko", size=11)
    for label, value in rows:
        pdf.cell(40, 8, label, border=1)
        pdf.cell(0, 8, value, border=1, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)
    pdf.set_font("ko", size=12)
    pdf.cell(0, 8, "결재 이력", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("ko", size=10)
    for line in claim.history:
        when = line.at.astimezone(KST).strftime("%Y-%m-%d %H:%M")
        action = ACTION_NAMES.get(line.action, line.action)
        note = f" — {line.comment}" if line.comment else ""
        text = (
            f"{when}  {action}  {line.actor}  ({line.from_status or '-'} → {line.to_status}){note}"
        )
        pdf.cell(0, 7, text, new_x="LMARGIN", new_y="NEXT")


def render_document(doc_no: str, claim: DecidedClaim) -> bytes:
    pdf = new_pdf(claim.decided_at)
    draw_document(pdf, doc_no, claim)
    return bytes(pdf.output())
