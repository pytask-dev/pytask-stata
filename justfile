# Install all dependencies
install:
    uv sync --all-groups

# Run tests
test:
    uv run --group test pytest --cov=src --cov=tests --cov-report=xml

# Run tests in CI with the mock Stata executable installed.
test-ci *FLAGS:
    uv run --group test --group test-mock-stata pytest --cov=src --cov=tests --cov-report=xml {{FLAGS}}

# Run type checking
typing:
    uv run --group typing --group test --group test-mock-stata --isolated ty check

# Run linting and formatting
lint:
    uvx prek run -a

# Run all checks (format, lint, typing, test)
check: lint typing test

# Run tests with lowest dependency resolution
test-lowest:
    uv run --group test --resolution lowest-direct pytest

# Run tests with lowest dependency resolution in CI with the mock Stata executable installed.
test-lowest-ci:
    uv run --group test --group test-mock-stata --resolution lowest-direct pytest -n auto

# Run tests with highest dependency resolution
test-highest:
    uv run --group test --resolution highest pytest

# Run tests with highest dependency resolution in CI with the mock Stata executable installed.
test-highest-ci:
    uv run --group test --group test-mock-stata --resolution highest pytest
