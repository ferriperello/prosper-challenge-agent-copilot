# Prosper Challenge — run everything from the repo root.
# Dependencies are managed with uv (https://docs.astral.sh/uv/).

PROJECT := backend
FRONTEND := frontend

.PHONY: help install run frontend-install frontend-dev client dev test test-live clean

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

install: ## Create the venv and install dependencies (from uv.lock)
	uv sync --directory $(PROJECT)

run: ## Run the voice agent (then open http://localhost:7860/client)
	uv run --directory $(PROJECT) python bot.py

frontend-install: ## Install the frontend's dependencies (from package-lock.json)
	npm ci --prefix $(FRONTEND)

frontend-dev: ## Run the frontend (then open http://localhost:5173)
	npm run dev --prefix $(FRONTEND)

client: ## Regenerate the frontend's API client (the backend must be running)
	npm run client --prefix $(FRONTEND)

dev: ## Run the backend and the frontend together; Ctrl-C stops both
	$(MAKE) -j2 run frontend-dev

test: ## Run the backend and frontend tests
	uv run --directory $(PROJECT) pytest
	npm test --prefix $(FRONTEND)

test-live: ## Run the backend tests that call OpenAI (cost money; needs backend/.env)
	uv run --directory $(PROJECT) pytest -m live

clean: ## Remove the venv and Python caches
	rm -rf $(PROJECT)/.venv
	find $(PROJECT) -type d -name __pycache__ -prune -exec rm -rf {} +
