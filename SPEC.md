# Warehouse Optimizer

## Objectif

Outil d'optimisation de la préparation de commandes dans un entrepôt **simulé** :
réduire la distance parcourue par les préparateurs (routage) et anticiper la charge
(prévision de la demande traduite en nombre de préparateurs). Projet de portfolio pour
une alternance (BTS SIO SLAM, puis cycle ingénieur) : il doit être professionnel, testé,
déployable sur Azure et compréhensible par un recruteur en 2 minutes.

## Utilisateurs et cas d'usage

- **Recruteur / ingénieur** : lit le README (résultats chiffrés, capture d'écran),
  lance `docker compose up --build`, ouvre l'interface et la doc OpenAPI.
- **Responsable d'entrepôt (fictif)** : choisit une commande, compare le trajet naïf au
  trajet optimisé sur le plan, consulte le tableau de bord des gains et la prévision
  d'effectif.
- **Développeur** : lance le benchmark et les modèles depuis la CLI, ajoute une méthode.

## Périmètre

Inclus :
- Entrepôt configurable en YAML (allées, rayonnages, emplacements, zone d'expédition),
  générateur de commandes (popularité Pareto), visualisation PNG/SVG.
- Distances qui respectent les allées, 3 méthodes (naïf, S-shape, OR-Tools TSP), batching
  simple (optionnel), benchmark sur 1 000 commandes avec graphiques.
- Prévision : téléchargement M5 (Kaggle) + jeu synthétique de secours, notebook EDA en
  français, 3 modèles (naïf J-7, moyenne saisonnière, LightGBM), validation temporelle,
  MAE/RMSE/MAPE, conversion en besoin de préparateurs.
- API FastAPI (OpenAPI), front Vue 3 + TypeScript, tests pytest/httpx et Vitest.
- Docker multi-étapes, docker-compose, Terraform Azure (Container Apps, ACR, Log Analytics),
  GitHub Actions (CI sur PR, build/push/déploiement sur main), logs JSON structurés.
- README recruteur, schéma Mermaid, `docs/DECISIONS.md`, `APPRENDRE.md` (mode apprentissage).

Exclu :
- Toute donnée, tout document ou nom interne d'une entreprise réelle.
- Authentification / multi-utilisateurs, base de données persistante.
- Exécution de `terraform apply` (préparé, lancé par l'utilisateur).
- Entrepôts multi-blocs (allées transversales intermédiaires), capacité du chariot,
  contraintes de hauteur : listés dans les limites.

## Contraintes techniques

- Python 3.13, `uv`, code typé (`mypy --strict` sur `src/`), `ruff` (lint + format),
  `pytest` avec couverture ≥ 80 % sur le cœur métier (`warehouse`, `routing`, `forecast`).
- Front : Vue 3 + TypeScript + Vite, Vitest, `vue-tsc`.
- Aucun secret dans le dépôt : `.env.example`, variables d'environnement, secrets/variables
  GitHub, authentification Azure par OIDC (pas de mot de passe stocké).
- Coût Azure proche de zéro : scale-to-zero, SKU les plus petits, coût documenté.

## Définition de « terminé » (critères vérifiables)

1. `make check` renvoie 0 (lint, format, types, tests Python avec couverture ≥ 80 %,
   lint/types/tests/build du front).
2. `uv run warehouse-optimizer benchmark --orders 1000` produit `results/benchmark.json` et
   les graphiques dans `docs/img/`, avec un gain OR-Tools > 0 face au naïf et au S-shape.
3. `uv run warehouse-optimizer forecast-eval` produit `results/forecast_metrics.json`
   (MAE, RMSE, MAPE par modèle, validation temporelle) et LightGBM bat le naïf en MAE.
4. L'API démarre et répond correctement à `GET /health`, `POST /optimize-route`,
   `POST /forecast` et `GET /benchmarks` (preuve : requêtes curl).
5. Le front affiche le plan avec les deux trajets et le tableau de bord (preuve : capture
   Playwright dans `docs/img/`).
6. `docker compose config` est valide, les Dockerfiles sont multi-étapes, et les images se
   construisent si un démon Docker est disponible.
7. `terraform fmt -check` et `terraform validate` passent si Terraform est installable, et
   le code ne contient aucun secret.
8. Les workflows GitHub Actions sont valides (CI sur PR, déploiement sur main sauté
   proprement sans configuration Azure).
9. README, `docs/DECISIONS.md` et `APPRENDRE.md` sont complets, et une PR est ouverte par phase.

### Preuves (état final)

| # | Critère | Preuve |
|---|---|---|
| 1 | `make check` = 0 | 283 tests Python (couverture 98,7 %), 30 tests Vitest, eslint, vue-tsc, build : `make check : OK` |
| 2 | Benchmark 1 000 commandes | `results/benchmark.json` : OR-Tools −51,6 % vs naïf, −13,9 % vs S-shape ; graphiques `docs/img/benchmark_*.png` |
| 3 | Évaluation des prévisions | `results/forecast_metrics.json` : MAE LightGBM 171,7 contre 341,8 pour le naïf (12 coupures) |
| 4 | API | curl `/health`, `/optimize-route`, `/forecast`, `/benchmarks` en local et à travers nginx (docker compose) |
| 5 | Front | captures Playwright `docs/img/app_trajets.png`, `app_dashboard.png`, `demo.gif` (API réelle) |
| 6 | Docker | images construites, `docker compose up` : 2 conteneurs `healthy`, non-root |
| 7 | Terraform | `terraform fmt -check` et `terraform validate` OK (azurerm 4.81, azuread 3.10), aucun secret |
| 8 | Workflows | `actionlint` OK ; déploiement sauté sans `vars.AZURE_CLIENT_ID` |
| 9 | Docs et PR | README, `docs/DECISIONS.md`, `docs/DEPLOIEMENT.md`, `docs/ENTRETIEN.md`, `APPRENDRE.md` ; PR #1 à #6 |

## Jalons

### J1 — Socle et outillage ✅
- Livrable : structure `src/`, `pyproject.toml` (toutes les dépendances), `Makefile`
  (`make check`), CLAUDE.md, `.claude/` (hooks, permissions, relecteur, règles),
  `.env.example`, CI GitHub Actions minimale, premier test.
- Critères vérifiables : `make check` = 0 ; le Stop hook bloque quand un test échoue.
- Commande de vérification : `make check`
- Dépend de : —
- Effort conseillé : medium
- Branche : `phase-1-simulation`

### J2 — Simulation de l'entrepôt  ✅
- Livrable : `warehouse/layout.py` (modèle + chargement YAML validé), `configs/warehouse.yaml`,
  `warehouse/orders.py` (générateur Pareto, reproductible), `warehouse/visualize.py`
  (plan + trajet PNG/SVG), commandes CLI `simulate` et `plot`.
- Critères vérifiables : YAML invalide rejeté avec un message clair ; mêmes commandes pour une
  même graine ; top 20 % des produits ≥ 60 % des lignes ; image générée.
- Commande de vérification : `make check && uv run warehouse-optimizer plot --out docs/img/plan.png`
- Dépend de : J1
- Effort conseillé : medium
- Branche : `phase-1-simulation`

### J3 — Optimisation des trajets + benchmark  ✅
- Livrable : `routing/distance.py` (plus court chemin dans les allées), `routing/naive.py`,
  `routing/sshape.py`, `routing/ortools_tsp.py`, `routing/exact.py` (Held-Karp pour valider),
  `routing/batching.py`, `routing/benchmark.py`, graphiques.
- Critères vérifiables : distances symétriques, inégalité triangulaire, pas de traversée des
  racks (tests sur cas calculés à la main) ; OR-Tools = optimum Held-Karp sur petites commandes ;
  S-shape conforme à la définition (allées traversées entièrement, dernière allée en aller-retour
  si nombre impair) ; benchmark sur 1 000 commandes sauvegardé.
- Commande de vérification : `make check && uv run warehouse-optimizer benchmark --orders 1000`
- Dépend de : J2
- Parallélisable avec : J4
- Effort conseillé : high (algorithmes, exactitude des distances)
- Branche : `phase-2-routing`

### J4 — Prévision de la demande  ✅
- Livrable : `scripts/download_m5.py`, `forecast/data.py` (M5 + synthétique), `forecast/models.py`,
  `forecast/metrics.py`, `forecast/validation.py` (backtest à origine glissante),
  `forecast/staffing.py`, notebook `notebooks/01_analyse_exploratoire.ipynb` exécuté.
- Critères vérifiables : aucune fuite temporelle (test : le modèle n'utilise que des données
  antérieures à la date de coupure) ; métriques testées sur des valeurs calculées à la main ;
  MAPE robuste aux zéros ; staffing = arrondi supérieur, testé.
- Commande de vérification : `make check && uv run warehouse-optimizer forecast-eval`
- Dépend de : J1
- Parallélisable avec : J3 (fichiers disjoints : `forecast/`, `tests/forecast/`, `notebooks/`, `scripts/`)
- Effort conseillé : high (validation temporelle, fuite de données)
- Branche : `phase-3-forecast`

### J5 — API FastAPI  ✅
- Livrable : `api/` (`/health`, `/warehouse`, `/orders/sample`, `/optimize-route`, `/forecast`,
  `/benchmarks`), schémas Pydantic, logs JSON avec identifiant de requête, tests httpx.
- Critères vérifiables : codes 200/422/404 testés ; OpenAPI disponible sur `/docs`.
- Commande de vérification : `make check` + curl sur l'API lancée
- Dépend de : J3, J4
- Effort conseillé : medium
- Branche : `phase-4-api-front`

### J6 — Front Vue 3 + TypeScript  ✅
- Livrable : `frontend/` (vue Trajets : choix d'une commande et plan SVG naïf vs optimisé ;
  vue Tableau de bord : gains du benchmark, prévision et effectif), tests Vitest.
- Critères vérifiables : `npm run check` = 0 ; capture d'écran avec l'API réelle.
- Commande de vérification : `make check`
- Dépend de : J5
- Effort conseillé : medium
- Branche : `phase-4-api-front`

### J7 — Docker, Terraform Azure, CI/CD  ✅
- Livrable : `docker/api.Dockerfile`, `frontend/Dockerfile` (multi-étapes, non-root),
  `docker-compose.yml`, `infra/terraform/` (RG, Log Analytics, ACR, environnement + 2 Container
  Apps, identité managée AcrPull, OIDC GitHub optionnel), workflows `ci.yml` et `deploy.yml`.
- Critères vérifiables : `docker compose config` OK ; `terraform validate` OK (si installable) ;
  déploiement sauté sans `vars.AZURE_CLIENT_ID`.
- Commande de vérification : `make check && docker compose config -q`
- Dépend de : J6
- Effort conseillé : high (sécurité cloud, aucun secret)
- Branche : `phase-5-docker-cloud-ci`

### J8 — Documentation  ✅
- Livrable : README recruteur (résultats, capture/GIF, Mermaid, lancement en une commande,
  choix, limites), `docs/DECISIONS.md`, `docs/DEPLOIEMENT.md`, `APPRENDRE.md` finalisé.
- Critères vérifiables : chiffres du README = `results/*.json` ; liens valides.
- Commande de vérification : `make check`
- Dépend de : J7
- Effort conseillé : medium
- Branche : `phase-6-docs`

## Décisions prises (et pourquoi)

- **Branches empilées** `phase-1-simulation` → … → `phase-6-docs`, une PR par phase. Chaque PR
  cible la branche précédente pour que son diff ne montre que sa phase. Merger dans l'ordre avec
  « Create a merge commit » : GitHub recible automatiquement la PR suivante vers `main` quand la
  branche précédente est supprimée. (Choix de l'utilisateur.)
- **CI dès J1** (le prompt la plaçait en phase 5) : chaque PR est vérifiée dès la première phase.
- **Toutes les dépendances Python déclarées en J1** : J3 et J4 tournent en parallèle sans conflit
  sur `pyproject.toml`/`uv.lock`.
- **Entrepôt à un seul bloc** (allée transversale avant + arrière) : c'est le cadre classique où le
  S-shape est bien défini et où le plus court chemin a une forme fermée exacte.
- **Le S-shape est calculé comme une politique** (allées traversées entièrement), pas comme un simple
  ordre de visite évalué au plus court chemin : sinon on le surestimerait.
- **Held-Karp (programmation dynamique exacte)** en plus d'OR-Tools, pour mesurer l'écart à
  l'optimum sur les petites commandes.
- **Python 3.13** partout (local, CI, Docker) : c'est la version disponible ici, et les roues
  OR-Tools/LightGBM existent.
- **Code en anglais, documentation en français** : convention du métier, et le public visé est
  francophone.
- **Front → API via un reverse proxy nginx** (`/api`) dont la cible vient d'une variable
  d'environnement (`API_UPSTREAM`) : la même image sert en local (compose) et sur Azure, sans CORS
  ni URL figée au build.
- **Permissions `.claude`** : `ask` uniquement sur les push vers `main` et `deny` sur les push forcés
  et `terraform apply/destroy` (l'utilisateur a autorisé les push des branches de phase). Lecture
  interdite de `.env`, `.env.local`, `*.tfvars`, `*.tfstate` et `secrets/` (`.env.example` reste lisible).
- **Exercices du mode apprentissage** dans `exercises/` (hors `make check`) : un exercice non fait
  ne casse pas la vérification.

- **J4 développé en parallèle** par un sous-agent dans un worktree, puis reporté (cherry-pick) sur
  `phase-3-forecast`. Revue : tous les modèles prévoient 0 un jour connu comme fermé (sinon le gain de
  LightGBM était surestimé : 56 % → 50 %), Pâques calculé (plus de table 2020-2028), chemins résolus
  depuis la racine du projet, cache M5 invalidé à chaque nouveau téléchargement, CLI de prévision sortie
  du cœur métier (`cli_forecast.py`), section `staffing` du YAML réellement lue par le service.
- **M5 agrégé par magasin** (10 séries ; option `level: category`) : un magasin ≈ un site de préparation,
  unités vendues ≈ lignes. Source par défaut = synthétique (API stable et reproductible).

- **API** : fabrique `create_app` (aucun effet de bord à l'import), modèles de prévision entraînés pour
  des horizons standard (7, 14, 28, 42, 60 j) puis tronqués (cache borné), erreurs 500 génériques avec
  `request_id` (détails seulement dans les logs), `order_id` canonique `CMD-NNNNNN`.
- **Front** : URL de l'API toujours relative (`/api`) ; le proxy transmet aussi `/openapi.json` pour que
  Swagger UI fonctionne derrière `/api/docs`. Valeurs par défaut de productivité lues depuis l'API.
- **Session interrompue** par une limite d'utilisation pendant la revue de J6 : revue relancée à la
  reprise, aucun travail perdu (tout était sur disque).

- **J7, vérifications réelles dans ce conteneur** :
  - `docker compose` démarre les deux images (`healthy`, utilisateur non-root) ; `/api/*`, `/api/docs` et la SPA fonctionnent à travers nginx.
  - `terraform validate` passe (azurerm 4.81, azuread 3.10), via un miroir local des providers, car `registry.terraform.io` est bloqué ici.
  - `actionlint` passe sur les workflows.
  - Le build local a utilisé une variante temporaire des Dockerfiles (certificat du proxy et `libgomp` copié depuis `python:3.13`), car `deb.debian.org` et `ghcr.io` sont bloqués dans ce conteneur. Les Dockerfiles livrés sont les versions standard (apt, PyPI), construites telles quelles par la CI GitHub.
- **Déploiement en deux `apply`** : les Container Apps ne sont créées que lorsque les images du projet
  existent (pas d'image de démonstration au mauvais port) ; le pipeline pousse les images même si les
  apps n'existent pas encore, puis Terraform ignore les changements d'image.
- **Rôle du pipeline** : `Contributor` limité au groupe de ressources du projet (configurable,
  `github_deploy_role`) + `AcrPush` ; compromis documenté dans `docs/DECISIONS.md`.

## Écarts avec le prompt d'origine (et pourquoi)

- CI introduite en J1 au lieu de la phase 5 (voir décisions).
- Endpoints ajoutés : `GET /warehouse` et `GET /orders/sample`, nécessaires au front pour dessiner
  le plan et proposer des commandes.
- Coût Azure : l'ACR Basic coûte environ 5 $/mois (couvert par le crédit Azure for Students) ; tout le
  reste peut rester dans les franchises gratuites. C'est documenté honnêtement, plutôt que d'annoncer
  « gratuit ».

## Résultats mesurés

- J3 (1 000 commandes, graine 42, OR-Tools 100 ms) : distance moyenne naïf 521 m, S-shape 293 m,
  OR-Tools 252 m → **−51,6 % vs naïf, −13,9 % vs S-shape** ; OR-Tools optimal sur 100 % des
  564 commandes ≤ 10 lignes (Held-Karp) ; S-shape à +16,8 % de l'optimum ; batching par 4
  (similarité d'allées) −63,7 % de distance par commande.
- J4 (jeu synthétique, 4 séries, horizon 14 j, 12 coupures à origine glissante) : MAE naïf J-7
  341,8 ; moyenne saisonnière 299,5 ; **LightGBM 171,7 lignes/jour (−49,8 % vs naïf)**,
  RMSE 345,9, MAPE 8,6 %, WAPE 8,8 %.
- Source par défaut passée à Online Retail II (UCI, CC BY 4.0, 2 séries, 2009-12-01 → 2011-12-08,
  même protocole) : MAE naïf J-7 279,3 ; **moyenne saisonnière 259,5 (−7,1 %)** ; LightGBM 282,7
  (+1,2 %) ; WAPE 31,9 / 29,7 / 32,3 %.
