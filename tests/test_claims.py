import pytest

from conftest import comment
from first_issue_finder.scoring import DEFAULT_CLAIM_PATTERNS, find_claims


@pytest.mark.parametrize(
    "body",
    [
        "Can I work on this?",
        "Hi, can i take this one?",
        "I'll work on this",
        "I will take it",
        "I’d like to work on this issue",  # curly apostrophe
        "I want to pick this up",
        "Please assign me",
        "Could you assign this to me?",
        "I'm working on it now",
        "May I work on this?",
        "@bob is currently working on this one, see his branch.",  # maintainer pointing at someone
        "We're working on it.",
    ],
)
def test_detects_claims(body):
    assert find_claims([comment(body)], DEFAULT_CLAIM_PATTERNS)


@pytest.mark.parametrize(
    "body",
    [
        "I'll take a look later",
        "Thanks for the report",
        "Who is working on the release?",
        "Is anyone working on this?",
        "Who is working on this?",
        "Did you get a chance to start working on this?",
        "> can I work on this?\nNo, it was fixed already.",  # quoted text is not a claim
    ],
)
def test_ignores_non_claims(body):
    assert not find_claims([comment(body)], DEFAULT_CLAIM_PATTERNS)


def test_ignores_bots():
    assert not find_claims([comment("assign me", bot=True)], DEFAULT_CLAIM_PATTERNS)


def test_unassign_comment_resets_earlier_claims():
    # Real Airflow maintainer comment: it frees the issue, it is not a claim.
    c = [
        comment("Can I work on this?", days_ago=300),
        comment("@x We are unassigning you from this issue as part of our updated assignment policy. "
                "If you are still working on it, open a PR.", days_ago=200),
        comment("I'd like to take this", days_ago=5),
    ]
    assert [x.body for x in find_claims(c, DEFAULT_CLAIM_PATTERNS)] == ["I'd like to take this"]


def test_custom_pattern():
    c = [comment("dibs!")]
    assert not find_claims(c, DEFAULT_CLAIM_PATTERNS)
    assert find_claims(c, DEFAULT_CLAIM_PATTERNS + [r"\bdibs\b"])
