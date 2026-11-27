"""Read-only GitHub REST client. Only GET requests are ever sent."""

from __future__ import annotations

import math
import time
from datetime import date, datetime

import httpx

from .scoring import Comment, IssueData

API = "https://api.github.com"


class RateLimitError(Exception):
    def __init__(self, wait_seconds: int, secondary: bool = False):
        self.wait_seconds = wait_seconds
        what = "secondary rate limit (too many requests in a short time)" if secondary else "rate limit reached"
        super().__init__(f"GitHub {what}; try again in {max(1, math.ceil(wait_seconds / 60))} min.")


def _rate_limit_wait(r: httpx.Response) -> int | None:
    """Seconds to wait if `r` is a rate-limit response, else None."""
    h = r.headers
    if r.status_code not in (403, 429):
        return None
    if not (h.get("x-ratelimit-remaining") == "0" or "retry-after" in h or "rate limit" in r.text.lower()):
        return None  # a plain 403, e.g. no access
    if "retry-after" in h:
        return int(h["retry-after"])
    if h.get("x-ratelimit-remaining") == "0" and "x-ratelimit-reset" in h:
        return max(0, int(h["x-ratelimit-reset"]) - int(time.time()))
    return 60  # secondary limit without retry-after: GitHub docs say wait at least a minute


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def parse_issue(item: dict, timeline: list[dict]) -> IssueData:
    comments, open_prs = [], []
    for ev in timeline:
        kind = ev.get("event")
        if kind == "commented":
            user = ev.get("user") or ev.get("actor") or {}
            comments.append(
                Comment(
                    author=user.get("login", ""),
                    body=ev.get("body") or "",
                    created_at=_ts(ev["created_at"]),
                    is_bot=user.get("type") == "Bot",
                    url=ev.get("html_url") or "",
                )
            )
        elif kind == "cross-referenced":
            src = (ev.get("source") or {}).get("issue") or {}
            if src.get("pull_request") and src.get("state") == "open" and src["number"] not in open_prs:
                open_prs.append(src["number"])
    return IssueData(
        number=item["number"],
        title=item["title"],
        url=item["html_url"],
        created_at=_ts(item["created_at"]),
        updated_at=_ts(item["updated_at"]),
        comments_count=item.get("comments", 0),
        assignees=[a["login"] for a in item.get("assignees") or []],
        comments=comments,
        open_prs=open_prs,
    )


class GitHubClient:
    def __init__(self, token: str | None = None, transport: httpx.BaseTransport | None = None):
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "first-issue-finder",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = httpx.Client(base_url=API, headers=headers, timeout=30, transport=transport)

    def _get(self, url: str, params: dict | None = None) -> httpx.Response:
        for attempt in (1, 2):
            r = self._http.get(url, params=params)
            wait = _rate_limit_wait(r)
            if wait is None:
                r.raise_for_status()
                return r
            secondary = r.headers.get("x-ratelimit-remaining") != "0"
            # Short secondary-limit pauses are routine on bursts of timeline calls; wait them out once.
            if attempt == 1 and secondary and wait <= 60:
                time.sleep(wait)
                continue
            raise RateLimitError(wait, secondary)
        raise AssertionError("unreachable")

    def close(self) -> None:
        self._http.close()

    def search_issues(
        self, repo: str, label: str, created_before: date | None = None, max_results: int = 100
    ) -> list[dict]:
        # Search pre-filters assignee and formally linked PRs, saving one timeline call per excluded issue.
        q = f'repo:{repo} is:issue is:open label:"{label}" no:assignee -linked:pr'
        if created_before:
            q += f" created:<={created_before.isoformat()}"
        items: list[dict] = []
        url: str | None = "/search/issues"
        params: dict | None = {"q": q, "sort": "updated", "order": "desc", "per_page": min(100, max_results)}
        while url and len(items) < max_results:
            r = self._get(url, params)
            items += r.json()["items"]
            url, params = r.links.get("next", {}).get("url"), None
        return items[:max_results]

    def merged_pr_count(self, repo: str, since: date) -> int:
        q = f"repo:{repo} is:pr is:merged merged:>={since.isoformat()}"
        return self._get("/search/issues", {"q": q, "per_page": 1}).json()["total_count"]

    def timeline(self, repo: str, number: int) -> list[dict]:
        events: list[dict] = []
        url: str | None = f"/repos/{repo}/issues/{number}/timeline"
        params: dict | None = {"per_page": 100}
        while url:
            r = self._get(url, params)
            events += r.json()
            url, params = r.links.get("next", {}).get("url"), None
        return events
