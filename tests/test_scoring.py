from datetime import datetime, timedelta, timezone

from conftest import NOW, comment, load
from first_issue_finder.github import parse_issue
from first_issue_finder.scoring import evaluate


def test_clean_issue_scores_zero(make_issue):
    e = evaluate(make_issue(), merged_prs_30d=10, now=NOW)
    assert e.score == 0
    assert e.reasons == ["no competition signals"]
    assert not e.is_claimed


def test_assignee(make_issue):
    e = evaluate(make_issue(assignees=["bob"]), 10, NOW)
    assert e.score == 100 and e.is_claimed
    assert any("assigned" in r for r in e.reasons)


def test_open_pr_recent_claim_and_comments(make_issue):
    issue = make_issue(open_prs=[200], comments=[comment("Can I work on this?", days_ago=3)], comments_count=5)
    e = evaluate(issue, 10, NOW)
    assert e.score == 50 + 30 + 10
    assert e.is_claimed
    assert "1 open PR linked (#200)" in e.reasons
    assert "1 recent claim comment (latest @u, 3 days ago)" in e.reasons
    assert "5 comments" in e.reasons


def test_stale_claim_weighs_less(make_issue):
    e = evaluate(make_issue(comments=[comment("assign me", days_ago=90)]), 10, NOW)
    assert e.score == 10
    assert not e.is_claimed  # old claims are often abandoned, so the issue stays visible
    assert "1 old claim comment (latest @u, 90 days ago)" in e.reasons


def test_mixed_claims_reason(make_issue):
    claims = [comment("assign me", days_ago=90), comment("Can I take this?", days_ago=2)]
    e = evaluate(make_issue(comments=claims), 10, NOW)
    assert "2 claim comments, 1 in last 30 days (latest @u, 2 days ago)" in e.reasons


def test_comment_points_capped(make_issue):
    assert evaluate(make_issue(comments_count=50), 10, NOW).score == 20


def test_inactive_issue(make_issue):
    e = evaluate(make_issue(updated_at=NOW - timedelta(days=200)), 10, NOW)
    assert e.score == 10
    assert "no activity for 200 days" in e.reasons


def test_dead_repo(make_issue):
    e = evaluate(make_issue(), merged_prs_30d=0, now=NOW)
    assert e.score == 20
    assert "repo merged 0 PRs in last 30 days" in e.reasons


def test_parse_issue_from_api_fixtures():
    item = load("search_issues.json")["items"][1]
    issue = parse_issue(item, load("timeline_102.json"))
    assert issue.number == 102
    assert issue.open_prs == [200]  # closed PR #150 and plain issue #90 ignored
    assert [c.author for c in issue.comments] == ["alice", "helper[bot]"]
    assert issue.comments[0].url == "https://github.com/o/r/issues/102#issuecomment-1"
    assert issue.comments[1].is_bot
    assert issue.created_at == datetime(2026, 10, 1, tzinfo=timezone.utc)

    e = evaluate(issue, 10, NOW)
    assert e.score == 50 + 30 + 6  # bot comment is not a claim
