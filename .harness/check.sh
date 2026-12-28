#!/usr/bin/env bash
# Decides whether a change is done: linters, types and tests. In a harness run it works in a sandbox without network.
# It does not call `just`, which loads `.env`, a file that the sandbox hides.
set -euo pipefail

# pre-commit sees only files that Git knows
git add --intent-to-add .
# Formatters fix files in the first pass and fail, the second pass decides
uv run --no-sync pre-commit run --all-files >/dev/null || uv run --no-sync pre-commit run --all-files
uv run --no-sync pytest
