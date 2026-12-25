from datetime import date

import pytest
from agent_server.slices.expense.receipt import (
    ReceiptData,
    ReceiptError,
    ReceiptItem,
    SampleReceiptReader,
    verify,
)
from agent_server.slices.expense.rules import check_limit

TODAY = date(2026, 11, 26)


def receipt(total: int, items: list[int], day: date = date(2026, 11, 24)) -> ReceiptData:
    parts = [ReceiptItem(name="항목", amount=a) for a in items]
    return ReceiptData(date=day, merchant="가게", items=parts, total=total)


def test_모두_맞으면_계속_진행() -> None:
    result = verify(receipt(180_000, [45_000] * 4), 180_000, TODAY)
    assert (result.sum_check, result.user_match, result.format, result.action) == (
        "pass",
        "pass",
        "pass",
        "continue",
    )


@pytest.mark.parametrize(
    ("data", "said", "failed"),
    [
        (receipt(27_200, [22_000, 5_200]), 22_000, "user_match"),  # 말한 금액과 다름 (S4)
        (receipt(100_000, [40_000, 40_000]), None, "sum_check"),  # 항목 합 ≠ 합계
        (receipt(10_000, [10_000], date(2026, 12, 25)), None, "format"),  # 미래 날짜
    ],
)
def test_하나라도_틀리면_사람에게_묻는다(data: ReceiptData, said: int | None, failed: str) -> None:
    result = verify(data, said, TODAY)
    assert getattr(result, failed) == "fail"
    assert result.action == "ask_user"


def test_연습용_판독기와_없는_영수증() -> None:
    assert SampleReceiptReader().read("r-taxi").total == 27_200
    with pytest.raises(ReceiptError):
        SampleReceiptReader().read("r-none")


def test_한도는_코드가_계산한다() -> None:
    meal = check_limit("meal", 180_000, people=4)
    assert (meal.limit, meal.within, meal.cite) == (200_000, True, "경비규정 제12조 1항")
    hotel = check_limit("lodging", 210_000, nights=1, city="부산")
    assert (hotel.limit, hotel.over_by, hotel.exception_cite) == (
        150_000,
        60_000,
        "출장규정 제7조 4항",
    )
    assert check_limit("lodging", 130_000, city="강릉").limit == 120_000  # 광역시가 아님
    assert check_limit("taxi", 35_000, late_night=True).within is True
