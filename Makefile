.PHONY: setup test lint validate evals-smoke evals

setup:
	uv sync --all-extras --group dev && uv run pre-commit install

test:
	uv run pytest

lint:
	uv run ruff check . && uv run ruff format --check .

validate:
	uv run practice dev validate

# The eval suites (evals/README.md): SUITE=tutor (5 smoke cases, or all 30) or SUITE=prep (2
# smoke cases without web search, or all 10 with it). Each prints its estimated cost and asks
# before it spends anything, then updates the README's eval results.
SUITE ?= tutor

evals-smoke:
	uv run --group evals python -m evals.run --suite $(SUITE) --smoke
	uv run python -m evals.report

evals:
	uv run --group evals python -m evals.run --suite $(SUITE)
	uv run python -m evals.report
