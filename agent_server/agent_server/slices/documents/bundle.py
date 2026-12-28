"""일괄 출력: 여러 결재 문서를 목차가 붙은 PDF 하나로, 또는 표(CSV)로."""

import csv
import io
from collections.abc import Callable
from datetime import datetime

from fpdf import FPDF

from agent_server.policies.categories import category_name
from agent_server.slices.documents.render import (
    STATUS_NAMES,
    draw_document,
    new_pdf,
    when,
)
from agent_server.slices.documents.store import DecidedClaim, Document, Scan


def bundle_pdf(
    docs: list[Document],
    title: str,
    made_at: datetime,
    find_scan: Callable[[DecidedClaim], Scan | None] = lambda _claim: None,
) -> bytes:
    """목차의 쪽 번호는 그려 봐야 안다. 여러 쪽짜리가 있으면 밀리므로 맞을 때까지 다시 그린다."""
    scans = [find_scan(d.claim) for d in docs]
    pages = [0] * len(docs)
    while True:
        pdf, actual = _draw(docs, scans, pages, title, made_at)
        if actual == pages:
            return bytes(pdf.output())
        pages = actual


def _draw(
    docs: list[Document], scans: list[Scan | None], pages: list[int], title: str, made_at: datetime
) -> tuple[FPDF, list[int]]:
    pdf = new_pdf(made_at)
    pdf.add_page()
    pdf.set_font("ko", style="B", size=18)
    pdf.cell(0, 12, "결재 문서 합본", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.set_font("ko", size=10)
    total = sum(d.claim.amount for d in docs)
    line = f"{title} · {len(docs)}건 · 합계 {total:,}원 · {when(made_at)} 출력"
    pdf.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(4)
    for page, doc in zip(pages, docs, strict=True):
        c = doc.claim
        category = category_name(c.category)
        words = [doc.doc_no, c.claim_no, c.name(c.user_id), category]
        words += [f"{c.amount:,}원", STATUS_NAMES[c.status]]
        pdf.cell(150, 7, "  ".join(words))
        pdf.cell(0, 7, f"{page}쪽", new_x="LMARGIN", new_y="NEXT", align="R")
    actual = []
    for doc, scan in zip(docs, scans, strict=True):
        actual.append(pdf.page + 1)
        draw_document(pdf, doc.doc_no, doc.claim, scan)
    return pdf, actual


def to_csv(docs: list[Document]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["문서 번호", "청구 번호", "신청자", "부서", "종류", "금액", "결과", "결재 완료", "SHA-256"]
    )
    for d in docs:
        c = d.claim
        decided = when(c.decided_at)
        writer.writerow(
            [
                d.doc_no,
                c.claim_no,
                c.name(c.user_id),
                c.dept,
                category_name(c.category),
                c.amount,
                STATUS_NAMES[c.status],
                decided,
                d.sha256,
            ]
        )
    return "\ufeff" + out.getvalue()  # 맨 앞의 BOM: 엑셀이 한글을 깨뜨리지 않고 UTF-8로 읽는다
