# Open Source Cleanup Implementation Plan

**Goal:** Refactor the code in `src/` so that the public repository reads well as a portfolio project and is easy to pick up again.

**Architecture:** The layers stay: `domain` <- `application` <- `infra`, connected by the command modules. Tests that pin today's behavior come first,
then fixes, then the move to an installable package, then the split into smaller modules, and documentation last.

**Tech stack:** Python 3.11+, uv, httpx, Playwright with installed Chrome, pypdf, structlog, pytest, Ruff, ty.

## Status

- Done: `GLOSSARY.md` defines the terms Rubric and Exclusions. PR 1 (tests, their docstring rule and the coverage threshold) and PR 2 (fixes of site data handling and error reporting).
  Decisions requests send no `store` field, because the OpenAI API reference could not be reached.
- PR 3 is done. If `pl-job-search` fails with `ModuleNotFoundError`, check for the macOS `hidden` flag on the `.pth` file in `.venv`, which makes Python 3.14
  skip it; `chflags -R nohidden .venv` fixed it on the owner's machine.
- PR 4 is done. The live checks in the merge conditions of PR 2 and PR 4 are left to the owner.
- Next: PR 5.
- The PRs are merged in order; each starts from `main` with the previous one merged.
- The release is 2.0.0. The owner merges the release-please pull request only after PR 5.

## Dependencies

None

## Global constraints

- Behavior stays the same: file formats in `data/`, prompt text and `RUBRIC_VERSION = "6"` do not change. The only exceptions are the fixes in PR 2.
- The JSONL history is saved after every successful score with an atomic rewrite of the file. A CV change does not invalidate assessments.
- URLs are validated before fetching. HTTP redirects stay disabled.
- `domain` imports nothing from `application` or `infra`. `application` imports nothing from `infra`.
- Not introduced: a base class for sources, a CLI framework, Pydantic, async, new packages. `argparse` and small manual validation are enough.
- Tests use synthetic data only. Never commit or print anything from `data/` or `.env`.
- A task is done when `bash .harness/check.sh` passes. To run one test: `uv run --no-sync pytest --no-cov <path>::<name>`.
- Expected exit codes stay: 0 success, 1 expected failure, 2 wrong arguments, 130 when `collect` is interrupted.

## Review focus

Inputs that are easy to miss. Each has a test in the named task.

1. An offer whose company, location or salary is `null` on No Fluff Jobs is saved with `None`, not refused (Task 1.2).
2. A saved record has the right fields but `"title": null`: one-line error with file and line, no traceback (Task 2.4).
3. An interrupted run left a cut last line in a JSONL file: the error names that line (Task 2.4).
4. An old `cv.profile.json` lies next to the CV: it is ignored, also when it is out of date (Task 2.3).
5. `--threshold nan` is refused as a wrong argument (Task 3.2).

## PR 1: test: cover all job sites and require 90% coverage

Pins today's behavior before anything changes. No file in `src/` changes in this PR.
The tests must survive the later moves, so they replace things at library level (`httpx.Client`, `httpx.post`, `time.sleep`,
`playwright.sync_api.sync_playwright`) and use only `main()` and the public methods `collect` and `close` of the sources.

### Task 1.1: Shared fakes

**Files:** Create `tests/conftest.py`, `tests/integration/assess_fakes.py`, `tests/integration/justjoin_pages.py`, `tests/integration/test_justjoin.py`,
`tests/integration/test_openai.py`. Modify `tests/integration/test_collect.py`, `tests/integration/test_assess.py`.

**Produces:**

- Fixture `clock -> FakeClock` with `now: float = 1000.0` and `sleeps: list[float]`. It replaces `time.monotonic` (returns `now`) and
  `time.sleep` (appends to `sleeps` and advances `now`).
- Fixture `site -> FakeSite` with `pages: dict[str, httpx.Response | list[httpx.Response]]` and `requests: list[httpx.Request]`.
  It replaces `httpx.Client` with `functools.partial(httpx.Client, transport=httpx.MockTransport(handler))`, built from the real class.
  The key is the full URL for GET and the URL without its query for POST. A list is served one item at a time.
  An unknown URL raises `AssertionError`.

Steps:

- [x] Write both fixtures with one-line docstrings.
- [x] In `test_collect.py` and `test_justjoin.py`, replace every patch of `JustJoinHtmlSource._get` and of `httpx.Client` with `site`, and every direct call of `source._get` with
  `list(source.collect(LISTING))`. Count requests with `len(site.requests)`. Keep every existing assertion about results.
- [x] In `test_justjoin.py`, rewrite `test_http_redirect_is_not_followed`: the listing returns 302 to `https://other.example/private`; assert that `collect` raises with
  `match="Cannot fetch"` and that `site.requests` has one item.
- [x] In `test_justjoin.py`, rewrite `test_reuses_http_client_for_multiple_pages`: wrap the fixture's client factory in a `Mock(side_effect=...)`, collect a listing with one offer,
  assert one client was created for two requests and that `client.is_closed` is true after `close()`.
- [x] In `test_assess.py` and `test_openai.py`, change the patch target `src.infra.openai.http_client.httpx.post` to `httpx.post`. In `test_openai.py`,
  change `src.infra.openai.decisions_scorer.time.sleep` and `src.infra.openai.decisions_scorer.random.uniform` to `time.sleep` and `random.uniform`.
- [x] Run `uv run --no-sync pytest --no-cov`. Expected: 21 passed.

Layout: each job site has its own `test_<site>.py`, `test_collect.py` holds the `collect` command and behavior shared by the sites,
`test_openai.py` holds the OpenAI scorers (errors, retries, fallback). Shared helpers are in `justjoin_pages.py` and `assess_fakes.py`.

### Task 1.2: No Fluff Jobs

**Files:** Create `tests/integration/test_nofluff.py`.

Pages are HTML with `<script id="serverApp-state" type="application/json">`. A listing state is
`{"listing": {"exactMatchesPages": 1, "divs": 1, "postings": [{"id": "a", "url": "python-dev-example"}]}}`.
An offer state is `{"/posting/python-dev-example": {...}}`. The API is `POST https://nofluffjobs.com/api/search/posting`.
Where an error is expected, use `pytest.raises((ValueError, RuntimeError), match=...)`, because PR 2 and PR 4 change the types but not these phrases.

- [x] Write `test_maps_posting_to_offer`: a full posting gives an `Offer` equal to one written out in the test. It covers `posted` in milliseconds to
  an ISO date, `expiresAt`, the first place's `city`, `employment_type` as the joined keys of `originalSalary["types"]`, `salary` as the whole
  `originalSalary`, and a description with HTML turned to text followed by `Required: Python, SQL` and `Preferred: Go`.
- [x] Write `test_missing_optional_data_gives_none`: `company`, `location`, `essentials`, `details` and `posted` are `null`. Assert `company`, `location`,
  `date_posted` and `salary` are `None`, and `employment_type == ""`.
- [x] Write `test_multi_page_listing_uses_search_api`: `exactMatchesPages` is 2 and `divs` is 2, the listing URL has `?sort=newest`. The API returns three postings,
  two with the same `reference`. Assert two offers, the query parameters `page=1`, `limit=2`, `salaryCurrency=original`, `salaryPeriod=original`,
  `region=pl`, `withSalaryMatch=true`, `sort=newest`, the header `Content-Type: application/postingSearch+json`, and the body
  `{"rawSearch": ..., "criteriaSearch": ...}` taken from the state.
- [x] Write `test_listing_without_matches_gives_no_offers`: `exactMatchesPages` is 0, `divs` is 0 and `postings` holds one suggestion. Assert `[]`.
- [x] Write `test_posting_without_url_uses_first_place`: the slug comes from `location["places"][0]["url"]`.
- [x] Write `test_incomplete_listing_fails`: `divs` is 2 with one posting. Match `Incomplete No Fluff Jobs listing`.
- [x] Write `test_known_offer_is_not_fetched`: pass the offer URL in `known_urls`; assert no offers and one request.
- [x] Write a parametrized `test_rejects_other_urls`: `http://nofluffjobs.com/pl/python`, `https://other.example/pl/python`,
  `https://nofluffjobs.com/pl/job/x`, `https://nofluffjobs.com/en/python`. Assert it raises and `site.requests == []`.
- [x] Write `test_missing_state_fails`, parametrized for the listing page (`No listing data found`) and the offer page (`No posting data found`).
- [x] Write `test_rate_limit_waits_and_slows_down` with `clock`: a listing without matches answers 429 with `Retry-After: 3`, then 200. Assert
  `clock.sleeps == pytest.approx([3, 5])`: the wait asked for, then a full request delay, which grew from 2 to 5 seconds.
- [x] Write a parametrized `test_rate_limit_delay`: no header gives 30 seconds, `Retry-After: nonsense` gives 30 seconds, and an HTTP date 60 seconds after a
  patched `time.time` gives 60 seconds.
- [x] Write `test_rate_limit_gives_up`: six 429 answers with `Retry-After: 1` match `rate limited after 5 retries`; one with `Retry-After: 301` matches
  `rate limited for 301`.
- [x] Write `test_http_error_fails`: 500 on the listing matches `Cannot fetch`.
- [x] Run `uv run --no-sync pytest --no-cov tests/integration/test_nofluff.py`. Expected: all pass without changes in `src/`. If one fails, correct the test to today's behavior.

### Task 1.3: The Protocol

**Files:** Create `tests/integration/test_theprotocol.py`.

- [x] Write a fixture `chrome -> FakeChrome` in this file. It replaces `playwright.sync_api.sync_playwright` with a context manager whose
  `chromium.launch(**kwargs)` gives a browser, context and page. `FakeChrome` has `pages: dict[str, str]`, `visited: list[str]`, `launch_options: dict`,
  `final_url: str | None` (what `page.url` returns when set), `missing_state: int` (how many times `wait_for` raises `sync_api.TimeoutError`),
  `route_handler` (saved from `context.route`), `events: dict[str, Callable]` (saved from `context.on`), and `closed: bool`.
  `page.wait_for_timeout(ms)` advances `clock`.
- [x] Write `test_collects_all_listing_pages_before_offers`: two pages, one offer on both. The listing URL has `?sort=date&pageNumber=2#top`. Assert the visited order is
  `?sort=date`, `?sort=date&pageNumber=2`, then each offer once, and that `source_url` is the URL given by the user.
- [x] Write `test_maps_job_posting_to_offer`: `JobPosting` inside `@graph`, two `jobLocation` items with cities, `employmentType` as a list and an HTML description.
  Compare with a complete `Offer`. Add a parametrized case with `hiringOrganization` as a string, one `jobLocation` object and a string `employmentType`.
- [x] Write a parametrized `test_rejects_other_urls` with `visited == []`: `http://theprotocol.it/praca`, `https://other.example/praca`,
  `https://theprotocol.it:8443/praca`, `https://user:pw@theprotocol.it/praca`, `https://theprotocol.it/kontakt`.
- [x] Write `test_missing_data_fails` for a listing without `offersResponse` (`No listing data found`), an offer without `JobPosting` (`No JobPosting data found`)
  and a listing page that reports another page number (`Unexpected The Protocol page`).
- [x] Write `test_known_offer_is_not_opened`.
- [x] Write `test_waits_for_manual_challenge`: `missing_state = 1` and `builtins.input` patched. Assert the prompt was shown once and the offers were collected.
  Add a case where `input` raises `EOFError`, matching `Cannot read .* in Chrome`.
- [x] Write `test_final_url_outside_site_fails`: `final_url = "https://other.example/"` raises.
- [x] Write a parametrized `test_navigation_rules` that calls `chrome.route_handler` with a fake route. Aborted: main-frame navigation to another host, an image,
  a request with `purpose: prefetch`, one with `next-router-prefetch: 1`. Continued: main-frame navigation to the site, a script,
  an image from `challenges.cloudflare.com`, an image under `/cdn-cgi/`.
- [x] Write `test_keeps_delay_between_pages` (5 seconds with `clock`) and `test_close_closes_browser`.
- [x] Run `uv run --no-sync pytest --no-cov tests/integration/test_theprotocol.py`. Expected: all pass without changes in `src/`.

### Task 1.4: Remaining behavior and the threshold

**Files:** Create `tests/integration/test_storage.py`. Modify `tests/integration/test_assess.py`, `tests/integration/test_openai.py`,
`tests/integration/test_collect.py`, `tests/integration/test_justjoin.py`, `pyproject.toml`, `README.md`.

- [x] In `test_assess.py`, write `test_prompt_text_is_unchanged`. Run `main()` on `offer("one")` with the CV text `Python CV` and the default 5 years, once with
  Decisions and once with the fallback. Assert these SHA-256 values of UTF-8 text:

```python
INSTRUCTIONS = "5e3b34af595b2aeef400adcc83bfda8048224ceedfad78d23bd6440c1e8dcfac"
LEVELS_JSON = "1de99eacece1222648f7ba09b552650ad846f325b457c434852bfe3ccbb80c3b"
RESPONSES_SYSTEM = "1beeb4ffc72740f92a9a5fe5950e0d8b5b1ee8a6bad25fcd9bb888babf90277d"
SCORER_INPUT = '{"cv": "Python CV", "offer_title": "one engineer", "offer_description": "one work"}'

assert sha256(decisions["questions"][0]["instructions"]) == INSTRUCTIONS
assert sha256(json.dumps(decisions["questions"][0]["levels"])) == LEVELS_JSON
assert decisions["input"] == SCORER_INPUT
assert sha256(responses["input"][0]["content"]) == RESPONSES_SYSTEM
assert responses["input"][1]["content"] == SCORER_INPUT
assert responses["store"] is False
```

- [x] Write `test_history_record_format`: the keys of the saved JSON line are, in order, `url, title, company, location, date_posted, score, confidence,
  assessed_at, cv_hash, rubric_version`, and `rubric_version == "6:max-required-years=5"`.
- [x] Write `test_exclusion_keeps_older_history_of_missing_offers`: an assessed offer that is no longer in the offers file stays in the shortlist although its title
  matches a title keyword. This is today's behavior.
- [x] In `test_openai.py`, write `test_invalid_score_skips_offer`, parametrized over a Decisions answer with score 5, confidence 2, type `choice` and an empty `answers` list.
  The second offer is still scored and saved, and `main()` returns 1.
- [x] Write `test_invalid_fallback_answer_skips_offer` for the text `not json`, and `test_http_error_ends_run` for a 500 answer and for `httpx.ConnectError`:
  one request, exit code 1, and the shortlist file exists.
- [x] Write `test_retries_end_after_five_attempts` with `clock`: five `rate_limit_exceeded` answers with `Retry-After: 1` switch to Responses; five 503 answers end the run.
- [x] Write `test_missing_api_key_fails`, and `test_cv_without_text_fails` together with `test_broken_pdf_fails` (`PdfReader` raises `PdfReadError`): exit code 1, no request.
- [x] Write a parametrized `test_wrong_arguments` for `--threshold 5` and `--max-required-years -1`: `SystemExit` with code 2.
- [x] In `test_collect.py`, write `test_interrupt_returns_130`. In `test_justjoin.py`, write `test_just_join_pagination` errors for a loop (`Pagination loop`) and a next link to another path
  (`Unexpected next page URL`); missing `ItemList` and `JobPosting`; `jobLocation` as a list; and that an HTML description from Just Join IT is saved unchanged.
- [x] In `test_storage.py`, write tests for `JsonlStore`: append after a file without a final newline keeps both records; a failed `write` leaves the old file and no `.tmp` file;
  a missing file with `missing_ok=True` gives `[]`. Add tests for a listings CSV without a `url` column and one without URLs.
- [x] In `pyproject.toml`, add `fail_under = 90` to `[tool.coverage.report]`.
- [x] In the Development section of `README.md`, add that coverage must stay at 90% and that one test runs with `uv run pytest --no-cov <path>`.
- [x] Run `bash .harness/check.sh`. Expected: `Required test coverage of 90.0% reached`. If it is lower, cover lines from the `Missing` column; do not lower the threshold or exclude code.

## PR 2: fix: harden site data handling and report errors without tracebacks

Every fix starts with a test that fails without it.

**Merge condition for the owner:** run `collect` on a small listing of each site and `assess` on a few offers, writing to new files.
A site that was already broken before this PR becomes a separate task.

### Task 2.1: One strict URL check and one error for site data

**Files:** Create `src/infra/web/__init__.py`, `src/infra/web/urls.py`, `src/infra/web/site_data.py`. Modify `src/application/ports.py`, the three source modules in `src/infra/`,
`tests/integration/`.

**Produces:**

- `class OfferSourceError(RuntimeError)` in `src/application/ports.py`: a source cannot continue.
- `check_site_url(url: str, host: str) -> SplitResult` in `urls.py`. It raises `OfferSourceError` with `Unexpected {host} URL: {url}` unless the scheme is `https`,
  the hostname equals `host`, the port is `None` or 443, and there is no username or password. A `ValueError` from `urlsplit` or `.port` becomes the same error.
- `reading_site_data(url: str) -> Iterator[None]` in `site_data.py`, a `@contextmanager`. It turns `LookupError`, `TypeError`, `AttributeError`, `OverflowError` and
  `json.JSONDecodeError` into `OfferSourceError` with `Unexpected data at {url}; the site may have changed`.

Steps:

- [x] Write a parametrized `test_rejects_foreign_port_and_credentials` for Just Join IT and No Fluff Jobs: `https://HOST:8443/...`, `https://user:pw@HOST/...` and `https://HOST:bad/...`
  as listing URL, and for Just Join IT also as offer URL and as next link. Assert an error and no request to that URL. Run it: FAIL.
- [x] Write a parametrized `test_changed_site_data_is_reported` that runs `main()` of `collect` and asserts exit code 1 and `the site may have changed` in stderr:
  Just Join IT item without `url` and JSON-LD that is a list; No Fluff Jobs posting without `id` and `url`, a state with broken JSON, `musts` without `value`;
  The Protocol listing without `page["count"]` and posting without `offerUrlName`. Run it: FAIL with tracebacks.
- [x] Implement the error and both functions.
- [x] Replace all scheme and host conditions in the three sources, including the one before each fetch, with `check_site_url`. Keep the path conditions and their messages.
  In `_allow_navigation`, catch `OfferSourceError`.
- [x] Wrap reading page data in each source in `reading_site_data`. Never put a `yield` of an offer inside the block.
- [x] Run both tests. Expected: PASS.

### Task 2.2: Chrome sandbox and redirects

**Files:** Modify `src/infra/theprotocol/browser_source.py`, `tests/integration/test_theprotocol.py`.

Playwright documents `chromium_sandbox` with the default `false`, and a new `Request` object with `redirected_from` for each server redirect.
The route handler may not see such requests, so they are recorded with the `request` event of the browser context.

- [x] Write `test_chrome_uses_its_sandbox`: `chrome.launch_options["chromium_sandbox"] is True`. Run it: FAIL.
- [x] Write `test_redirect_through_other_site_fails`: during `goto`, the fake emits a main-frame navigation request to `https://other.example/` with `redirected_from` set,
  while `page.url` ends on the site. Assert an error, no prompt, and that `page.content()` was not called. Add a passing case with a redirect inside the site. Run it: FAIL.
- [x] Pass `chromium_sandbox=True` to `launch`.
- [x] Register `context.on("request", self._record_redirect)`. For main-frame navigation requests with `redirected_from` set, store the first URL that `check_site_url` refuses.
  Clear it before `goto`. Raise `OfferSourceError` with `Redirect outside theprotocol.it: {url}` right after `goto` and again before reading the content.
- [x] Run the tests of The Protocol. Expected: PASS.

### Task 2.3: Shortlist, logs and CV cache

**Files:** Modify `src/infra/storage/csv_store.py`, `src/log_setup.py`, `src/infra/cv/pdf_reader.py`, `README.md`. Create `tests/integration/test_log_setup.py`. Modify
`tests/integration/test_storage.py`,
`tests/integration/test_assess.py`.

- [x] Write a parametrized `test_shortlist_neutralizes_formulas`: titles starting with `=`, `+`, `-`, `@`, tab and carriage return are written with a leading `'`; `C++ (=senior)` and
  a number stay unchanged. Run it: FAIL. Then add `_safe_cell(value: object) -> object` in `csv_store.py` and use it for every cell.
- [x] Write `test_logs_escape_control_characters`: after `configure_logging()`, log `error="a\x1b[31m\u202e\nb"` and `url="q\x1bz"`. Assert that `\x1b` and `\u202e` are not in stderr
  and that the message is one line. Run it: FAIL. Then add a structlog processor `_escape_control_characters` before the renderer that replaces each character of a string value for which
  `str.isprintable()` is false with its `unicode_escape` form. Polish letters stay readable.
- [x] Write `test_cv_text_is_not_cached`: after `main()` no `cv.profile.json` exists, and an existing one with other text and the right hash is not used. Change the
  assertions about the number of PDF reads in `test_history_shortlist_threshold_and_cv_change` to one read per run. Run them: FAIL.
- [x] Remove the cache from `PdfCvReader`. Its `read` returns `tuple[str, str]`.
- [x] In `README.md`, delete the sentence about `cv.profile.json` and add that a file with this name from an earlier version can be deleted. Keep `*.profile.json` in
  `.gitignore`, because such files hold CV text.
- [x] Run the three test files. Expected: PASS.

### Task 2.4: Saved files and OpenAI answers

**Files:** Modify `src/infra/storage/jsonl_store.py`, `src/application/ports.py`, `src/infra/openai/http_client.py`, `src/infra/openai/decisions_scorer.py`, `src/assess_cli.py`, `README.md`, tests.

**Produces:** `class InvalidScoreError(ValueError)` in `src/application/ports.py`: the answer for one offer cannot be used.

- [x] Write `test_unicode_line_separators_survive`: write and append offers whose description contains U+2028, U+2029 and U+0085, then read them back equal. Run it: FAIL.
- [x] Write a parametrized `test_broken_record_names_file_and_line`, with a valid first line and as second line: a missing field, an unknown field, a list, `"title": null`,
  a cut line `{"url": "https`. Assert `ValueError` matching `offers.jsonl, line 2`. For assessments add `"score": "3"`. Run it: FAIL.
- [x] In `JsonlStore.read`, split the text with `split("\n")` and build each record in a helper that raises `ValueError` with `{path}, line {number}: {reason}`. Besides the field names,
  check only fields annotated exactly `str` (must be a string) and `float` (must be a number). Leave optional fields unchecked, so that existing files stay readable. A
  file that is not UTF-8 is reported with its path.
- [x] Write a parametrized `test_response_that_is_not_an_object_skips_offer`: the first answer has status 200 and the body `[]`, `"text"` or `not json`, the second is valid. Assert exit code 1, one
  saved assessment and no traceback in stderr. Repeat it for the Responses fallback. Run it: FAIL.
- [x] In `OpenAIHttpClient.post`, raise `InvalidScoreError("Invalid OpenAI JSON response")` for a body that is not JSON or not an object.
- [x] Write `test_expected_errors_are_one_line`: `main()` of `assess` with a missing offers file and with a broken record returns 1, and stderr has one line without `Traceback`. Run it: FAIL.
  Then replace `log.exception` in `assess_cli.py` with `log.error`, as in `collect_cli.py`.
- [x] Look up in the OpenAI API reference whether `POST /v1/decisions` accepts `store`. If it does, send `"store": False` and assert it in a test. If it does not, or the page cannot be reached, do not
  send it and add to "Privacy and cost" in `README.md`: Responses requests are sent with `store: false`; for Decisions requests this project sets no storage option, so
  the retention rules of the OpenAI account apply.
  Name the outcome in the PR description.
- [x] Run `bash .harness/check.sh`. Expected: passes with at least 90% coverage.

## PR 3: feat!: install the package and run it as pl-job-search

Moves the code and changes how it is started. The modules inside keep their content until PR 4.
The old `python -m src...` commands go away without a transition; the `!` in the title makes the next release 2.0.0.

### Task 3.1: Package

**Files:** Move everything in `src/` to `src/pl_job_search/`. Modify `pyproject.toml`, `uv.lock`, tests.

- [x] Move the files with `git mv`. `src/` itself has no `__init__.py` any more; `src/pl_job_search/__init__.py` keeps a one-line docstring about the program.
- [x] Change absolute imports and patch targets from `src.` to `pl_job_search.` in code and tests.
- [x] In `pyproject.toml`, remove `package = false` and add the block below. In `[tool.pytest]` set `pythonpath = ["src"]` and `--cov=pl_job_search`, so tests run without
  installing the package. The ty path `src` stays.

```toml
[project.scripts]
pl-job-search = "pl_job_search.cli:main"

[build-system]
requires = ["uv_build>=0.13,<0.15"]
build-backend = "uv_build"
```

- [x] In `uv.lock`, change the source of `pl-job-search` from `{ virtual = "." }` to `{ editable = "." }` by hand. Do not run `uv lock --offline`: without the network it downgrades other packages.
  Check with `uv lock --check`. The bounds cover uv 0.14.0 from `mise.toml` and uv 0.13.17 of the `ty` hook, which both contain this build backend, so no download is needed.

### Task 3.2: One command with two subcommands

**Files:** Create `src/pl_job_search/cli.py`, `tests/integration/test_cli.py`. Rename `collect_cli.py` to `collect_command.py` and `assess_cli.py` to `assess_command.py`. Modify tests.

**Produces:**

- `main(argv: Sequence[str] | None = None) -> int` in `cli.py`: configures logging, parses arguments, calls one of the two functions below.
- `collect(listings: Path, output: Path) -> int` in `collect_command.py`.
- `@dataclass(frozen=True) class AssessOptions` with `offers: Path`, `cv: Path`, `history: Path`, `shortlist: Path`, `threshold: float`, `exclusions: Path | None`, `max_required_years: int`,
  and `assess(options: AssessOptions) -> int`, both in `assess_command.py`.

Steps:

- [x] Write `test_cli.py`: `main(["collect", "in.csv", "out.jsonl"])` and `main(["assess", "o", "c", "h", "s"])` call the functions with the right paths and the defaults
  `threshold=2.0`, `exclusions=None`, `max_required_years=5`; no subcommand, `--threshold 5`, `--threshold nan` and `--max-required-years -1` exit with 2. Run it: FAIL.
- [x] Implement `cli.py` with `argparse` subparsers and the same positional arguments, options and help texts as today. The two range checks become `type=` functions that
  raise `argparse.ArgumentTypeError`.
- [x] Remove `argparse`, `configure_logging` and the `__main__` blocks from the command modules.
- [x] Change the other tests from patching `sys.argv` to `main(["collect", ...])` and `main(["assess", ...])`.
- [x] Run `uv sync --frozen` and `uv run --no-sync pl-job-search --help`. Expected: both subcommands are listed.

### Task 3.3: Commands in documents

**Files:** Modify `justfile`, `README.md`, `AGENTS.md`.

- [x] In `justfile`, `collect` and `assess` call `uv run pl-job-search collect ...` and `uv run pl-job-search assess ...`. Names, parameters and defaults stay.
- [x] Update the commands in `README.md`, and the path where a job site is registered.
- [x] In `AGENTS.md`, change the paths to `src/pl_job_search/`, name `cli.py`, `collect_command.py` and `assess_command.py`, and delete the sentence about keeping `src/__init__.py`.
- [x] Run `git grep -nE "src\.(collect|assess)_cli|(collect|assess)_cli\.py|from src" -- ':!CHANGELOG.md' ':!docs/plans'`. Expected: no output.
- [x] Run `bash .harness/check.sh`, `just --dry-run collect` and `just --dry-run assess data/offers.jsonl`. If `just` is not available, read the two recipes and say so.

## PR 4: refactor: split sources by job and name scores and errors

Structure only: no expected value in a test changes. Paths below are relative to `src/pl_job_search/`.

**Merge condition for the owner:** repeat the live check from PR 2 with new files.

Target layout:

| Path | Responsibility |
|---|---|
| `domain/` | `offer.py`, `assessment.py`, `candidate_profile.py`, `rubric.py`, `exclusions.py` |
| `application/` | `assess.py`, `collect.py`, `ports.py` (protocols and errors), `scorer.py` (fallback) |
| `infra/web/` | `urls.py`, `site_data.py`, `spacing.py`, `site_client.py`, `script_tags.py`, `text_parser.py` |
| `infra/justjoin/`, `infra/nofluff/` | `source.py` for fetching and paging, `offer_parser.py` for page data |
| `infra/theprotocol/` | the same two files and `browser.py` |
| `infra/openai/` | `http_client.py`, `scorer_input.py`, `decisions_scorer.py`, `responses_scorer.py` |
| `infra/cv/`, `infra/storage/` | `pdf_reader.py`; `csv_store.py`, `jsonl_store.py`, `exclusions.py` |

### Task 4.1: Domain

**Files:** Create `domain/candidate_profile.py`, `domain/exclusions.py`, `tests/unit/test_domain.py`. Rename `domain/model.py` to `domain/offer.py`. Move `application/rubric.py` to `domain/rubric.py`.
Modify `domain/assessment.py` and callers.

**Produces**, all frozen dataclasses exported from `domain/__init__.py`:

- `CandidateProfile(text: str, cv_hash: str)`.
- `Rubric(max_required_years: int)` with the properties `instructions: str` and `version: str` (`"6:max-required-years=5"`). `RUBRIC_VERSION`, `LEVELS` and
  `MAX_SCORE = len(LEVELS) - 1` are constants of the module.
- `MatchScore(score: float, confidence: float)`, in `assessment.py`. It raises `ValueError("Score or confidence outside expected range")` outside 0 to `MAX_SCORE` and 0 to 1, and for NaN.
- `Exclusions(title_keywords: tuple[str, ...] = (), company_keywords: tuple[str, ...] = (), offer_urls: frozenset[str] = frozenset())` with
  `excluded_urls(offers: Iterable[Offer]) -> set[str]`: the listed URLs and the URLs of offers whose title or company contains a keyword, ignoring case.
- `Assessment.for_offer(offer: Offer, match: MatchScore, profile: CandidateProfile, rubric_version: str, assessed_at: str) -> Assessment`. The fields of `Assessment` and their order stay.

Steps:

- [x] Write unit tests for the limits of `MatchScore`, for `excluded_urls` (case, `company=None`, listed URL that is not among the offers) and for `Rubric(3).version` and
  its instructions. Run them: FAIL.
- [x] Implement the types. The branch for `max_required_years=None` goes away, because the command always passes a number. The rest of the text is moved, not retyped.
- [x] Adapt the callers in `application/`, `infra/openai/` and `assess_command.py` just enough to work.
- [x] Run `uv run --no-sync pytest --no-cov`. Expected: PASS, including `test_prompt_text_is_unchanged`.

### Task 4.2: Named errors and the assessment workflow

**Files:** Modify `application/ports.py`, `application/assess.py`, `application/collect.py`, `application/scorer.py`, `infra/openai/`, `assess_command.py`. Create `infra/openai/scorer_input.py`.

**Produces:**

- In `ports.py`: `ScorerError(RuntimeError)` ends the run, `ScorerUnavailableError(ScorerError)` switches to the fallback, `InvalidScoreError(ValueError)` skips one
  offer, `OfferSourceError(RuntimeError)` ends collection.
- `MatchScorer.score(profile: CandidateProfile, offer: Offer) -> MatchScore`. No `runtime_checkable` on the protocols.
- `assess_pending(offers: list[Offer], profile: CandidateProfile, rubric: Rubric, scorer: MatchScorer, save: Callable[[Assessment], None]) -> tuple[int, list[str]]`.
- `offer_input(profile: CandidateProfile, offer: Offer) -> str` in `scorer_input.py`: the JSON text that both scorers send.
- `OpenAIDecisionsScorer(client: OpenAIHttpClient, rubric: Rubric)` and `OpenAIResponsesScorer(client: OpenAIHttpClient, rubric: Rubric)`.

Steps:

- [x] Implement the errors and signatures. `assess_pending` catches only `ScorerError` (stop) and `InvalidScoreError` (next offer). The `save` function in
  `assess_command.py` appends to the history and rewrites the file with `JsonlStore.write`.
- [x] Both scorers build `MatchScore` and turn `KeyError`, `StopIteration`, `TypeError` and `ValueError` into `InvalidScoreError` naming the API and the offer URL. API
  and connection failures become `ScorerError`.
  Remove `DecisionRateLimitError` and raise `ScorerUnavailableError` in its place.
- [x] In `OpenAIHttpClient`, delete the check of the constant URL. In `OpenAIDecisionsScorer`, split the retry loop so that the decision "retry, switch or stop" is one
  method, and the line after the loop that cannot be reached goes away.
- [x] In `collect_offers`, raise `OfferSourceError` for an unknown host.
- [x] Run `uv run --no-sync pytest --no-cov`. Expected: PASS.

### Task 4.3: Shared web helpers

**Files:** Create `infra/web/spacing.py`, `infra/web/site_client.py`, `infra/web/script_tags.py`, `tests/unit/test_web.py`. Move `infra/text_parser.py` to `infra/web/text_parser.py`.

**Produces:**

- `RequestSpacing(delay_seconds: float)` with a writable `delay_seconds`, `wait(sleep: Callable[[float], None] | None = None) -> None` (sleeps for what is left of the
  delay, with `time.sleep` by default) and
  `mark() -> None` (a request has just ended).
- `SiteClient(host: str, language: str, delay_seconds: float)` with `spacing: RequestSpacing`, `request(method: str, url: str, **options: Any) -> httpx.Response`,
  `get_text(url: str) -> str` and `close() -> None`.
  `request` checks the URL, waits, sends without following redirects and marks. `get_text` also refuses error statuses. `httpx.HTTPError` becomes `OfferSourceError` with
  `Cannot fetch {url}: {reason}`.
  The User-Agent `pl-job-search/0.1` and the timeout of 20 seconds stay.
- `ScriptTag(id: str | None, type: str | None, content: str)`, `read_script_tags(html: str) -> list[ScriptTag]` and `json_ld_documents(tags: list[ScriptTag]) -> list[Any]`.

Steps:

- [x] Write unit tests: spacing with `clock`; `request` refuses a foreign URL without sending; script tags with other scripts in between, in both orders of
  `__NEXT_DATA__` and JSON-LD. The last one replaces
  `test_protocol_keeps_next_state_and_json_ld_separate`. Run them: FAIL.
- [x] Implement the helpers.
- [x] Use `RequestSpacing` in `OpenAIDecisionsScorer` with its 2 seconds.
- [x] Run `uv run --no-sync pytest --no-cov`. Expected: PASS.

### Task 4.4: Just Join IT and No Fluff Jobs

**Files:** In both packages, replace `html_source.py` and the parser module with `source.py` and `offer_parser.py`. Modify `collect_command.py` and tests.

**Produces:** `JustJoinSource(delay_seconds: float = 0.5)` and `NoFluffSource(delay_seconds: float = 2.0)`, each with
`collect(listing_url: str, known_urls: set[str]) -> Iterator[Offer]` and `close()`.
Each `offer_parser.py` has functions that take HTML or decoded data and never fetch:

- Just Join IT: `parse_listing(html: str, url: str) -> tuple[list[dict[str, Any]], str | None]` with the absolute next URL, and
  `parse_offer(html: str, item: dict[str, Any], source_url: str) -> Offer`.
- No Fluff Jobs: `parse_listing(html: str, url: str) -> dict[str, Any]` and `parse_offer(html: str, url: str, source_url: str) -> Offer`.

Steps:

- [x] Move Just Join IT to these modules. The search for `<a aria-label="Next">` becomes a small `HTMLParser` in its `offer_parser.py`. The description is passed on unchanged, as HTML.
- [x] Move No Fluff Jobs. Split building the description and the fetch method: one method for the search request, one for a request with retries after 429, one for the
  retry delay. Retries stay only here.
  After the wait for a 429, call `spacing.mark()`, so that a full request delay still follows; `test_rate_limit_waits_and_slows_down` pins this.
- [x] Move `reading_site_data` into the `parse_*` functions where the data is read there.
- [x] Register the new classes in `collect_command.py` and rename the imports in tests.
- [x] Run `uv run --no-sync pytest --no-cov`. Expected: PASS without changed expected values.

### Task 4.5: The Protocol

**Files:** In `infra/theprotocol/`, replace `browser_source.py` and `state_parser.py` with `source.py`, `offer_parser.py` and `browser.py`. Modify `collect_command.py` and tests.

**Produces:**

- `ChromeSession(delay_seconds: float)` in `browser.py` with `read_page(url: str) -> str` and `close() -> None`: starting Chrome, navigation rules, redirects and the manual challenge.
- `TheProtocolSource(delay_seconds: float = 5.0)` in `source.py` with `collect` and `close` as above.
- `parse_listing(html: str, url: str) -> dict[str, Any]` and `parse_offer(html: str, url: str, source_url: str) -> Offer` in `offer_parser.py`.

Steps:

- [x] Move the code. Split `_get` into starting Chrome, waiting for the page data (with the challenge) and reading. Split `_allow_navigation` into the navigation check
  and a function `_is_unneeded(request)`.
- [x] While Chrome is open, wait with `spacing.wait` and a function around `page.wait_for_timeout`, because Playwright's event loop must keep running.
- [x] Import Playwright at the top of `browser.py` and delete the `ImportError` branch: it is a normal dependency.
- [x] Run `uv run --no-sync pytest --no-cov`. Expected: PASS.

### Task 4.6: Storage, CV and the assess command

**Files:** Create `infra/storage/exclusions.py`. Modify `infra/storage/csv_store.py`, `infra/storage/__init__.py`, `infra/cv/pdf_reader.py`, `assess_command.py`, `collect_command.py` and tests.

**Produces:** `read_exclusions(path: Path) -> Exclusions`, `read_listings(path: Path) -> list[str]`, `write_shortlist(path: Path, assessments: list[Assessment]) -> int`,
`PdfCvReader.read() -> CandidateProfile`.

- [x] Point the existing exclusion tests at `read_exclusions` and add that an error names the file. Run them: FAIL.
- [x] Implement `read_exclusions` with the same three required lists of nonempty strings. Remove the `TypedDict` and the keyword matching from `assess_command.py`.
- [x] Replace the class `CsvStore` with the two functions.
- [x] Split `assess(options)` into reading the input, scoring pending offers and writing the shortlist. No function in the command modules is longer than about 40 lines.
- [x] Run `uv run --no-sync pytest --no-cov`. Expected: PASS.

### Task 4.7: Docstrings and project rules

**Files:** Modify all modules, `pyproject.toml`, `AGENTS.md`, `README.md`.

- [x] Give public modules, classes and methods a description only. Remove all `Args`, `Returns` and `Raises` sections, and the docstrings of `__init__` and of names
  starting with `_`. Keep facts that the signature does not show, such as units or which error skips an offer.
- [x] In `pyproject.toml`, add `D107` to the global Ruff `ignore` list and delete it from the list for tests.
- [x] Run `grep -rnE "^\s+(Args|Returns|Raises):" src`. Expected: no output.
- [x] In `AGENTS.md`, replace the docstring rule for `src/` with the one above (keep the one for `tests/`), move the rubric path to `src/pl_job_search/domain/rubric.py`, and describe adding a job site: a
  package in `infra/` with `source.py` and `offer_parser.py`,
  `check_site_url` and `SiteClient` from `infra/web/`, registration with `ExitStack` in `collect_command.py`. Check every other path in the file.
- [x] Delete `noqa` comments that are no longer needed; `uv run --no-sync pre-commit run ruff-check --all-files` reports unused ones.
- [x] Run `bash .harness/check.sh`. Expected: passes with at least 90% coverage.

## PR 5: docs: present the project and add a contributing guide

### Task 5.1: README and CONTRIBUTING

**Files:** Create `CONTRIBUTING.md`. Modify `README.md`, `AGENTS.md`.

- [ ] In `README.md`, add under the title the CI badge `https://github.com/nudam00/pl-job-search/actions/workflows/ci.yml/badge.svg?branch=main`, linked to the workflow page.
- [ ] Add a section "Sample output" after the introduction: a table with three made-up offers from `example.com` and the columns title, company, location, score and
  confidence. Say that the data is made up and that the real file has all columns of `SHORTLIST_COLUMNS`.
- [ ] Add a section "Architecture" of at most ten lines with a Mermaid diagram: `cli` to the two commands, to `application`, to `domain`, and `infra` to `application` and
  `domain`. Name two decisions with their reason:
  ports in `application`, so that a job site or scorer can be replaced; and assessments saved after every score, so that an interrupted run costs nothing twice.
- [ ] Add a section "Maintenance": the author works on this project mainly while looking for a job, job sites change without notice, and answers to issues can take long.
- [ ] Move the Development section to `CONTRIBUTING.md`: setup, `just` commands and the commands without `just`, mise, the coverage rule, how to run one test, how to add
  a job site, Conventional Commits for PR titles, and only synthetic data in tests.
  Keep it under 60 lines. `README.md` links to it, to `GLOSSARY.md` and to `SECURITY.md`.
- [ ] Update the table of contents, and in the first line of `AGENTS.md` name `CONTRIBUTING.md`. Do not add a code of conduct, issue templates or PyPI instructions.
- [ ] Follow the quick start in a fresh copy of the repository up to `uv run pl-job-search --help`, and check that every relative link in the changed documents points to an existing file.

### Task 5.2: Close the plan

**Files:** Delete `docs/plans/2026-12-29-open-source-cleanup.md`.

- [ ] Run `git grep -n "docs/plans"`. Outside this file, expect no reference to this plan.
- [ ] Delete this file.
- [ ] Run `bash .harness/check.sh`. Expected: passes.
