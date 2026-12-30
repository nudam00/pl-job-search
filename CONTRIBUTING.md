# Contributing

## Setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and, optionally, [`just`](https://github.com/casey/just).
[mise](https://mise.jdx.dev/) installs the versions of both that CI uses:

```bash
mise install
```

Then install the dependencies and the pre-commit hooks:

```bash
just install-dev
```

## Checks

CI runs the linters, a secret scan and the tests. Run the same checks with `just check`, or one at a time:

| With `just` | Without `just` |
|---|---|
| `just install-dev` | `uv sync --frozen`, then `uv run pre-commit install` |
| `just lint` | `uv run --locked pre-commit run --all-files` |
| `just secrets` (whole Git history) | `uv run --frozen pre-commit run gitleaks-history --all-files --hook-stage manual` |
| `just test` | `uv run --frozen pytest` |

Run `just --list` to see the other commands and their defaults.

Test coverage must stay at 90% or more. To run one test:

```bash
uv run pytest --no-cov <path>::<name>
```

If `pl-job-search` fails with `ModuleNotFoundError` on macOS, a `.pth` file in `.venv` may have the `hidden` flag,
which makes Python 3.14 skip it. Run `chflags -R nohidden .venv`.

## Adding a job site

The code is in `src/pl_job_search/`: `domain/` holds types and rules, `application/` workflows and ports, `infra/` adapters.

1. Add a package in `infra/` with `source.py` for fetching and paging and `offer_parser.py` for page data.
2. Implement `OfferSource` from `application/ports.py`.
3. Register the hostname and the resource cleanup in `collect_command.py`.

Add the site to the supported ones in [README.md](README.md). [AGENTS.md](AGENTS.md) has the rules for URL checks,
requests and page data.

## Pull requests

- Write the title as a [Conventional Commit](https://www.conventionalcommits.org/), for example `fix(justjoin): read the new salary field`.
- Use only synthetic data in tests. Never commit API keys, CVs, extracted CV text or files from `data/`.
