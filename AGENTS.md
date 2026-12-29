# Working in PL Job Search

Read `README.md` for setup and CLI usage, and `GLOSSARY.md` for project terms.
Keep changes small and follow the existing design and separation. Before adding a new module or pattern, check the analogous code and use its structure:
Write docstrings in the same style and level of detail as analogous code, including argument, return, and error sections where the existing code uses them.
In `tests/`, test functions, test modules and `__init__` have no docstring; every other function, class, method and module has a one-line one.

- `src/pl_job_search/domain/` holds `Offer` and `Assessment` records. It has no infrastructure dependencies.
- `src/pl_job_search/application/` holds collection and assessment workflows, scorer selection, and ports.
- `src/pl_job_search/infra/` handles HTTP, HTML/PDF parsing, and CSV/JSONL storage.
- `src/pl_job_search/cli.py` is the `pl-job-search` command. `collect_command.py` and `assess_command.py` next to it connect these parts.

## Changes that affect behavior

- When changing the scoring instructions or levels in `src/pl_job_search/application/rubric.py`, increment `RUBRIC_VERSION`. It determines whether saved assessments can be reused.
- To add a job site, implement `OfferSource` and register its hostname in `collect_command.py`.
  Register resource cleanup with `ExitStack`. Validate URLs with `check_site_url` before fetching and keep redirects disabled or validate every redirect target.
  Read page data inside `reading_site_data`.
- Keep assessment history durable after each successful score. Preserve the existing JSONL format unless a migration is part of the task.
- A CV change must not invalidate saved assessments or hide them from the shortlist. Keep `cv_hash` as assessment metadata; reuse scores by offer URL and rubric version.
- Never commit API keys, CVs, extracted CV text, or files from `data/`. Tests should use synthetic data and mock external HTTP/PDF boundaries.

## Checks

Run `bash .harness/check.sh` from the repository root before you say that a change is done. It runs pre-commit, also on new files, and the tests.
`.harness/setup.sh` installs what it needs.
