"""규정 원본 시험: 문서·검색·한도 계산이 같은 원본에서 나오고 서로 어긋나지 않는지."""

import re

import pytest
from agent_server.policies.categories import CATEGORIES, category_name, check
from agent_server.policies.loader import PolicyFormatError, claim_days, limits, parse, policies
from agent_server.policies.pdf import render_policy
from agent_server.slices.expense.rules import check_limit
from agent_server.slices.policy_qa.clauses import CLAUSES

BY_CITE = {c.cite: c.text for c in CLAUSES}


def test_조_번호는_빠짐없이_차례대로_있다() -> None:
    assert [p.title for p in policies()][:2] == ["경비규정", "출장규정"]
    for policy in policies():
        numbers = [a.number for c in policy.chapters for a in c.articles]
        assert numbers == [f"제{n}조" for n in range(1, len(numbers) + 1)], policy.title
        for article in (a for c in policy.chapters for a in c.articles):
            assert article.paragraphs, f"{policy.title} {article.number}에 내용이 없음"


def test_한도표의_금액과_근거는_조항_글과_같다() -> None:
    for limit in limits().values():
        assert f"{limit.amount // 10_000}만 원" in BY_CITE[limit.cite], limit.key
        assert not limit.exception_cite or limit.exception_cite in BY_CITE
    assert check_limit("taxi", 40_000, late_night=True).within


def test_조항_글이_가리키는_별표는_실제로_있다() -> None:
    for policy in policies():
        if any(re.search("별표 1", c.text) for c in CLAUSES if c.doc == policy.title):
            assert policy.limits


def test_형식이_틀린_조항은_빠뜨리지_않고_멈춘다() -> None:
    head = "# 시험규정\n문서번호: T\n시행일: 2026-01-01\n주관부서: 시험\n## 제1장 총칙\n"
    with pytest.raises(PolicyFormatError, match="항의 형식"):
        parse(head + "### 제1조 (목적)\n① 제목 없는 항")
    with pytest.raises(PolicyFormatError, match="머리말"):
        parse("# 시험규정\n## 제1장 총칙")


def test_PDF는_다시_만들어도_같다() -> None:
    first = render_policy(policies()[0])
    assert first.startswith(b"%PDF") and first == render_policy(policies()[0])


def test_청구_기한도_규정_글에서_읽는다() -> None:
    assert claim_days() == 30 and "30일 안에" in BY_CITE["경비규정 제22조"]


def test_항목과_한도표가_어긋나면_켜지지_않는다() -> None:
    all_of_them, table = list(CATEGORIES.values()), set(limits())
    assert check(all_of_them, table) == CATEGORIES
    with pytest.raises(PolicyFormatError, match="쓰지 않는 한도: gift"):
        check(all_of_them, table | {"gift"})  # 규정에만 넣고 항목을 빠뜨림
    with pytest.raises(PolicyFormatError, match="없는 한도: taxi_night"):
        check(all_of_them, table - {"taxi_night"})  # 규정에서 지웠는데 항목이 아직 씀
    with pytest.raises(PolicyFormatError, match="겹침"):
        check([*all_of_them, all_of_them[0]], table)


def test_모르는_항목은_다른_항목의_한도로_계산하지_않는다() -> None:
    with pytest.raises(KeyError):
        check_limit("gift", 90_000)
    assert category_name("old") == "old"  # 없어진 항목의 옛 청구도 볼 수는 있다
