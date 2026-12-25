import json
from datetime import date
from pathlib import Path

import httpx
import pytest
from agent_server.slices.expense.reader_openai import OpenAIReceiptReader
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


def test_OpenAI_판독기는_그림을_보내고_JSON을_검사한다(tmp_path: Path) -> None:
    (tmp_path / "r-1124.jpg").write_bytes(b"\xff\xd8fake-jpeg")
    answer = {
        "date": "2026-11-24",
        "merchant": "한식당 가온",
        "items": [{"name": "정식", "amount": 45000}],
        "total": 45000,
    }

    def fake(request: httpx.Request) -> httpx.Response:
        content = json.loads(request.content)["input"][0]["content"]
        assert content[1]["image_url"].startswith("data:image/jpeg;base64,")
        message = {
            "type": "message",
            "content": [{"type": "output_text", "text": json.dumps(answer)}],
        }
        return httpx.Response(200, json={"output": [message]})

    http = httpx.Client(transport=httpx.MockTransport(fake))
    reader = OpenAIReceiptReader(http, "sk-test", "gpt-test", tmp_path)
    assert reader.read("r-1124").total == 45000
    with pytest.raises(ReceiptError, match="찾을 수 없습니다"):
        reader.read("r-none")


def test_OpenAI가_형식이_틀린_값을_주면_받아들이지_않는다(tmp_path: Path) -> None:
    (tmp_path / "r-1.jpg").write_bytes(b"x")
    bad = {
        "output": [
            {"type": "message", "content": [{"type": "output_text", "text": '{"total": -5}'}]}
        ]
    }
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=bad)))
    with pytest.raises(ReceiptError, match="형식"):
        OpenAIReceiptReader(http, "sk-test", "gpt-test", tmp_path).read("r-1")
