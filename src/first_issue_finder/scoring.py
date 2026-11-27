"""Pure competition scoring. No network access here, so it is testable offline."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

_IT = r"(?:it|this)"
_DO = r"(?:work on|pick up|pick|take)"  # "pick" covers "pick this up"
DEFAULT_CLAIM_PATTERNS = [
    rf"\bi(?:'ll| will) {_DO} {_IT}",
    rf"\bi(?:'d like| would like| want) to {_DO} {_IT}",
    rf"\b(?:can|could|may) i {_DO} {_IT}",
    r"\bassign (?:it |this )?(?:to )?me\b",
    # Not inside a question: "Is anyone working on this?" is the opposite of a claim.
    rf"\bworking on {_IT}\b(?![^.!\n]*\?)",
]

# A maintainer comment like "We are unassigning you..." frees the issue again.
RELEASE_PATTERN = re.compile(r"\bun-?assign", re.IGNORECASE)
RECENT_CLAIM = timedelta(days=30)
INACTIVE = timedelta(days=180)


@dataclass
class Comment:
    author: str
    body: str
    created_at: datetime
    is_bot: bool = False
    url: str = ""


@dataclass
class IssueData:
    number: int
    title: str
    url: str
    created_at: datetime
    updated_at: datetime
    comments_count: int
    assignees: list[str] = field(default_factory=list)
    comments: list[Comment] = field(default_factory=list)
    open_prs: list[int] = field(default_factory=list)


@dataclass
class Evaluation:
    issue: IssueData
    score: int
    reasons: list[str]
    claims: list[Comment]
    recent_claims: int = 0

    @property
    def is_claimed(self) -> bool:
        return bool(self.issue.assignees or self.issue.open_prs or self.recent_claims)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def find_claims(comments: list[Comment], patterns: list[str]) -> list[Comment]:
    regex = re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)
    claims = []
    for c in comments:
        if c.is_bot:
            continue
        # Drop quoted lines ("> can I work on this?") and normalise curly apostrophes.
        text = "\n".join(line for line in c.body.splitlines() if not line.lstrip().startswith(">"))
        if RELEASE_PATTERN.search(text):
            claims = []
        elif regex.search(text.replace("’", "'")):
            claims.append(c)
    return claims


def evaluate(
    issue: IssueData,
    merged_prs_30d: int,
    now: datetime,
    patterns: list[str] = DEFAULT_CLAIM_PATTERNS,
) -> Evaluation:
    score, reasons = 0, []

    if issue.assignees:
        score += 100
        reasons.append(f"assigned to {', '.join(issue.assignees)}")

    if issue.open_prs:
        score += 50 * len(issue.open_prs)
        refs = ", ".join(f"#{n}" for n in issue.open_prs)
        reasons.append(f"{_plural(len(issue.open_prs), 'open PR')} linked ({refs})")

    claims = find_claims(issue.comments, patterns)
    recent = 0
    if claims:
        recent = sum(now - c.created_at <= RECENT_CLAIM for c in claims)
        score += 30 * recent + 10 * (len(claims) - recent)
        latest = max(claims, key=lambda c: c.created_at)
        last = f"(latest @{latest.author}, {_plural((now - latest.created_at).days, 'day')} ago)"
        if recent == len(claims):
            reasons.append(f"{_plural(recent, 'recent claim comment')} {last}")
        elif recent == 0:
            reasons.append(f"{_plural(len(claims), 'old claim comment')} {last}")
        else:
            reasons.append(f"{_plural(len(claims), 'claim comment')}, {recent} in last 30 days {last}")

    if issue.comments_count:
        score += min(2 * issue.comments_count, 20)
        reasons.append(_plural(issue.comments_count, "comment"))

    idle = now - issue.updated_at
    if idle > INACTIVE:
        score += 10
        reasons.append(f"no activity for {idle.days} days")

    if merged_prs_30d == 0:
        score += 20
        reasons.append("repo merged 0 PRs in last 30 days")

    return Evaluation(issue, score, reasons or ["no competition signals"], claims, recent)
