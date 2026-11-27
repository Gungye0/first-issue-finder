import json
import time

import httpx
import pytest
from rich.console import Console
from typer.testing import CliRunner

from conftest import NOW, comment, load
from first_issue_finder import cli
from first_issue_finder.github import GitHubClient, RateLimitError
from first_issue_finder.scoring import evaluate

runner = CliRunner()


def fake_github(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/search/issues":
        if "is:pr" in request.url.params["q"]:
            return httpx.Response(200, json={"total_count": 12, "items": []})
        return httpx.Response(200, json=load("search_issues.json"))
    if path.endswith("/timeline"):
        return httpx.Response(200, json=load(f"timeline_{path.split('/')[-2]}.json"))
    return httpx.Response(404, json={"message": "Not Found"})


@pytest.fixture
def use_transport(monkeypatch):
    def _use(handler):
        monkeypatch.setattr(cli, "GitHubClient", lambda token: GitHubClient(token, transport=httpx.MockTransport(handler)))

    return _use


def test_table_contains_columns(make_issue):
    e = evaluate(make_issue(number=42, title="Fix the thing", open_prs=[7]), 10, NOW)
    console = Console(record=True, width=250)
    console.print(cli.build_table([e]))
    text = console.export_text()
    for expected in ["#42", "Fix the thing", "50", "1 open PR linked (#7)", "https://github.com/o/r/issues/1"]:
        assert expected in text


def test_json_output_hides_claimed_and_sorts(use_transport, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    use_transport(fake_github)
    result = runner.invoke(cli.app, ["find", "o/r", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert [d["number"] for d in data] == [101, 103]
    assert set(data[0]) >= {"number", "title", "score", "reasons", "url"}
    assert "GITHUB_TOKEN" in result.stderr  # no-token warning


def test_include_claimed(use_transport):
    use_transport(fake_github)
    result = runner.invoke(cli.app, ["find", "o/r", "--json", "--include-claimed", "--limit", "5"])
    data = json.loads(result.stdout)
    assert [d["number"] for d in data] == [101, 103, 102]
    claim = data[2]["claim_comments"][0]
    assert claim["author"] == "alice"
    assert claim["url"] == "https://github.com/o/r/issues/102#issuecomment-1"
    assert data[2]["open_prs"] == [200]


def test_summary_mentions_hidden(use_transport):
    use_transport(fake_github)
    result = runner.invoke(cli.app, ["find", "o/r"])
    assert "Checked 3 issues, 1 hidden as claimed" in result.stderr
    assert "12 PRs merged in last 30 days" in result.stderr


def test_rate_limit_mid_run_keeps_partial_results(use_transport):
    def handler(request):
        if request.url.path.endswith("/103/timeline"):
            return httpx.Response(429, headers={"retry-after": "120"})
        return fake_github(request)

    use_transport(handler)
    result = runner.invoke(cli.app, ["find", "o/r", "--json"])
    assert result.exit_code == 2
    assert [d["number"] for d in json.loads(result.stdout)] == [101]
    assert "partial" in result.stderr and "try again in 2 min" in result.stderr


def test_secondary_limit_waits_and_retries(monkeypatch):
    slept, calls = [], []
    monkeypatch.setattr("first_issue_finder.github.time.sleep", slept.append)

    def handler(request):
        calls.append(1)
        if len(calls) == 1:  # what GitHub really sends: 403, quota left, no retry-after
            return httpx.Response(403, headers={"x-ratelimit-remaining": "24"},
                                  json={"message": "You have exceeded a secondary rate limit."})
        return httpx.Response(200, json=[])

    assert GitHubClient(transport=httpx.MockTransport(handler)).timeline("o/r", 1) == []
    assert slept == [60] and len(calls) == 2


def test_secondary_limit_gives_up_after_one_retry(monkeypatch):
    monkeypatch.setattr("first_issue_finder.github.time.sleep", lambda s: None)
    blocked = httpx.Response(403, json={"message": "You have exceeded a secondary rate limit."})
    client = GitHubClient(transport=httpx.MockTransport(lambda r: blocked))
    with pytest.raises(RateLimitError, match="secondary"):
        client.timeline("o/r", 1)


def test_search_follows_pagination():
    pages = []

    def handler(request):
        page = int(request.url.params.get("page", "1"))
        pages.append(page)
        items = [{"number": page * 100 + i} for i in range(2)]
        headers = {"link": '<https://api.github.com/search/issues?page=2>; rel="next"'} if page == 1 else {}
        return httpx.Response(200, json={"items": items}, headers=headers)

    client = GitHubClient(transport=httpx.MockTransport(handler))
    assert len(client.search_issues("o/r", "x", max_results=3)) == 3
    assert pages == [1, 2]
    pages.clear()
    assert len(client.search_issues("o/r", "x", max_results=2)) == 2
    assert pages == [1]  # no extra request once enough results


def test_token_never_printed(use_transport, monkeypatch):
    seen = []

    def handler(request):
        seen.append(request.headers.get("authorization"))
        return fake_github(request)

    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret123")
    use_transport(handler)
    result = runner.invoke(cli.app, ["find", "o/r"])
    assert result.exit_code == 0, result.output
    assert seen[0] == "Bearer ghp_secret123"
    assert "ghp_secret123" not in result.output


def test_rate_limit_message(use_transport):
    reset = int(time.time()) + 600
    use_transport(lambda r: httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)}))
    result = runner.invoke(cli.app, ["find", "o/r"])
    assert result.exit_code == 2
    assert "try again in 10 min" in result.output


@pytest.mark.parametrize("token, expected", [("t", "100"), (None, "3")])
def test_candidate_count_depends_on_token(use_transport, monkeypatch, token, expected):
    seen = []

    def handler(request):
        if "is:pr" not in request.url.params.get("q", ""):
            seen.append(request.url.params.get("per_page"))
        return fake_github(request)

    if token:
        monkeypatch.setenv("GITHUB_TOKEN", token)
    else:
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    use_transport(handler)
    runner.invoke(cli.app, ["find", "o/r", "--limit", "1"])
    assert seen[0] == expected  # with a token the ranking must not depend on --limit


def test_no_issues_hints_at_label(use_transport):
    use_transport(lambda r: httpx.Response(200, json={"total_count": 0, "items": []}))
    result = runner.invoke(cli.app, ["find", "o/r", "--label", "good-first-issue"])
    assert result.exit_code == 0
    assert 'No open issues labeled "good-first-issue"' in result.stderr
    assert "--label" in result.stderr


def test_bad_repo_argument():
    result = runner.invoke(cli.app, ["find", "not-a-repo"])
    assert result.exit_code != 0
    assert "OWNER/REPO" in result.output


def test_label_with_quote_rejected():
    result = runner.invoke(cli.app, ["find", "o/r", "--label", 'bad" repo:x/y'])
    assert result.exit_code != 0
    assert "quote" in result.output


def test_repo_not_found(use_transport):
    use_transport(lambda r: httpx.Response(422, json={"message": "Validation Failed"}))
    result = runner.invoke(cli.app, ["find", "o/missing"])
    assert result.exit_code == 1
    assert "422" in result.stderr
