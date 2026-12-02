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

---

## J2 — Simulation de l'entrepôt

### Choix techniques

| Choix | Alternatives écartées | Pourquoi |
|---|---|---|
| **Entrepôt à un bloc** (allées parallèles + allée transversale avant et arrière) | Plusieurs blocs, layout libre en graphe | C'est le cadre standard des articles de recherche sur le routage. Le plus court chemin y a une formule exacte et l'heuristique S-shape y est bien définie. |
| **Validation par Pydantic** (`extra="forbid"`, bornes) | Lire le YAML en `dict` sans contrôle | Une faute de frappe (`colour:`) ou une longueur négative est rejetée avec le chemin du champ fautif, au lieu de planter plus loin. |
| **Popularité « rang-taille »** : la référence de rang *r* a un poids ∝ *r*^(−1/α) | Tirer des poids aléatoires dans une loi de Pareto | Le résultat est déterministe et lisible : avec α = 1, les 20 % de références les plus vendues font environ 80 % de la demande (79 % mesuré ici). |
| **Graine explicite** (`numpy.random.Generator`) | `random.random()` global | Mêmes commandes à chaque exécution : benchmark reproductible, tests stables. |

Le nombre de lignes par commande suit une loi **géométrique décalée** : beaucoup de petites
commandes et une longue traîne de grosses commandes, comme en e-commerce.

### Exercice

Complète `exercises/ex2_abc.py` : la **classification ABC** des références, très utilisée pour
décider où ranger les produits (les « A » près de l'expédition).
Validation : `uv run pytest exercises/test_ex2_abc.py -q`.

### Questions d'entretien

1. *Pourquoi une loi de Pareto pour la popularité des produits ?* → En logistique, la demande est
   très concentrée : quelques références font l'essentiel des lignes (règle des 80/20). Ignorer cet
   effet donnerait des commandes trop dispersées dans l'entrepôt et fausserait les gains mesurés.
2. *Comment rendre une simulation aléatoire reproductible ?* → En fixant la graine du générateur et
   en ne passant que par lui. Ici, les mêmes paramètres redonnent exactement les mêmes commandes,
   et c'est testé (`test_same_seed_same_orders`).
