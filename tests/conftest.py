import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from first_issue_finder.scoring import Comment, IssueData

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 11, 27, tzinfo=timezone.utc)


def load(name: str):
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
def make_issue():
    def _make(**kw) -> IssueData:
        base = dict(
            number=1,
            title="t",
            url="https://github.com/o/r/issues/1",
            created_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
            updated_at=datetime(2026, 11, 20, tzinfo=timezone.utc),
            comments_count=0,
            assignees=[],
            comments=[],
            open_prs=[],
        )
        base.update(kw)
        return IssueData(**base)

    return _make


def comment(body: str, days_ago: int = 1, bot: bool = False) -> Comment:
    from datetime import timedelta

    return Comment(author="bot[bot]" if bot else "u", body=body, created_at=NOW - timedelta(days=days_ago), is_bot=bot)
