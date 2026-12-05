# Warehouse Optimizer

[![CI](https://github.com/mohamed-ali-akir/Warehouse-Optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/mohamed-ali-akir/Warehouse-Optimizer/actions/workflows/ci.yml)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB)
![Vue 3](https://img.shields.io/badge/Vue-3-42b883)
![Azure Container Apps](https://img.shields.io/badge/Azure-Container%20Apps-0078D4)

**Réduire de moitié la distance parcourue par les préparateurs de commandes, et prévoir combien il en
faut chaque jour.** Optimisation de trajets (heuristique S-shape, OR-Tools), prévision de la demande
(LightGBM), API FastAPI, interface Vue 3, déploiement Docker + Terraform sur Azure.

> **L'origine du projet.** J'ai été préparateur de commandes en entrepôt pendant deux étés. Je
> prélevais souvent les articles dans l'ordre de la liste, avec des allers-retours inutiles entre les
> allées. J'ai voulu mesurer ce qu'un algorithme peut faire gagner, sur un entrepôt simulé et des
> données publiques.

## Résultats

| | Ordre de la commande | Heuristique S-shape | **OR-Tools (TSP)** |
|---|---|---|---|
| Distance moyenne par commande | 521 m | 293 m | **252 m** |
| Gain par rapport à l'ordre de la commande | — | −43,8 % | **−51,6 %** |
| Temps de calcul par commande | < 0,1 ms | < 0,1 ms | 102 ms |

*Benchmark sur **1 000 commandes simulées** (12 lignes en moyenne), entrepôt de 10 allées et 1 600
emplacements.*

- **−51,6 % de distance** par rapport à l'ordre de la commande et **−13,9 %** par rapport à
  l'heuristique classique S-shape. Cela représente environ 270 m économisés par commande, soit
  **≈ 3 min 45 s de marche** (à 1,2 m/s).
- OR-Tools atteint **l'optimum exact sur 100 %** des 564 commandes de 10 lignes ou moins, contrôlé par
  programmation dynamique (Held-Karp). Le S-shape en est en moyenne à +16,8 %.
- **Regrouper 4 commandes** dans une même tournée réduit encore la distance par commande de **63,7 %**.
- **Prévision de la demande à 14 jours sur des ventes réelles** (Online Retail II, e-commerçant
  britannique, 2009-2011) : la meilleure méthode est la moyenne des 4 derniers mêmes jours, **−7 %
  d'erreur** par rapport au modèle naïf (MAE 260 contre 279 lignes/jour, WAPE 29,7 %). LightGBM ne fait
  pas mieux que le naïf sur ces données (MAE 283). Sur le jeu synthétique, il divisait l'erreur par 2 :
  l'écart montre ce que valent des données réelles. Le résultat est validé sur 12 périodes
  successives, sans jamais utiliser le futur. La prévision est ensuite convertie en **nombre de
  préparateurs par jour**.

![Démonstration : choix d'une commande, trajet naïf contre trajet optimisé, tableau de bord](docs/img/demo.gif)

<details>
<summary>Captures de l'interface et graphiques du benchmark</summary>

![Vue Trajets](docs/img/app_trajets.png)
![Tableau de bord](docs/img/app_dashboard.png)
![Distance moyenne par méthode](docs/img/benchmark_distance.png)
![Distance selon la taille de la commande](docs/img/benchmark_by_size.png)
![Validation temporelle des prévisions](docs/img/forecast_backtest.png)

</details>

## Lancer le projet en une commande

```bash
docker compose up --build
```

Ouvrez ensuite **http://localhost:8080** pour l'interface, et http://localhost:8000/docs pour la
documentation interactive de l'API.

Sans Docker : `uv sync && make api` dans un terminal, puis `cd frontend && npm ci && npm run dev` dans un
autre (http://localhost:5173).

## Ce que fait le projet

1. **Simule un entrepôt** décrit en YAML (`configs/warehouse.yaml`) : allées, rayonnages, niveaux, zone
   d'expédition. Il génère des commandes réalistes : quelques produits très demandés (loi de Pareto,
   20 % des références font 76 % des lignes) et un nombre de lignes variable.
2. **Calcule les trajets** d'un préparateur, qui circule dans les allées sans jamais traverser un
   rayonnage, selon 3 méthodes :
   - l'ordre de la commande ;
   - l'heuristique **S-shape** utilisée sur le terrain ;
   - un **problème du voyageur de commerce** résolu par Google OR-Tools.
3. **Prévoit la demande** (lignes à préparer par jour) avec trois modèles comparés, puis en déduit le
   **nombre de préparateurs** selon une productivité paramétrable.
4. **Expose le tout** via une API REST documentée et une interface web. L'ensemble est conteneurisé,
   déployable sur Azure par Terraform et livré par GitHub Actions.

## Architecture

```mermaid
flowchart LR
  subgraph Navigateur
    UI["Vue 3 + TypeScript<br/>plan SVG, tableaux de bord"]
  end
  subgraph web["Conteneur web (nginx)"]
    NG["fichiers statiques<br/>+ proxy /api"]
  end
  subgraph api["Conteneur API (FastAPI)"]
    R["/optimize-route"]
    F["/forecast"]
    B["/benchmarks"]
    H["/health"]
  end
  subgraph core["Cœur métier Python"]
    W["warehouse/<br/>modèle YAML, commandes Pareto"]
    RT["routing/<br/>distances, naïf, S-shape,<br/>OR-Tools, Held-Karp, batching"]
    FC["forecast/<br/>Online Retail II, synthétique, M5,<br/>LightGBM, validation temporelle, effectif"]
  end
  RES[("results/*.json<br/>benchmarks")]
  UI --> NG -- "/api/*" --> api
  R --> RT --> W
  F --> FC
  B --> RES
  CLI["CLI<br/>warehouse-optimizer benchmark / forecast-eval"] --> RT & FC
  CLI --> RES
```

Sur Azure, chaque conteneur est une **Container App** : mise à l'échelle jusqu'à zéro, images tirées
de l'ACR par identité managée, logs JSON envoyés dans Log Analytics. Le schéma du déploiement est dans
[docs/DEPLOIEMENT.md](docs/DEPLOIEMENT.md).

## Choix techniques

| Sujet | Choix | Pourquoi (en bref) |
|---|---|---|
| Routage | **OR-Tools** (TSP, recherche locale guidée) | Solveur industriel qui donne une solution quasi optimale en 100 ms. Vérifié contre l'optimum exact (Held-Karp). |
| Référence métier | **S-shape** calculé comme une vraie politique | C'est la pratique terrain : la comparaison doit être honnête, pas contre un « homme de paille ». |
| Prévision | **LightGBM** + variables calendaires | Rapide, gère les fériés et les promotions connus à l'avance, et bat nettement les références simples. |
| Validation | **Origine glissante** (12 coupures) | Pas de mélange passé/futur, donc des scores réalistes. Un test vérifie l'absence de fuite de données. |
| API | **FastAPI + Pydantic** | Validation et documentation OpenAPI générées depuis les types. |
| Cloud | **Azure Container Apps** plutôt qu'AKS | 2 conteneurs sans état : pas de cluster à administrer, et 0 € au repos. |
| Infra | **Terraform + OIDC** | Infrastructure versionnée et reproductible. Aucun secret stocké dans GitHub. |

Toutes les décisions, avec les alternatives écartées, sont détaillées dans
[docs/DECISIONS.md](docs/DECISIONS.md).

## Qualité

- **283 tests Python** (pytest), avec **98,7 % de couverture** (seuil imposé : 80 %) ; **30 tests du
  front** (Vitest).
- **Typage strict** : `mypy --strict`, TypeScript `strict` et `vue-tsc`. Lint `ruff` et `eslint`.
- Les tests portent sur le métier, pas seulement sur le code :
  - distances calculées à la main ;
  - inégalité triangulaire ;
  - S-shape conforme à sa définition ;
  - OR-Tools comparé à l'optimum exact ;
  - absence de fuite temporelle ;
  - arrondi de l'effectif.
- Une seule commande de vérification, `make check`. Elle tourne en CI à chaque PR, avec aussi
  `terraform validate` et le build des images Docker.
- Audit OWASP Top 10 (2025) assisté par IA : [docs/OWASP.md](docs/OWASP.md), revue IA sur chaque PR.
- Une PR par phase. Chaque phase a été relue par une revue de code automatisée et par un relecteur
  indépendant, avant correction.

## Structure du dépôt

```text
configs/            entrepôt (YAML) et paramètres de prévision
src/warehouse_optimizer/
  warehouse/        modèle d'entrepôt, générateur de commandes, plans PNG/SVG
  routing/          distances, naïf, S-shape, OR-Tools, Held-Karp, batching, benchmark
  forecast/         données (Online Retail II, synthétiques, M5), modèles, validation, effectif
  api/              FastAPI (routes, schémas, logs JSON)
  cli.py            warehouse-optimizer simulate | plot | route | benchmark | forecast-eval
frontend/           Vue 3 + TypeScript (Vite, Chart.js, Vitest), Dockerfile nginx
notebooks/          analyse exploratoire de la demande (en français)
results/            résultats du benchmark et de l'évaluation (lus par l'API)
infra/terraform/    Azure : Container Apps, ACR, Log Analytics, OIDC GitHub
docker/, docker-compose.yml, .github/workflows/
docs/               DECISIONS.md, DEPLOIEMENT.md, images
APPRENDRE.md        choix, exercices et questions d'entretien, jalon par jalon
```

## Commandes utiles

| Commande | Effet |
|---|---|
| `make check` | lint, types, tests Python et front, build |
| `make benchmark` | benchmark de routage sur 1 000 commandes (≈ 40 s sur 4 cœurs) |
| `make forecast-eval` | validation temporelle des 3 modèles de prévision |
| `uv run warehouse-optimizer route --order-index 3` | compare les 3 trajets d'une commande (image dans `docs/img/`) |
| `make up` / `make down` | lance / arrête l'application avec Docker |
| `uv run --extra retail python scripts/build_online_retail.py` | reconstruit l'agrégat Online Retail II depuis la source UCI |
| `uv run --extra m5 python scripts/download_m5.py` | télécharge le jeu public M5 (clé Kaggle requise) |

## Déploiement sur Azure

Le guide pas à pas est dans [docs/DEPLOIEMENT.md](docs/DEPLOIEMENT.md) : `terraform apply`, les variables
GitHub, puis le déploiement automatique à chaque merge sur `main`. Coût estimé : **≈ 5 $/mois** (le
registre d'images), couvert par le crédit Azure for Students. Tout le reste reste dans les franchises
gratuites.

## Données

- L'entrepôt et les commandes du routage sont **simulés**, à partir d'une graine fixe : les
  résultats sont reproductibles.
- La prévision utilise par défaut un **jeu public réel** : [Online Retail II](https://doi.org/10.24432/C5CG6D)
  (UCI, licence CC BY 4.0), les factures d'un e-commerçant britannique de cadeaux, du 01/12/2009 au
  08/12/2011. Les lignes de facture sont comptées par jour en deux séries (`united_kingdom`,
  `international`) : une ligne de facture correspond à une ligne à préparer. L'agrégat (43 ko) est
  inclus dans le paquet, aucun téléchargement n'est nécessaire ; `scripts/build_online_retail.py` le
  reconstruit depuis la source officielle. Le calendrier (fermé le samedi, les jours fériés anglais et
  entre Noël et le Nouvel An) est codé à partir de l'historique (détails dans
  `src/warehouse_optimizer/forecast/datasets/SOURCE.md`).
- En option : le **jeu synthétique** (3 ans, 4 catégories, fériés français, soldes, Black Friday),
  avec `--source synthetic`, et le **jeu public M5** (ventes Walmart, compétition Kaggle), avec
  `--source m5` après téléchargement.

## Limites et pistes d'amélioration

- **Entrepôt à un seul bloc**, sans allée transversale intermédiaire. On ne tient pas compte de la
  capacité du chariot, de la hauteur des emplacements, des sens uniques ni de la congestion entre
  préparateurs. *Piste* : graphe général + plus courts chemins (Dijkstra), et contraintes de capacité
  dans OR-Tools (VRP).
- **Le gain face à l'ordre de la commande est un majorant** : sur le terrain, les listes sont souvent
  déjà triées par emplacement. Le chiffre le plus représentatif est le gain face au S-shape (−14 %).
- **Sur les données réelles, LightGBM ne bat pas une moyenne simple** : deux ans d'historique
  seulement (une seule saison de Noël avant la période testée), aucune donnée de promotion, et une série
  `international` petite et bruitée (MAPE supérieure à 100 % les jours calmes). L'erreur relative reste
  forte (WAPE ≈ 30 %), ce qui justifie la marge de sécurité de l'effectif. *Pistes* : intervalles de
  prévision (régression quantile) pour dimensionner l'effectif avec un niveau de risque, et un réglage
  de LightGBM validé sur ces données.
- **Batching** heuristique (graine + similarité d'allées). *Piste* : regroupement optimisé
  (clustering, puis VRP).
- **Image API volumineuse** (≈ 900 Mo, à cause d'OR-Tools et LightGBM). *Piste* : séparer le service
  de prévision.
- **Démarrage à froid** sur Azure (`min_replicas = 0`) : 10 à 30 s pour la première requête.
- **Slotting** : la politique « produits populaires près de l'expédition » existe dans le modèle
  (`storage_policy: popularity`) mais n'est pas encore mesurée dans le benchmark.

## Licence

[MIT](LICENSE)
