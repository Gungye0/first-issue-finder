from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone

import httpx
import typer
from rich.console import Console
from rich.table import Table

from .github import GitHubClient, RateLimitError, parse_issue
from .scoring import DEFAULT_CLAIM_PATTERNS, Evaluation, _plural, evaluate

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def main() -> None:
    """Find good first issues on GitHub that nobody is working on yet (read-only)."""


def build_table(evals: list[Evaluation]) -> Table:
    table = Table(show_lines=True)
    table.add_column("#", justify="right", no_wrap=True)
    table.add_column("Title", ratio=3)
    table.add_column("Score", justify="right")
    table.add_column("Why", ratio=3)
    table.add_column("URL", overflow="fold", ratio=2)
    for e in evals:
        i = e.issue
        table.add_row(f"#{i.number}", i.title, str(e.score), "\n".join(e.reasons), i.url)
    return table


def to_dict(e: Evaluation) -> dict:
    i = e.issue
    return {
        "number": i.number,
        "title": i.title,
        "url": i.url,
        "score": e.score,
        "reasons": e.reasons,
        "assignees": i.assignees,
        "open_prs": i.open_prs,
        "claim_comments": [
            {"author": c.author, "created_at": c.created_at.isoformat(), "url": c.url} for c in e.claims
        ],
        "recent_claims": e.recent_claims,
        "comments": i.comments_count,
        "created_at": i.created_at.isoformat(),
        "updated_at": i.updated_at.isoformat(),
    }


@app.command()
def find(
    repo: str = typer.Argument(..., help="Repository as OWNER/REPO"),
    label: str = typer.Option("good first issue", help="Issue label to search"),
    limit: int = typer.Option(10, min=1, max=300, help="Number of issues to show"),
    json_out: bool = typer.Option(False, "--json", help="Print JSON instead of a table"),
    include_claimed: bool = typer.Option(
        False, help="Also show issues with an open PR mention or a claim comment in the last 30 days"
    ),
    min_age_days: int = typer.Option(0, min=0, help="Only issues created at least N days ago"),
    claim_keyword: list[str] = typer.Option([], help="Extra regex for 'I'm working on it' comments (repeatable)"),
) -> None:
    """Rank open good-first-issues by competition (lower score = safer to start).

    Exit codes: 0 ok, 1 API/network error, 2 rate limited (partial results may still be printed).
    """
    err = Console(stderr=True, soft_wrap=True)  # let the terminal wrap; keeps piped logs on one line
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise typer.BadParameter("expected OWNER/REPO, e.g. apache/airflow", param_hint="REPO")
    if '"' in label:  # would break out of label:"..." in the search query
        raise typer.BadParameter("label must not contain a double quote", param_hint="--label")
    patterns = DEFAULT_CLAIM_PATTERNS + claim_keyword
    try:
        re.compile("|".join(patterns))
    except re.error as e:
        raise typer.BadParameter(f"invalid regex: {e}", param_hint="--claim-keyword")

    token = os.environ.get("GITHUB_TOKEN") or None
    # With a token, rank a fixed pool so "top N" doesn't change with --limit. Without one,
    # 60 requests/hour only allows a few extra candidates beyond the ones claimed issues use up.
    candidates = max(limit * 3, 100) if token else limit * 3
    if not token:
        err.print(
            "[yellow]warning: GITHUB_TOKEN not set; GitHub allows only 60 requests/hour without it "
            f"(this run needs up to {candidates + 2}).[/]"
        )

    now = datetime.now(timezone.utc)
    client = GitHubClient(token)
    evals: list[Evaluation] = []
    limited: RateLimitError | None = None
    try:
        with err.status("Searching issues...") as status:
            created_before = (now - timedelta(days=min_age_days)).date() if min_age_days else None
            items = client.search_issues(repo, label, created_before, max_results=candidates)
            merged = client.merged_pr_count(repo, (now - timedelta(days=30)).date())
            for n, item in enumerate(items, 1):
                status.update(f"Checking #{item['number']} ({n}/{len(items)})...")
                timeline = client.timeline(repo, item["number"])
                evals.append(evaluate(parse_issue(item, timeline), merged, now, patterns))
    except RateLimitError as e:
        limited = e
    except httpx.HTTPStatusError as e:
        try:
            msg = e.response.json().get("message", "")
        except ValueError:
            msg = ""
        err.print(f"[red]GitHub API error {e.response.status_code}: {msg}[/]")
        raise typer.Exit(1)
    except httpx.HTTPError as e:
        err.print(f"[red]Network error: {type(e).__name__}[/]")
        raise typer.Exit(1)
    finally:
        client.close()

    hint = "" if token else " Setting GITHUB_TOKEN raises the limit to 5000/hour."
    if limited and not evals:
        err.print(f"[red]{limited}{hint}[/]")
        raise typer.Exit(2)

    shown = evals if include_claimed else [e for e in evals if not e.is_claimed]
    hidden = len(evals) - len(shown)
    shown = sorted(shown, key=lambda e: (e.score, -e.issue.number))[:limit]

    if json_out:
        typer.echo(json.dumps([to_dict(e) for e in shown], ensure_ascii=False, indent=2))
    elif shown:
        Console().print(build_table(shown))
    elif not evals and not limited:
        err.print(
            f'No open issues labeled "{label}" without an assignee or linked PR. '
            "Labels differ between repos (e.g. good-first-issue, E-easy); set the right one with --label."
        )
    else:
        err.print("No matching issues found.")

    more = " (use --include-claimed to show them)" if hidden else ""
    err.print(
        f"Checked {_plural(len(evals), 'issue')}, {hidden} hidden as claimed{more}. "
        f"{_plural(merged, 'PR')} merged in last 30 days."
    )
    if limited:
        err.print(f"[yellow]{limited}{hint} Showing partial results: checked {len(evals)} of {len(items)} issues.[/]")
        raise typer.Exit(2)
