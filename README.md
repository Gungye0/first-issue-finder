# first-issue-finder

[English](#english) · [한국어](#한국어)

---

## English

A read-only CLI that finds **good first issues nobody is working on yet**.
A `good first issue` label does not mean the issue is free: someone may already have a PR open or have said
"I'll work on this" in the comments. This tool filters those out and ranks the rest by a *competition score*
(lower = safer to start).

### Install

Requires Python 3.10+.

```bash
uv tool install git+https://github.com/Gungye0/first-issue-finder   # or, from a checkout:
uv sync && uv run first-issue --help
```

### GitHub token (optional, recommended)

Without a token GitHub allows 60 requests/hour per IP, and one run uses about `2 + limit×3` requests
(32 with defaults). With a token the limit is 5000/hour, and each run checks up to 100 candidates
(or `limit×3` if larger), so the top results don't change with `--limit`.

1. GitHub → Settings → Developer settings → Personal access tokens → *Fine-grained tokens* → Generate.
2. Repository access: *Public repositories (read-only)*. **No permissions need to be checked.**
3. `export GITHUB_TOKEN=github_pat_...`

The token is only sent to `api.github.com` in the `Authorization` header and is never printed or logged.
Everything runs locally; there is no server.

### Usage

```bash
first-issue find apache/airflow
first-issue find pallets/flask --limit 5 --json
first-issue find rust-lang/rust --label E-easy --min-age-days 14
first-issue find owner/repo --include-claimed --claim-keyword "\bdibs\b"
```

| Option | Meaning |
|---|---|
| `--label` | Label to search (default `good first issue`) |
| `--limit` | Rows to show (default 10) |
| `--json` | JSON instead of a table |
| `--include-claimed` | Also show issues that an open PR mentions or that got a claim comment in the last 30 days |
| `--min-age-days N` | Only issues created at least N days ago |
| `--claim-keyword REGEX` | Extra "I'm working on it" regex, repeatable, added to the defaults |

### How it works

1. **Search API** (1 request): `repo:O/R is:issue is:open label:"…" no:assignee -linked:pr`, which removes
   assigned issues and issues with a formally linked PR up front.
2. **Search API** (1 request): number of PRs merged in the last 30 days (repo activity).
3. **Timeline API** (1 request per candidate: up to 100 with a token, `limit×3` without): comments plus `cross-referenced` events,
   which catch open PRs that only *mention* the issue.

### Score (lower is better)

| Signal | Points |
|---|---|
| Assignee present | +100 |
| Open PR referencing the issue | +50 each |
| Claim comment within 30 days | +30 each |
| Claim comment older than 30 days | +10 each |
| Comments | +2 each, max +20 |
| No activity for 180+ days | +10 |
| Repo merged 0 PRs in the last 30 days | +20 |

**Claim comments** are matched by regex, case-insensitive, for example "can I work on this", "I'll take it",
"I'd like to pick this up", "assign me", "assign this to me", "I'm working on it", "@bob is currently working on this".
- Questions such as "Is anyone working on this?" do not count.
- Bot comments and quoted lines (`> …`) are ignored.
- A comment containing "unassign" (e.g. a maintainer clearing stale claims) cancels the claims before it.
  Apache Airflow did exactly this in bulk in March 2026.

**Hidden by default:** issues with an open PR that mentions them, or with a claim comment in the last 30 days.
Assigned issues and issues with a formally linked PR are always excluded by the search query itself.
Older claims stay visible with a small penalty, because they are often abandoned.
Some projects (e.g. Apache Airflow) do not assign issues, so the comment heuristic does the job assignees would do.

### Output

- **Table** (stdout): issue number, title, score, reasons (including who claimed it last and when), URL. Dates are in the JSON output.
- **Summary** (stderr): how many issues were checked, how many were hidden, and the repo's merged-PR count.
- **JSON** (`--json`, stdout): one object per issue with `number, title, url, score, reasons, assignees,
  open_prs, claim_comments[{author, created_at, url}], recent_claims, comments, created_at, updated_at`.
  The `claim_comments` URLs let you check the heuristic yourself.

**Exit codes:** `0` ok · `1` API or network error (e.g. repo not found) · `2` rate limited.
If the limit hits midway, the issues already checked are still printed, with a "partial results" warning.
GitHub's short "secondary" limit (too many requests in a few seconds) is waited out once automatically, up to 60 seconds.

### Limitations

- Claim detection is an English keyword heuristic. It misses other languages and unusual phrasing
  ("dibs", "on it!"; add your own with `--claim-keyword`). It cannot tell whether a maintainer accepted or refused a claim.
- Only the most recently updated matching issues are checked (100 with a token, `limit×3` without).
  Without a token, the ranking can change with `--limit`.
- Private forks, PRs in other repos you cannot see, and draft work outside GitHub are invisible.
- "Last activity" uses the issue's `updated_at`, which label edits also bump.
- Repo activity is repo-wide, not per area/maintainer.
- Read-only by design: it never comments, assigns, or opens anything.

### Development

```bash
uv sync
uv run pytest            # offline tests with fixtures
uv run pytest -m live    # hits the real GitHub API
```

---

## 한국어

**아직 아무도 작업하지 않는 good first issue**를 찾아주는 읽기 전용 CLI입니다.
`good first issue` 라벨이 붙어 있어도 이미 PR이 열려 있거나 댓글로 "I'll work on this"라고 선점한 경우가 많습니다.
이 도구는 그런 이슈를 걸러내고, 남은 이슈를 *경쟁도 점수*(낮을수록 지금 시작하기 안전)로 정렬합니다.

### 설치

Python 3.10 이상이 필요합니다.

```bash
uv tool install git+https://github.com/Gungye0/first-issue-finder   # 또는 소스에서:
uv sync && uv run first-issue --help
```

### GitHub 토큰 (선택, 권장)

토큰이 없으면 GitHub가 IP당 시간당 60회만 허용하고, 한 번 실행에 약 `2 + limit×3`회
(기본값이면 32회)를 씁니다. 토큰이 있으면 시간당 5000회이고, 매번 후보를 최대 100개
(`limit×3`이 더 크면 그만큼) 확인하므로 `--limit`을 바꿔도 상위 결과가 달라지지 않습니다.

1. GitHub → Settings → Developer settings → Personal access tokens → *Fine-grained tokens* → Generate.
2. Repository access는 *Public repositories (read-only)*로 둡니다. **권한은 하나도 체크하지 않아도 됩니다.**
3. `export GITHUB_TOKEN=github_pat_...`

토큰은 `Authorization` 헤더로 `api.github.com`에만 보내고, 화면이나 로그에는 절대 남기지 않습니다.
모든 처리는 로컬에서 하고, 별도 서버는 없습니다.

### 사용법

```bash
first-issue find apache/airflow
first-issue find pallets/flask --limit 5 --json
first-issue find rust-lang/rust --label E-easy --min-age-days 14
first-issue find owner/repo --include-claimed --claim-keyword "\bdibs\b"
```

| 옵션 | 설명 |
|---|---|
| `--label` | 검색할 라벨 (기본 `good first issue`) |
| `--limit` | 보여줄 개수 (기본 10) |
| `--json` | 표 대신 JSON 출력 |
| `--include-claimed` | 열린 PR이 언급한 이슈나, 최근 30일 안에 작업 의사 댓글이 달린 이슈도 표시 |
| `--min-age-days N` | 생성된 지 N일 이상 지난 이슈만 |
| `--claim-keyword REGEX` | 작업 의사 정규식 추가 (여러 번 지정 가능, 기본 목록에 더해짐) |

### 동작 방식

1. **검색 API** (1회): `repo:O/R is:issue is:open label:"…" no:assignee -linked:pr`.
   담당자가 있거나 공식으로 연결된 PR이 있는 이슈를 먼저 제외합니다.
2. **검색 API** (1회): 최근 30일 동안 머지된 PR 수를 세서 저장소 활성도를 봅니다.
3. **Timeline API** (후보당 1회, 토큰이 있으면 최대 100개, 없으면 `limit×3`개): 댓글과 `cross-referenced` 이벤트를 가져옵니다.
   본문에서 이슈를 언급만 한 열린 PR도 여기서 잡힙니다.

### 점수 기준 (낮을수록 좋음)

| 신호 | 점수 |
|---|---|
| 담당자 있음 | +100 |
| 이슈를 참조하는 열린 PR | 1개당 +50 |
| 30일 이내 작업 의사 댓글 | 1개당 +30 |
| 30일이 지난 작업 의사 댓글 | 1개당 +10 |
| 댓글 수 | 1개당 +2, 최대 +20 |
| 180일 넘게 활동 없음 | +10 |
| 최근 30일 머지된 PR 0개 | +20 |

**작업 의사 댓글**은 대소문자를 구분하지 않는 정규식으로 찾습니다. 예: "can I work on this", "I'll take it",
"I'd like to pick this up", "assign me", "assign this to me", "I'm working on it", "@bob is currently working on this".
- "Is anyone working on this?" 같은 질문은 세지 않습니다.
- 봇 댓글과 인용 줄(`> …`)은 무시합니다.
- "unassign"이 들어간 댓글(예: 메인테이너가 오래된 선점을 해제한 경우)이 달리면, 그 이전의 작업 의사 댓글은 무효로 봅니다.
  Apache Airflow가 2026년 3월에 여러 이슈에 한꺼번에 이런 댓글을 남겼습니다.

**기본으로 숨기는 이슈:** 열린 PR이 언급한 이슈, 30일 이내에 작업 의사 댓글이 달린 이슈.
담당자가 있는 이슈와 공식으로 PR이 연결된 이슈는 검색 쿼리에서 항상 빠집니다.
30일이 지난 작업 의사 댓글은 중간에 포기한 경우가 많아서, 숨기지 않고 점수만 조금 올립니다.
Apache Airflow처럼 담당자를 지정하지 않는 프로젝트도 있어서, 담당자 대신 댓글 휴리스틱으로 판단합니다.

### 출력

- **표** (stdout): 이슈 번호, 제목, 점수, 판단 근거(마지막으로 누가 언제 작업 의사를 밝혔는지 포함), URL. 날짜는 JSON 출력에 있습니다.
- **요약** (stderr): 확인한 이슈 수, 숨긴 이슈 수, 저장소의 최근 머지 PR 수.
- **JSON** (`--json`, stdout): 이슈마다 `number, title, url, score, reasons, assignees,
  open_prs, claim_comments[{author, created_at, url}], recent_claims, comments, created_at, updated_at`.
  `claim_comments`의 URL을 열면 휴리스틱이 맞게 판단했는지 직접 볼 수 있습니다.

**종료 코드:** `0` 정상 · `1` API·네트워크 오류(예: 저장소 없음) · `2` rate limit.
실행 도중에 rate limit에 걸려도, 그때까지 확인한 이슈는 "partial results" 경고와 함께 출력합니다.
짧은 시간에 요청이 몰려 걸리는 GitHub의 "secondary" limit은 최대 60초까지 한 번 자동으로 기다렸다가 다시 시도합니다.

### 한계점

- 작업 의사 감지는 영어 키워드 휴리스틱입니다. 다른 언어나 독특한 표현("dibs", "on it!")은 놓칩니다.
  필요하면 `--claim-keyword`로 추가하세요. 메인테이너가 그 요청을 받아들였는지 거절했는지는 판단하지 못합니다.
- 조건에 맞는 이슈 중 최근 업데이트순으로 일부만 확인합니다(토큰이 있으면 100개, 없으면 `limit×3`개).
  토큰이 없으면 `--limit`에 따라 순위가 달라질 수 있습니다.
- 비공개 포크, 볼 수 없는 다른 저장소의 PR, GitHub 밖에서 진행 중인 작업은 알 수 없습니다.
- "마지막 활동"은 이슈의 `updated_at` 기준이라, 라벨만 바꿔도 갱신됩니다.
- 저장소 활성도는 저장소 전체 기준이고, 영역별·메인테이너별로 나누지 않습니다.
- 읽기 전용으로 설계했습니다. 댓글, 담당자 지정, 이슈·PR 생성은 하지 않습니다.

### 개발

```bash
uv sync
uv run pytest            # fixture를 쓰는 오프라인 테스트
uv run pytest -m live    # 실제 GitHub API 호출
```

---

MIT License
