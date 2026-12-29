"""조직도: 누가 누구의 청구를 결재하는지 직원 정보로 정한다 (위임전결규정 제4조).

직원 정보의 원본은 인증 서버에 있다. 여기에는 이름이나 아이디를 적지 않는다.
"""

from typing import Protocol

from shared.auth_api import UserSummary

from agent_server.core.harness.registry import ToolError


class PeopleError(ToolError):
    """직원 정보를 가져오지 못했거나, 결재할 사람이 없음."""


class People(Protocol):
    def all(self) -> list[UserSummary]: ...  # 지금 일하는 직원. 못 가져오면 PeopleError


# 시험·평가용 직원. 인증 서버의 연습용 계정과 같다
SAMPLE_PEOPLE = [
    UserSummary(username="kim", display_name="김민준", role="employee", dept="영업팀"),
    UserSummary(username="lee", display_name="이서연", role="team_lead", dept="영업팀"),
    UserSummary(username="park", display_name="박지호", role="finance", dept="재무팀"),
    UserSummary(username="choi", display_name="최유나", role="admin", dept="경영지원팀"),
]


class FixedPeople:
    def __init__(self, people: list[UserSummary] | None = None) -> None:
        self._people = SAMPLE_PEOPLE if people is None else people

    def all(self) -> list[UserSummary]:
        return self._people


class Org:
    def __init__(self, people: People) -> None:
        self._people = people

    def find(self, user_id: str) -> UserSummary | None:
        return next((p for p in self._people.all() if p.username == user_id), None)

    def name(self, user_id: str) -> str:
        found = self.find(user_id)
        return found.display_name if found else user_id

    def is_finance(self, user_id: str) -> bool:
        found = self.find(user_id)
        return found is not None and found.role == "finance"

    def final_reviewer(self, user_id: str) -> UserSummary:
        """마지막에 심사하는 사람. 재무 심사자 본인의 청구는 경영지원팀장(관리자)이 한다."""
        role = "admin" if self.is_finance(user_id) else "finance"
        found = next((p for p in self._people.all() if p.role == role), None)
        if found is None:
            raise PeopleError("마지막 심사를 맡을 직원이 없습니다. 관리자에게 알려 주세요")
        return found

    def team_lead(self, user_id: str, dept: str) -> UserSummary | None:
        """먼저 결재할 팀장. 팀장이 없는 부서이거나 팀장 본인이면 None (바로 마지막 심사로)."""
        leads = [p for p in self._people.all() if p.role == "team_lead" and p.dept == dept]
        if any(p.username == user_id for p in leads):
            return None
        return leads[0] if leads else None

    def approvers(self, user_id: str, dept: str, exception: bool) -> list[tuple[str, str]]:
        """이 청구를 차례로 결재할 (직책이나 부서, 이름). 화면에 미리 보여 준다."""
        lead = self.team_lead(user_id, dept)
        steps = [("팀장", lead.display_name)] if lead else []
        if lead is None or exception:
            last = self.final_reviewer(user_id)
            steps.append((last.dept, last.display_name))
        return steps


SAMPLE_ORG = Org(FixedPeople())  # 시험·평가, 열쇠 없이 켤 때
