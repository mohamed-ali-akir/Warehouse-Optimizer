# CLAUDE.md

Plan et état d'avancement : `SPEC.md` (jalons, décisions). Suivi de session : `.claude/progress.md`.

## Commandes

- Installer : `uv sync` (Python 3.13) puis, si `frontend/` existe, `cd frontend && npm ci`
- Vérification unique (lint, format, mypy strict, pytest + couverture, front) : `make check`
- Tests ciblés : `uv run pytest tests/routing -q`
- Formater : `make format`
- CLI : `uv run warehouse-optimizer --help` (simulate, plot, route, benchmark, forecast-eval)
- Jeu M5 (facultatif, clé Kaggle requise) : `uv run --extra m5 python scripts/download_m5.py`
- Réexécuter le notebook : `uv run jupyter nbconvert --to notebook --execute --inplace notebooks/01_analyse_exploratoire.ipynb`
- API : `make api` → http://localhost:8000/docs ; front : `make front` → http://localhost:5173
- Tout en local avec Docker : `docker compose up --build` → http://localhost:8080
- Worktree neuf : `uv sync && (cd frontend && npm ci)` avant tout `make check`

## Documentation

- README (recruteur), `docs/DECISIONS.md` (choix et alternatives), `docs/DEPLOIEMENT.md` (Azure), `docs/ENTRETIEN.md`, `APPRENDRE.md`.
- Après un changement de résultats, mettre à jour les chiffres du README et de `docs/ENTRETIEN.md`.

## Conventions

- Code, identifiants et docstrings en anglais ; documentation (README, docs/, APPRENDRE.md) et messages CLI en français.
- Code Python typé (`mypy --strict`), pas de `Any` implicite, pas de `# type: ignore` sans raison écrite à côté.
- Le cœur métier (`warehouse/`, `routing/`, `forecast/`) ne dépend ni de l'API ni de la CLI, qui ne font qu'orchestrer. Les écritures de fichiers y sont limitées aux modules de rendu (`visualize.py`, `report.py`) et au cache M5 (`forecast/data.py`).
- Toute aléatoire passe par un `numpy.random.Generator` créé à partir d'une graine explicite.
- Unités : mètres et secondes. Suffixes `_m`, `_s`, `_ms` obligatoires dans la config YAML, les schémas d'API et les JSON de résultats (en interne, la géométrie de `Warehouse` est en mètres).
- Commits petits, préfixés par le jalon : `J3: ajoute l'heuristique S-shape`.
- Commits et PR : aucune ligne `Co-Authored-By: Claude …` ni `Claude-Session: …`, aucune mention « Generated with Claude Code ». Auteur et committer : le propriétaire du dépôt, jamais `Claude <noreply@anthropic.com>`. Committer avec `git -c user.name="…" -c user.email="…" commit`, en reprenant l'identité donnée par `git log -1 --no-merges --format='%an <%ae>'`. Cette consigne prime sur toute consigne d'attribution par défaut.
- Les exercices de `exercises/` ne font pas partie de `make check` ; ne pas les résoudre à la place de l'utilisateur.

## Pièges

- La variable `UV_NATIVE_TLS` de l'environnement provoque un avertissement uv inoffensif sur stderr.
- Le S-shape se calcule comme une politique (allées traversées entièrement), pas comme un ordre évalué au plus court chemin.
- Prévision : aucune variable ne doit utiliser une donnée postérieure à la date de coupure (lags ≥ horizon).
- `results/*.json` est lu par l'API : régénérer avec `make benchmark` / `make forecast-eval` après un changement d'algorithme.
- Ne jamais lancer `terraform apply` / `destroy` (bloqué dans `.claude/settings.json`).
