.DEFAULT_GOAL := help
UV := cd backend && uv run
export TRACEPILOT_VALIDATION_MODE

.PHONY: help
help: ## Show the available commands
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | expand -t 18

.PHONY: up up-validation down reset
up: ## Start the local demo on http://localhost:3000
	docker compose up --build --detach --wait

up-validation: TRACEPILOT_VALIDATION_MODE = docker
up-validation: sandbox ## Like up, and execute patches in sandboxes (read docs/SECURITY.md first)
	docker compose --profile validation up --build --detach --wait

down: ## Stop the demo and keep its data
	docker compose --profile validation down

reset: ## Stop the demo and DELETE its database
	docker compose --profile validation down --volumes

.PHONY: setup sandbox types
setup: ## Install development dependencies
	cd backend && uv sync
	cd demo/freightflow && uv sync
	cd frontend && npm ci

sandbox: ## Build the image that executes candidate patches
	docker build --tag tracepilot-sandbox:latest --file sandbox/Dockerfile .

types: ## Regenerate the API schema and the frontend's types
	$(UV) python -m tracepilot.api.openapi > ../frontend/openapi.json
	cd frontend && npm run types

.PHONY: check lint test test-backend test-demo test-frontend e2e
check: lint test ## Run linters, type checks and all tests except e2e

lint: ## Run linters and type checks
	$(UV) ruff check . && uv run ruff format --check . && uv run mypy
	cd frontend && npm run lint && npm run typecheck

test: test-demo test-backend test-frontend ## Run all tests except e2e

test-backend: ## Needs PostgreSQL on localhost:5432
	$(UV) pytest

test-demo:
	cd demo/freightflow && uv run pytest

test-frontend:
	cd frontend && npm test

e2e: ## Drive the running demo with a browser
	cd frontend && npm run e2e

.PHONY: eval eval-check
eval: ## Evaluate the rule-based provider in the running demo; results appear in the dashboard
	docker compose exec api python -m tracepilot.evals run

eval-check: ## Needs PostgreSQL on localhost:5432; fails if the rule-based provider got worse than its committed baseline
	$(UV) python -m tracepilot.evals run --baseline ../evals/baselines/deterministic.json
