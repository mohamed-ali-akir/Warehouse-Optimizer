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

---

## J3 — Optimisation des trajets

### Choix techniques

| Choix | Alternatives écartées | Pourquoi |
|---|---|---|
| **Distance en formule fermée** : \|Δx\| + min(détour par l'avant, détour par l'arrière) | Graphe + Dijkstra (networkx) | Dans un entrepôt à un bloc, c'est exactement le plus court chemin, et c'est vectorisable avec numpy (matrice 41×41 en quelques µs). Les tests vérifient la symétrie, l'inégalité triangulaire et l'absence de traversée des racks. |
| **OR-Tools** (path cheapest arc + guided local search, 100 ms) | Programmation linéaire en nombres entiers, algorithme génétique maison | Solveur industriel, gratuit et maintenu par Google. Il donne une très bonne solution en temps limité, et la métaheuristique évite de rester bloqué dans un optimum local. |
| **Held-Karp** (programmation dynamique exacte) pour contrôler | Faire confiance à OR-Tools | Sans optimum de référence, impossible de dire si un solveur est bon. Ici OR-Tools atteint l'optimum sur 100 % des 564 commandes de 10 lignes ou moins. |
| **S-shape calculé comme une politique** | Évaluer l'ordre S-shape avec le plus court chemin | Un préparateur qui suit le S-shape traverse toute l'allée. Le calculer autrement le rendrait meilleur qu'en réalité et fausserait la comparaison. |
| **Batching** par similarité d'allées | Pas de regroupement | Une tournée de 4 commandes partage les déplacements : environ −64 % de distance par commande (hors capacité du chariot). |

**Le résultat à retenir** : sur 1 000 commandes, OR-Tools fait −52 % face à l'ordre de la commande
et −14 % face au S-shape. Le S-shape reste à +17 % de l'optimum en moyenne, mais il ne demande
aucun calcul, ce qui explique sa popularité sur le terrain.

### Exercice

Complète `exercises/ex3_return.py` : l'heuristique **« return »**, où l'on entre dans chaque allée,
puis on ressort du même côté.
Validation : `uv run pytest exercises/test_ex3_return.py -q`.

### Questions d'entretien

1. *Le problème du voyageur de commerce est NP-difficile : comment OR-Tools fait-il en 100 ms ?*
   → Il ne prouve pas l'optimalité : il construit une solution gloutonne puis l'améliore par
   recherche locale (échanges de segments, 2-opt…), guidée par des pénalités pour sortir des
   optimums locaux. Avec 10 à 40 points, c'est largement suffisant ; on l'a vérifié avec Held-Karp.
2. *Pourquoi ne pas toujours utiliser l'optimum exact ?* → Held-Karp coûte O(n²·2ⁿ) : 10 points
   prennent environ 40 ms, mais 25 points demanderaient des heures et des gigaoctets de mémoire.
   C'est le compromis classique entre exactitude et temps de calcul.
