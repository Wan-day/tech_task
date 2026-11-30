.PHONY: run run-lan test lint

# Pass .env to the app only when it exists; tests never use it.
ENV_FILE := $(if $(wildcard .env),--env-file .env)

run:
	uv run $(ENV_FILE) uvicorn desk.app:app --host 127.0.0.1 --port 8000

# Explicit opt-in for testing on a phone over the LAN.
run-lan:
	uv run $(ENV_FILE) uvicorn desk.app:app --host 0.0.0.0 --port 8000

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

test: lint
	uv run pytest
	cd routing && uv run python -m unittest discover -s tests
