.PHONY: check lint format type structure test eval experiment

check: lint type structure test
	@echo "모든 검사 통과"

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

type:
	uv run mypy

structure:
	uv run lint-imports

test:
	uv run pytest --cov=shared --cov=auth_service --cov=message_server --cov=messenger_client --cov=agent_server --cov=web_portal --cov-report=term-missing:skip-covered

eval:
	uv run python -m agent_server.evaluation evals/golden_v1.json

experiment:
	uv run python -m agent_server.experiments --out docs/experiment-1.md
