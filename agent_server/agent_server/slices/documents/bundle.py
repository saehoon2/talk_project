"""일괄 출력: 여러 결재 문서를 목차가 붙은 PDF 하나로, 또는 표(CSV)로."""

import csv
import io
from datetime import datetime

from agent_server.slices.documents.render import (
    CATEGORY_NAMES,
    STATUS_NAMES,
    draw_document,
    new_pdf,
)
from agent_server.slices.documents.store import KST, Document


def bundle_pdf(docs: list[Document], title: str, made_at: datetime) -> bytes:
    pdf = new_pdf(made_at)
    pdf.add_page()  # 1쪽: 목차. 문서 하나가 한 쪽이므로 n번째 문서는 n+1쪽
    pdf.set_font("ko", size=18)
    pdf.cell(0, 12, "결재 문서 합본", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.set_font("ko", size=10)
    made = made_at.astimezone(KST).strftime("%Y-%m-%d %H:%M")
    pdf.cell(
        0, 6, f"{title} · {len(docs)}건 · {made} 출력", new_x="LMARGIN", new_y="NEXT", align="C"
    )
    pdf.ln(4)
    for page, doc in enumerate(docs, start=2):
        c = doc.claim
        line = (
            f"{doc.doc_no}  {c.claim_no}  {c.user_id}  {CATEGORY_NAMES.get(c.category, c.category)}"
            f"  {c.amount:,}원  {STATUS_NAMES.get(c.status, c.status)}"
        )
        pdf.cell(150, 7, line)
        pdf.cell(0, 7, f"{page}쪽", new_x="LMARGIN", new_y="NEXT", align="R")
    for doc in docs:
        draw_document(pdf, doc.doc_no, doc.claim)
    return bytes(pdf.output())


def to_csv(docs: list[Document]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["문서 번호", "청구 번호", "신청자", "부서", "종류", "금액", "결과", "결재 완료", "SHA-256"]
    )
    for d in docs:
        c = d.claim
        decided = c.decided_at.astimezone(KST).strftime("%Y-%m-%d %H:%M")
        writer.writerow(
            [
                d.doc_no,
                c.claim_no,
                c.user_id,
                c.dept,
                c.category,
                c.amount,
                c.status,
                decided,
                d.sha256,
            ]
        )
    return "\ufeff" + out.getvalue()  # 맨 앞의 BOM: 엑셀이 한글을 깨뜨리지 않고 UTF-8로 읽는다
