# Journal des modifications

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) ; versions numérotées selon
[SemVer](https://semver.org/lang/fr/).

## [1.0.0] - 2026-12-05

Première version publiée.

### Ajouté

- Simulation d'un entrepôt configurable en YAML (10 allées, 1 600 emplacements) et générateur de
  commandes reproductible.
- Optimisation des trajets de préparation : ordre de la commande, heuristique S-shape et OR-Tools (TSP),
  contrôlée par l'optimum exact (Held-Karp) jusqu'à 10 lignes. Regroupement de commandes.
- Benchmark sur 1 000 commandes : −51,6 % de distance avec OR-Tools par rapport à l'ordre de la commande.
- Prévision de la demande à 14 jours (naïf, moyenne saisonnière, LightGBM) avec backtest à origine
  glissante sans fuite, sur les ventes réelles Online Retail II, puis conversion en nombre de préparateurs.
- API FastAPI (santé, entrepôt, commandes, optimisation de trajet, prévision, benchmarks), avec bornes
  contre les abus et limite de calculs lourds simultanés (503 + `Retry-After`).
- Interface Vue 3 + TypeScript : plan SVG (trajet naïf contre trajet optimisé) et tableau de bord.
- Images Docker non-root de l'API et du frontend, `docker compose up --build` pour tout lancer.
- Infrastructure Terraform pour Azure Container Apps et déploiement par OIDC sans secret stocké.
- CI (ruff, mypy strict, pytest, ESLint, Vitest, Terraform, Docker) et revue de sécurité automatique
  des PR ; audit OWASP Top 10 (2025) dans `docs/OWASP.md`.
- Publication des images sur `ghcr.io/mohamed-ali-akir/warehouse-optimizer-api` et
  `ghcr.io/mohamed-ali-akir/warehouse-optimizer-web` à chaque tag `v*`.
- Guide de démo gratuite : `docs/DEPLOIEMENT_DEMO.md`.

[1.0.0]: https://github.com/mohamed-ali-akir/Warehouse-Optimizer/releases/tag/v1.0.0
