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
| **Popularité « rang-taille »** : la référence de rang *r* a un poids ∝ *r*^(−1/α) | Tirer des poids aléatoires dans une loi de Pareto | Le résultat est déterministe et lisible : avec α = 1, les 20 % de références les plus vendues font environ 80 % de la demande (79 % en théorie, 76 % mesuré sur 1 000 commandes simulées). |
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

---

## J4 — Prévision de la demande

### Choix techniques

| Choix | Alternatives écartées | Pourquoi |
|---|---|---|
| **Jeu public réel Online Retail II** (UCI, CC BY 4.0, agrégat de 43 ko inclus) par défaut ; jeu synthétique et M5 en option | Uniquement le synthétique, uniquement M5 | Des chiffres mesurés sur de vraies ventes, sans compte Kaggle ni téléchargement ; le synthétique reste utile pour tester un modèle sur des effets connus. |
| **Deux modèles de référence** (naïf « semaine précédente », moyenne des 4 derniers mêmes jours) | Comparer LightGBM à rien | Un modèle complexe n'a de valeur que s'il bat un modèle simple : la référence donne l'échelle. |
| **LightGBM global** (un modèle pour toutes les séries) avec calendrier et lags ≥ horizon | ARIMA/Prophet par série, réseau de neurones | Rapide, apprend les effets communs (Black Friday, lundis chargés) sur plus de données, utilise les fériés et promotions connus à l'avance. Prophet ajouterait une dépendance lourde. |
| **Validation à origine glissante** (12 coupures de 14 jours) | K-fold aléatoire, un seul découpage train/test | Le K-fold apprend sur le futur et donne des scores trop optimistes ; plusieurs coupures évitent de juger sur une seule période chanceuse. |
| **MAE + WAPE**, MAPE qui ignore les jours à 0 | MAPE seule | L'entrepôt est fermé le dimanche et les fériés (y = 0) : la MAPE n'y est pas définie. La MAE se traduit directement en préparateurs. |
| **Comparaison équitable** : tous les modèles prévoient 0 un jour connu comme fermé | Laisser les références prévoir un volume un jour férié | Sinon LightGBM gagnerait « gratuitement » sur les fériés et son gain serait surestimé (détecté en revue de code : le gain est passé de 56 % à 50 %). |
| **Effectif = arrondi supérieur** de lignes × (1 + marge) / (120 lignes/h × 7 h) | Arrondi classique | Arrondir à l'inférieur laisse des commandes non préparées ; la marge absorbe l'erreur de prévision. |

La **fuite de données** est le piège principal : un test modifie toutes les valeurs après la date de
coupure et vérifie que les prévisions ne changent pas d'un chiffre
(`tests/forecast/test_forecast_validation.py`).

**Résultat** (horizon 14 jours, 12 coupures) :
- Online Retail II, données réelles (par défaut) : MAE naïf 279, moyenne saisonnière **260** (−7 %),
  LightGBM 283 lignes/jour. Le modèle le plus simple gagne : c'est pour cela qu'on garde des références.
- jeu synthétique (`--source synthetic`) : MAE naïf 342, moyenne saisonnière 300, LightGBM **172**
  (−50 % vs naïf), MAPE de LightGBM 8,6 %.

### Exercice

Implémente la métrique **sMAPE** (MAPE symétrique, robuste aux zéros) dans `exercises/ex4_smape.py`.
Validation : `uv run pytest exercises/test_ex4_smape.py -q`.

### Questions d'entretien

1. *Pourquoi ne pas utiliser une validation croisée aléatoire pour une série temporelle ?* → Elle
   mélange passé et futur : le modèle apprend sur des jours postérieurs à ceux qu'il prévoit, ce qui
   est impossible en production, et le score obtenu est trop optimiste. On valide donc à origine
   glissante : apprentissage avant la coupure, test juste après.
2. *Qu'est-ce qu'une fuite de données et comment l'as-tu évitée ?* → C'est utiliser pendant
   l'apprentissage une information qu'on n'aura pas au moment de prévoir. Ici, les lags sont au moins
   égaux à l'horizon (prévoir à 14 jours n'utilise que des valeurs vieilles d'au moins 14 jours),
   seules les colonnes de calendrier connues à l'avance sont données pour les jours futurs, et un
   test automatique le prouve.

---

## J5 — API FastAPI

### Choix techniques

| Choix | Alternatives écartées | Pourquoi |
|---|---|---|
| **FastAPI + Pydantic** | Flask, Django REST | Validation automatique des entrées, documentation OpenAPI générée (`/docs`) à partir des types, très peu de code. |
| **Fabrique `create_app(settings)`** et routeur séparé | Une application globale configurée à l'import | Les tests créent une application isolée avec leurs propres réglages ; importer le module n'a aucun effet de bord. |
| **Bornes sur toutes les entrées** (taille des listes, graine, horizon, temps OR-Tools) | Faire confiance au client | Une API publique doit résister aux requêtes abusives : chaque paramètre coûteux est borné, et les modèles ne sont entraînés que pour quelques horizons standard (cache). |
| **Logs JSON + `X-Request-ID`** | `print`, logs texte | Une ligne JSON par requête est exploitable directement dans Azure Log Analytics ; l'identifiant relie une erreur 500 côté client à sa trace côté serveur. |

Les erreurs sont traduites précisément : 404 (commande ou série inconnue), 422 (entrée invalide),
503 (jeu M5 absent), 500 générique **sans détail interne** (le détail est dans les logs).

### Exercice

Ajoute l'endpoint **`GET /orders/{order_id}`**.
Validation : `uv run pytest exercises/test_ex5_order_endpoint.py -q`.

### Questions d'entretien

1. *Quelle différence entre 400, 404, 422 et 500 ?* → 4xx = erreur du client (404 ressource
   inexistante, 422 données invalides), 5xx = erreur du serveur. Mal classer une erreur trompe le client
   et la supervision.
2. *Pourquoi l'endpoint `/optimize-route` est-il déclaré avec `def` et non `async def` ?* → OR-Tools
   calcule de façon bloquante (CPU). Avec `def`, FastAPI l'exécute dans un pool de threads et la boucle
   asynchrone reste libre pour les autres requêtes.

---

## J6 — Front Vue 3 + TypeScript

### Choix techniques

| Choix | Alternatives écartées | Pourquoi |
|---|---|---|
| **Vue 3 (Composition API) + TypeScript + Vite** | React, Angular | Demandé par le projet ; `<script setup>` est concis, Vite démarre instantanément. |
| **Plan en SVG** calculé à partir de `/warehouse` | Image PNG générée par l'API | Le plan reste net à toute taille, chaque point a une infobulle, et la géométrie est testée (`geometry.ts`). |
| **Appels via un proxy `/api`** (Vite en dev, nginx en prod) | URL de l'API écrite dans le code | Même image Docker partout, pas de CORS, pas d'URL figée au build. |
| **Types TypeScript calqués sur les schémas Pydantic** | `any` | Une incohérence entre front et API est détectée par `vue-tsc`, pas en production. |
| **Chart.js** avec couleurs par méthode | Bibliothèque lourde (ECharts), graphiques maison | Léger ; une méthode a toujours la même couleur (orange = naïf, vert = S-shape, bleu = OR-Tools), sur le plan comme sur les graphiques. |

Les tests Vitest simulent l'API (`vi.mock`) : on vérifie ce que voit l'utilisateur (gains affichés,
signe correct quand une méthode est pire, erreur affichée, ancien résultat effacé après une erreur).

### Exercice

Voir `frontend/exercises.md` : afficher la **durée de marche** estimée sous chaque distance.

### Questions d'entretien

1. *Pourquoi tester un composant avec une API simulée ?* → Le test est rapide, déterministe et ne
   dépend pas d'un serveur ; on teste le comportement du front (affichage, erreurs), l'API ayant ses
   propres tests.
2. *Comment le front gère-t-il deux requêtes lancées l'une après l'autre ?* → `useAsync` numérote les
   appels : seule la réponse du dernier est affichée, même si une réponse plus ancienne arrive après.

---

## J7 — Docker, Terraform Azure, CI/CD

### Choix techniques

| Choix | Alternatives écartées | Pourquoi |
|---|---|---|
| **Images multi-étapes, non-root** | Une seule étape avec les outils de build | L'image finale ne contient ni compilateur ni `uv` ni `node_modules` : plus petite et moins de surface d'attaque. L'utilisateur `app` (uid 10001) limite les dégâts en cas de faille. |
| **nginx relaie `/api`** vers l'API (cible = variable d'environnement) | URL de l'API compilée dans le front, CORS | Une seule image du front pour le local et pour Azure, et pas de CORS à gérer. |
| **Azure Container Apps** (plan Consumption, `min_replicas = 0`) | AKS (Kubernetes managé), App Service, VM | Container Apps donne l'essentiel de Kubernetes (révisions, autoscaling, ingress HTTPS) sans cluster à administrer, et coûte 0 € au repos. AKS demanderait des nœuds payés en permanence et beaucoup d'exploitation pour 2 conteneurs. |
| **Terraform** (infrastructure as code) | Clics dans le portail, scripts `az` | L'infrastructure est versionnée, relue en PR, reproductible et destructible en une commande. |
| **OIDC GitHub → Azure** + identité managée pour l'ACR | Secret de service principal dans GitHub, compte admin de l'ACR | Aucun mot de passe à stocker ni à faire tourner : GitHub reçoit un jeton de courte durée, limité à `main` et à l'environnement `production`. |
| **Déploiement = CI réutilisée + images taguées par SHA** | Tag `latest` | On ne déploie que du code vérifié, et on sait exactement quel commit tourne (retour arrière facile). |

### Exercice

Ajoute à `infra/terraform/variables.tf` une variable `api_cpu` (nombre, défaut `1.0`, validation : 0.25 à 2),
utilise-la dans `main.tf` pour le `cpu` du conteneur API, et ajuste la mémoire (`"${var.api_cpu * 2}Gi"`).
Validation : `cd infra/terraform && terraform fmt -check && terraform init -backend=false && terraform validate`.

### Questions d'entretien

1. *Quelle différence entre une image et un conteneur ? Pourquoi « multi-étapes » ?* → L'image est le
   modèle en lecture seule, le conteneur une instance qui s'exécute. Le multi-étapes construit dans une
   image « atelier » et ne copie que le résultat dans une image finale minimale.
2. *Pourquoi Container Apps plutôt qu'AKS ?* → Pour 2 conteneurs sans état, AKS apporterait la complexité
   d'un cluster (nœuds, mises à jour, réseau) et un coût fixe. Container Apps est serverless : mise à
   l'échelle automatique jusqu'à zéro et facturation à l'usage. AKS se justifierait pour des dizaines de
   services, des besoins réseau avancés ou des opérateurs Kubernetes.
