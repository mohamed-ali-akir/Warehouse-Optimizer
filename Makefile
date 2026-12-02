# Commandes du projet. `make check` est la vérification unique (renvoie 0 si tout va bien).
.DEFAULT_GOAL := help
UV ?= uv
FRONT_DIR := frontend
HAS_FRONT := $(wildcard $(FRONT_DIR)/package.json)

.PHONY: help install lint format typecheck test check check-py check-front api front up down benchmark forecast-eval clean

help: ## Affiche cette aide
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

install: ## Installe les dépendances (Python + front)
	$(UV) sync
ifneq ($(HAS_FRONT),)
	cd $(FRONT_DIR) && npm ci
endif

lint: ## Lint + vérification du format (ruff)
	$(UV) run ruff check .
	$(UV) run ruff format --check .

format: ## Formate le code Python
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

typecheck: ## Vérification des types (mypy --strict)
	$(UV) run mypy

test: ## Tests Python + couverture (seuil dans pyproject.toml)
	$(UV) run pytest --cov --cov-report=term

check-py: lint typecheck test

check-front:
ifneq ($(HAS_FRONT),)
	cd $(FRONT_DIR) && npm run check
endif

check: check-py check-front ## Vérification complète : lint, types, tests, build du front
	@echo "make check : OK"

api: ## Lance l'API en local (http://localhost:8000/docs)
	$(UV) run uvicorn warehouse_optimizer.api.main:app --reload --port 8000

front: ## Lance le front en mode dev (http://localhost:5173)
	cd $(FRONT_DIR) && npm run dev

up: ## Lance toute l'application avec Docker (http://localhost:8080)
	docker compose up --build -d
	@echo "Interface : http://localhost:8080 — API : http://localhost:8000/docs"

down: ## Arrête les conteneurs
	docker compose down

benchmark: ## Benchmark de routage sur 1 000 commandes
	$(UV) run warehouse-optimizer benchmark --orders 1000

forecast-eval: ## Évaluation des modèles de prévision (validation temporelle)
	$(UV) run warehouse-optimizer forecast-eval

clean: ## Supprime les caches
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov
