#!/usr/bin/env bash
# Decides whether a change is done: linters, types, lockfile and tests. In a harness run it works in a sandbox without network.
# It does not call `just`, which loads `.env`, a file that the sandbox hides.
set -euo pipefail

# pre-commit sees only files that Git knows
git add --intent-to-add .
# Formatters fix files in the first pass and fail, the second pass decides
uv run --no-sync pre-commit run --all-files >/dev/null || uv run --no-sync pre-commit run --all-files
# --no-sync does not notice an outdated uv.lock, which CI rejects
uv lock --check --offline
uv run --no-sync pytest
