# Apprendre avec ce projet

Ce fichier accompagne chaque jalon de `SPEC.md`. Pour chacun : les choix techniques importants
(et ce qui a été écarté), un petit exercice à coder toi-même avec le test qui le valide, et deux
questions qu'on pourrait te poser en entretien. Les exercices sont dans `exercises/`.

---

## J1 — Socle et outillage

### Choix techniques

| Choix | Alternatives écartées | Pourquoi |
|---|---|---|
| **uv** pour Python (`pyproject.toml` + `uv.lock`) | pip + requirements.txt, Poetry | Un seul outil, très rapide, fichier de verrouillage reproductible (mêmes versions en local, en CI et dans Docker). |
| **ruff** (lint + format) et **mypy --strict** | flake8 + black + isort, pas de typage | ruff remplace 3 outils. Le typage strict attrape des bugs avant l'exécution et documente le code. |
| **Une seule commande** `make check` | Lancer chaque outil à la main | La même commande sert au développeur, à la CI et au hook qui empêche de « finir » avec un test rouge. |

La **couverture minimale de 80 %** est imposée dans `pyproject.toml` (`fail_under`) : la CI échoue
si elle baisse. Le `src/` layout (code dans `src/warehouse_optimizer/`) oblige les tests à
utiliser le paquet installé, comme en production.

### Exercice

Ajoute au `Makefile` une cible `coverage-html` qui génère le rapport HTML de couverture dans
`htmlcov/` (indice : `pytest --cov --cov-report=html`).
Validation : `make coverage-html && test -f htmlcov/index.html && echo OK`.

### Questions d'entretien

1. *Pourquoi verrouiller les versions des dépendances (`uv.lock`) ?* → Reproductibilité : sans
   verrou, une nouvelle version d'une librairie peut casser la CI ou la prod du jour au lendemain.
2. *Une couverture de 100 % garantit-elle l'absence de bugs ?* → Non : elle dit quelles lignes
   ont été exécutées, pas si les assertions sont pertinentes ni si tous les cas limites sont testés.
