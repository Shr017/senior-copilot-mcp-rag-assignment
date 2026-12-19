# Operations Copilot: developer commands.
# Requires uv (https://docs.astral.sh/uv/) and, for the GUI, Node 24.

PYTHON := uv run python
FRONTEND := apps/frontend

.PHONY: help install lint format typecheck test test-fast coverage ingest \
        run run-simulator run-alarm-mcp run-maintenance-mcp run-issues-mcp run-backend \
        run-frontend frontend-check postman up down smoke audit clean

help:  ## List the available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-22s %s\n", $$1, $$2}'

install:  ## Install Python and GUI dependencies
	uv sync
	cd $(FRONTEND) && npm ci

lint:  ## Check formatting and lint rules
	uv run ruff format --check .
	uv run ruff check .

format:  ## Format the Python code
	uv run ruff format .
	uv run ruff check --fix .

typecheck:  ## Run strict static type checking
	uv run mypy

test:  ## Run every Python test
	uv run pytest

test-fast:  ## Run the unit tests only
	uv run pytest tests/unit rag/tests

coverage:  ## Run the tests with branch coverage and write the reports to docs/coverage
	uv run pytest --cov --cov-report=term --cov-report=html:docs/coverage/html --cov-report=xml:docs/coverage/coverage.xml
	$(PYTHON) scripts/coverage_summary.py

ingest:  ## Build or refresh the retrieval index from rag/documents
	$(PYTHON) -m rag.ingestion

run:  ## Start simulator, MCP servers and backend locally (Ctrl+C stops all)
	$(PYTHON) scripts/run_local.py

run-simulator:  ## Start only the Alarm API simulator
	$(PYTHON) -m alarm_simulator

run-alarm-mcp:  ## Start only the alarm-management MCP server
	$(PYTHON) -m alarm_mcp

run-maintenance-mcp:  ## Start only the maintenance-workorders MCP server
	$(PYTHON) -m maintenance_mcp

run-issues-mcp:  ## Start only the issue-tracker MCP server
	$(PYTHON) -m issues_mcp

run-backend:  ## Start only the copilot backend
	$(PYTHON) -m copilot

run-frontend:  ## Start the GUI development server on port 5173
	cd $(FRONTEND) && npm run dev

frontend-check:  ## Lint, type-check, test and build the GUI
	cd $(FRONTEND) && npm run lint && npm run typecheck && npm test -- --run && npm run build

postman:  ## Run the reference Postman collections against a running simulator
	sh scripts/run_postman.sh http://127.0.0.1:8000

up:  ## Build and start the whole system with Docker Compose
	docker compose up --build

down:  ## Stop the Compose system and remove its volumes
	docker compose down --volumes

smoke:  ## Run the acceptance scenario against a running backend
	$(PYTHON) scripts/smoke_test.py http://127.0.0.1:8080

audit:  ## Check dependencies for known vulnerabilities
	uv run pip-audit
	cd $(FRONTEND) && npm audit --omit=dev

clean:  ## Remove caches and local runtime data
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov data
