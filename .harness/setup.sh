#!/usr/bin/env bash
# Prepares the project before the agents start. Runs with network and must not change files that Git tracks.
set -euo pipefail

uv sync --frozen
uv run --no-sync pre-commit install-hooks
