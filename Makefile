SHELL := /bin/bash
BACKEND := backend
COMPOSE := docker compose

.PHONY: help env install up down infra dev migrate migration test lint format loadtest logs clean mobile-install mobile-run mobile-web

help:
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

env: ## Create .env from .env.example with random secrets (if missing)
	@test -f .env || python3 scripts/make_env.py

install: env ## Download all dependencies (backend, and mobile if flutter is installed)
	cd $(BACKEND) && uv sync --all-groups
	@if command -v flutter >/dev/null; then cd mobile && flutter pub get; else echo "flutter not found: skipping mobile"; fi

up: env ## Build and run the whole stack (API on :8000, Mailpit UI on :8025)
	$(COMPOSE) up -d --build --wait

down: ## Stop the stack
	$(COMPOSE) down

infra: env ## Start only Postgres, Redis and Mailpit
	$(COMPOSE) up -d --wait db redis mailpit

dev: infra ## Run the API locally with auto-reload
	cd $(BACKEND) && uv run alembic upgrade head && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

migrate: infra ## Apply database migrations
	cd $(BACKEND) && uv run alembic upgrade head

migration: infra ## Autogenerate a migration: make migration m="message"
	cd $(BACKEND) && uv run alembic revision --autogenerate -m "$(m)"

test: infra ## Run backend tests
	cd $(BACKEND) && uv run pytest

lint: ## Lint backend
	cd $(BACKEND) && uv run ruff check . && uv run ruff format --check .

format: ## Format backend
	cd $(BACKEND) && uv run ruff format . && uv run ruff check --fix .

loadtest: ## Run Locust against HOST (default http://localhost:8000), web UI on :8089
	cd $(BACKEND) && uv run --group load locust -f ../loadtest/locustfile.py --host $${HOST:-http://localhost:8000}

logs: ## Tail API logs
	$(COMPOSE) logs -f api

mobile-install: ## Fetch Flutter dependencies
	cd mobile && flutter pub get

mobile-run: ## Run the mobile app; API_URL overrides the back-end address
	cd mobile && flutter run --dart-define=API_URL=$${API_URL:-http://10.0.2.2:8000}

mobile-web: ## Run the responsive web build in Chrome
	cd mobile && flutter run -d chrome --dart-define=API_URL=$${API_URL:-http://localhost:8000}

clean: ## Stop the stack and drop its volumes
	$(COMPOSE) down --volumes
