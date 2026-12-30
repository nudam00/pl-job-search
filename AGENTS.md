# Working in PL Job Search

Read `README.md` for setup and CLI usage, `CONTRIBUTING.md` for development, and `GLOSSARY.md` for project terms.
Keep changes small and follow the existing design and separation. Before adding a new module or pattern, check the analogous code and use its structure:
In `src/`, public modules, classes and methods have a description only, without `Args`, `Returns` or `Raises` sections; `__init__` and names starting with `_` have no docstring.
State facts that the signature does not show, such as units or which error skips an offer.
In `tests/`, test functions, test modules and `__init__` have no docstring; every other function, class, method and module has a one-line one.

- `src/pl_job_search/domain/` holds the `Offer`, `Assessment`, `CandidateProfile`, `MatchScore`, `Rubric` and `Exclusions` types. It has no infrastructure dependencies.
- `src/pl_job_search/application/` holds collection and assessment workflows, scorer selection, ports and their errors.
- `src/pl_job_search/infra/` handles HTTP, the browser, HTML/PDF parsing, and CSV/JSON/JSONL storage.
- `src/pl_job_search/cli.py` is the `pl-job-search` command. `collect_command.py` and `assess_command.py` next to it connect these parts.

## Changes that affect behavior

- When changing the scoring instructions or levels in `src/pl_job_search/domain/rubric.py`, increment `RUBRIC_VERSION`. It determines whether saved assessments can be reused.
- To add a job site, add a package in `src/pl_job_search/infra/` with `source.py` for fetching and paging and `offer_parser.py` for page data,
  implement `OfferSource` and register its hostname in `collect_command.py`.
  Register resource cleanup with `ExitStack`. Validate URLs with `check_site_url` before fetching and fetch with `SiteClient`, both from `infra/web/`.
  Keep redirects disabled or validate every redirect target. Read page data inside `reading_site_data`.
- Keep assessment history durable after each successful score. Preserve the existing JSONL format unless a migration is part of the task.
- A CV change must not invalidate saved assessments or hide them from the shortlist. Keep `cv_hash` as assessment metadata; reuse scores by offer URL and rubric version.
- Never commit API keys, CVs, extracted CV text, or files from `data/`. Tests should use synthetic data and mock external HTTP/PDF boundaries.

## Checks

Run `bash .harness/check.sh` from the repository root before you say that a change is done. It runs pre-commit, also on new files, checks that `uv.lock` is up to date, and runs the tests.
`.harness/setup.sh` installs what it needs.
