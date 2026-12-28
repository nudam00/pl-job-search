set dotenv-load := true

# List available commands
default:
    @just --list

# Install production dependencies only
install:
    uv sync --frozen --no-dev

# Install development dependencies and pre-commit hooks
install-dev:
    uv sync --frozen
    uv run pre-commit install

# Update the lockfile
lock:
    uv lock

# Run all repository linters
lint *args:
    uv run --frozen pre-commit run --all-files {{args}}

# Run all tests
test:
    uv run --frozen pytest

# Scan the whole Git history for secrets
secrets:
    uv run --frozen pre-commit run gitleaks-history --all-files --hook-stage manual

# Run the same quality gates as CI
check: lint secrets test

# Run data collection
collect listings="data/listings.csv" output="data/offers.jsonl":
    uv run python -m src.collect_cli {{listings}} {{output}}

# Run assessment
assess offers cv="data/cv.pdf" history="data/assessments.jsonl" shortlist="data/shortlist.csv" threshold="2.0" exclusions="data/exclusions.json" max_required_years="5":
    uv run python -m src.assess_cli {{offers}} {{cv}} {{history}} {{shortlist}} --threshold {{threshold}} --exclusions {{exclusions}} --max-required-years {{max_required_years}}

# Clean build artifacts and caches
clean:
    rm -rf build/ dist/ htmlcov/ .coverage .ruff_cache/ .pytest_cache/ .mypy_cache/ .hypothesis/ .tox/
    find . -maxdepth 1 -type d -name "*.egg-info" -exec rm -rf {} +
    find . -type d -name __pycache__ -exec rm -rf {} +
    find . -type f -name "*.pyc" -delete
