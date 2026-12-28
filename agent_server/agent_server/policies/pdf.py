"""규정 원본을 사람이 읽는 PDF로 만든다. 같은 원본이면 바이트까지 같은 PDF가 나온다."""

import os
from datetime import datetime
from pathlib import Path

from fpdf import FPDF
from fpdf.fonts import FontFace

from agent_server.policies.loader import CIRCLED, Policy

FONT = os.environ.get("HTK_PDF_FONT", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf")
COMPANY = "한빛마켓"
INK, GRAY, FILL = (32, 32, 30), (120, 118, 112), (240, 238, 232)


class PolicyPdf(FPDF):
    def __init__(self, policy: Policy) -> None:
        super().__init__(format="A4")
        self._policy = policy
        bold = Path(FONT).with_name("NanumGothicBold.ttf")
        self.add_font("ko", fname=FONT)
        self.add_font("ko", style="B", fname=bold if bold.is_file() else FONT)
        self.set_creation_date(datetime.fromisoformat(f"{policy.effective}T00:00:00+09:00"))
        self.set_title(policy.title)
        self.set_margins(22, 20)
        self.set_auto_page_break(auto=True, margin=22)

    def footer(self) -> None:
        self.set_y(-15)
        self.set_font("ko", size=8)
        self.set_text_color(*GRAY)
        self.cell(0, 6, f"{COMPANY} {self._policy.title} · {self._policy.number}")
        self.set_x(self.l_margin)
        self.cell(0, 6, f"{self.page_no()} / {{nb}}", align="R")

    def line_of(self, text: str, size: float, height: float, style: str = "", x: float = 0) -> None:
        self.set_font("ko", style=style, size=size)
        self.set_text_color(*INK)
        self.set_x(self.l_margin + x)
        self.multi_cell(0, height, text, align="L", new_x="LMARGIN", new_y="NEXT")


def render_policy(policy: Policy) -> bytes:
    pdf = PolicyPdf(policy)
    pdf.add_page()
    pdf.set_font("ko", style="B", size=20)
    pdf.cell(0, 14, policy.title, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    info = [("회사", COMPANY), ("문서번호", policy.number)]
    info += [("시행일", policy.effective), ("주관부서", policy.owner)]
    pdf.set_font("ko", size=9.5)
    pdf.set_draw_color(200, 198, 190)
    pdf.set_fill_color(*FILL)
    width = pdf.epw / 4
    for n, (label, value) in enumerate(info):
        pdf.cell(width * 0.6, 8, label, border=1, fill=True, align="C")
        pdf.cell(width * 1.4, 8, f" {value}", border=1)
        if n % 2:
            pdf.ln(8)
    pdf.ln(2)
    pdf.set_font("ko", size=8)
    pdf.set_text_color(*GRAY)
    note = "포트폴리오용 가상 회사의 규정이며 실제 회사와 관계가 없습니다."
    pdf.cell(0, 6, note, new_x="LMARGIN", new_y="NEXT")
    for chapter in policy.chapters:
        pdf.ln(4)
        pdf.line_of(chapter.title, 13, 9, "B")
        for article in chapter.articles:
            if pdf.will_page_break(24):  # 조 제목만 앞쪽에 남지 않게
                pdf.add_page()
            pdf.ln(1.5)
            pdf.line_of(f"{article.number} ({article.title})", 11, 7, "B")
            for p in article.paragraphs:
                mark = f"{CIRCLED[p.number - 1]} ({p.title}) " if p.number else ""
                pdf.line_of(mark + p.text, 10, 6.2, x=3)
    if policy.limits:
        if pdf.will_page_break(20 + 8 * (len(policy.limits) + 1)):
            pdf.add_page()
        pdf.ln(5)
        pdf.line_of(policy.table_title, 13, 9, "B")
        pdf.set_font("ko", size=9)
        head = FontFace(emphasis="BOLD", fill_color=FILL)
        with pdf.table(headings_style=head, line_height=7, col_widths=(24, 22, 40, 40)) as table:
            table.row(("구분", "한도", "근거 조항", "예외 조항"))
            for limit in policy.limits:
                money = f"{limit.unit} {limit.amount:,}원"
                table.row((limit.label, money, limit.cite, limit.exception_cite or "없음"))
    return bytes(pdf.output())
