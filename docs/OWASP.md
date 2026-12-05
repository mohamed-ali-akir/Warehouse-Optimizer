# Audit de sécurité — OWASP Top 10 (2025)

| | |
|---|---|
| **Date** | 5 décembre 2026 |
| **Commit audité** | `9e1208f` (branche `main`), corrections sur la branche `vitrine/v5-audit-ia` |
| **Méthode** | Audit assisté par IA, relu par l'auteur. Lecture du code (API FastAPI, front Vue, nginx, Dockerfiles, Terraform, workflows GitHub Actions), puis outils : `pytest` (couverture 98 %), `ruff`, `mypy --strict`, `pip-audit` (dépendances Python figées par `uv.lock`), `npm audit` (`frontend/package-lock.json`), `actionlint`. |
| **Périmètre** | API publique sans authentification (démo : entrepôt **simulé**, données publiques), front statique servi par nginx, déploiement Azure Container Apps, CI/CD GitHub Actions. Aucune donnée personnelle, aucun compte utilisateur, aucune base de données. |

## Synthèse

| Catégorie | Gravité max. | État |
|---|---|---|
| A01 Contrôle d'accès défaillant | Moyenne | API publique par conception ; l'API est joignable sans passer par nginx (M2) |
| A02 Mauvaise configuration de sécurité | Moyenne | Pas de CSP ni de HSTS (M1) ; documentation d'API publique (F1) |
| A03 Chaîne d'approvisionnement logicielle | Moyenne | Actions des workflows existants épinglées par tag (M3) ; Swagger UI via CDN (F2), images de base par tag (F3), npm dev (F4) |
| A04 Défaillances cryptographiques | — | Rien à signaler : pas de secret applicatif ni de donnée sensible, TLS assuré par l'ingress Azure |
| A05 Injection | — | Rien à signaler : validation Pydantic stricte, `yaml.safe_load`, pas de SQL ni de shell, rendu Vue échappé |
| A06 Conception non sécurisée | ~~Élevée~~ → Moyenne | **H1 corrigé** (calculs lourds non bornés) ; reste la limite de débit par client (M4) |
| A07 Défaillances d'authentification | — | Sans objet : aucune authentification (choix assumé pour une démo sans donnée sensible) |
| A08 Intégrité des logiciels ou des données | Faible | Déploiement par OIDC sans secret ; images non signées ni attestées (F7) |
| A09 Journalisation et alerte | Faible | Logs JSON avec identifiant de requête ; aucune alerte configurée (F5) |
| A10 Mauvaise gestion des conditions exceptionnelles | ~~Élevée~~ → — | **H1 corrigé** ; erreurs 500 génériques, 503 sans chemin serveur |

**Bilan : 0 critique, 1 élevée (corrigée, avec test), 4 moyennes, 7 faibles.**

| Id | Gravité | Catégorie | Constat | État |
|---|---|---|---|---|
| H1 | Élevée | A06 / A10 | Calculs CPU non bornés sur `/optimize-route` et `/forecast` : déni de service à la portée d'un seul client | **Corrigé** |
| M1 | Moyenne | A02 | Pas de `Content-Security-Policy` ni de `Strict-Transport-Security` | Piste |
| M2 | Moyenne | A01 / A02 | L'API a un ingress public : nginx et ses en-têtes sont contournables | Piste |
| M3 | Moyenne | A03 | `ci.yml` et `deploy.yml` utilisent des actions épinglées par tag, pas par SHA | Piste |
| M4 | Moyenne | A06 | Pas de limite de débit par client | Piste |
| F1 | Faible | A02 | `/docs`, `/redoc`, `/openapi.json` publics en production | Accepté (démo) |
| F2 | Faible | A03 | Swagger UI et ReDoc chargés depuis `cdn.jsdelivr.net` sans SRI | Piste |
| F3 | Faible | A03 | Images Docker de base épinglées par tag, pas par digest | Piste |
| F4 | Faible | A03 | 5 vulnérabilités « moderate » npm en **dev** uniquement | Piste |
| F5 | Faible | A09 | Aucune alerte sur les 5xx ou les 503 « serveur occupé » | Piste |
| F6 | Faible | A01 | Rôle `Contributor` du pipeline sur le groupe de ressources | Accepté (D15) |
| F7 | Faible | A08 | Images poussées sans signature ni attestation de provenance | Piste |

## Détail par catégorie

### A01 — Contrôle d'accès défaillant

**Ce qui protège**
- Aucune ressource privée : toutes les routes sont en lecture ou en calcul sur des données simulées
  (`src/warehouse_optimizer/api/routes.py`). Pas d'accès au système de fichiers piloté par
  l'utilisateur : les chemins (`warehouse_config`, `results_dir`) viennent de la configuration
  serveur (`api/settings.py:20-21`), jamais d'une requête.
- CORS désactivé par défaut, activé seulement pour les origines listées, sans `credentials`
  (`api/app.py:126-132`).
- Déploiement : registre sans compte admin, images tirées par identité managée `AcrPull`
  (`infra/terraform/main.tf:34-55`) ; fédération OIDC limitée à `main` et à l'environnement
  `production` (`infra/terraform/github_oidc.tf`).

**Ce qui manque**
- **M2 (moyenne)** — `azurerm_container_app.api` a `external_enabled = true`
  (`infra/terraform/main.tf:84-85`) : l'API est joignable directement, sans les en-têtes de
  sécurité ni les limites que l'on mettrait dans nginx. *Piste* : `external_enabled = false`
  (ingress interne à l'environnement) et `API_UPSTREAM` vers le FQDN interne ; vérifier par
  `terraform validate` puis un test de fumée (l'URL directe de l'API doit être injoignable).
- **F6 (faible)** — le pipeline a `Contributor` sur le groupe de ressources
  (`infra/terraform/variables.tf`, `github_deploy_role`) ; le compromis est documenté
  (`docs/DECISIONS.md`, D15). *Piste* : rôle personnalisé limité à `Microsoft.App/containerApps/*`.

**Contrôle automatique** : `terraform validate` (CI, job `terraform`) ; revue IA des PR
(`.github/workflows/audit-ia.yml`).

### A02 — Mauvaise configuration de sécurité

**Ce qui protège**
- nginx : `server_tokens off`, `X-Content-Type-Options`, `X-Frame-Options: DENY`,
  `Referrer-Policy`, répétés dans `location /assets/` (`frontend/nginx/default.conf.template:7-11,
  40-47`).
- Conteneurs non root : utilisateur `app` (uid 10001) pour l'API (`docker/api.Dockerfile:21,31`),
  `nginx-unprivileged` pour le front (`frontend/Dockerfile:14`) ; images multi-étapes sans
  compilateur ni `uv` au runtime.
- `.dockerignore` exclut `.env`, `.git`, `tests`, `infra` ; `.gitignore` exclut `.env`, `*.tfvars`,
  `kaggle.json`, `*.pem`, `*.key`. `.env.example` ne contient aucune valeur secrète.
- En-tête `X-Forwarded-Prefix` validé par une expression régulière stricte avant d'être injecté dans
  la documentation (`api/app.py:36-42`), testé par `test_docs_work_behind_the_api_prefix`
  (`tests/api/test_api.py:45`).

**Ce qui manque**
- **M1 (moyenne)** — pas de `Content-Security-Policy` ni de `Strict-Transport-Security` dans
  `frontend/nginx/default.conf.template`. *Piste* : `Content-Security-Policy "default-src 'self';
  img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"` sur `/` et
  `/assets/`, une politique distincte pour `/api/docs` (Swagger UI) ; HSTS `max-age=31536000`.
  Contrôle : un test du conteneur (`curl -I` en CI) ou une analyse ZAP *baseline*.
- **F1 (faible)** — Swagger UI, ReDoc et le schéma OpenAPI sont publics (`api/app.py:45-67`).
  C'est voulu pour la vitrine ; *piste* : un réglage `WO_DOCS_ENABLED` pour les couper.

**Contrôle automatique** : tests `tests/api/test_api.py` ; `docker compose config -q` (CI) ; à
ajouter : ZAP *baseline* sur l'image construite.

### A03 — Défaillances de la chaîne d'approvisionnement logicielle

**Ce qui protège**
- Dépendances Python figées et hachées par `uv.lock`, installées avec `uv sync --frozen` (CI et
  `docker/api.Dockerfile:11,13`) ; `uv` lui-même figé (`docker/api.Dockerfile:6`).
- Front : `package-lock.json` et `npm ci` (CI et `frontend/Dockerfile:9`).
- Dependabot sur `uv`, `npm`, Docker, GitHub Actions et Terraform (`.github/dependabot.yml`).
- Le nouveau workflow `audit-ia.yml` épingle ses deux actions par SHA de commit.
- `pip-audit` sur les dépendances de production : **aucune vulnérabilité connue** ;
  `npm audit --omit=dev` : **0 vulnérabilité**.

**Ce qui manque**
- **M3 (moyenne)** — `ci.yml` et `deploy.yml` référencent les actions par tag (`actions/checkout@v7`,
  `astral-sh/setup-uv@v7`, `docker/build-push-action@v6`, `azure/login@v2`…). Un tag peut être
  déplacé ; `deploy.yml` a `id-token: write` et pousse dans l'ACR. *Piste* : épingler par SHA avec
  le tag en commentaire (Dependabot sait les mettre à jour). Ces workflows n'ont pas été modifiés
  dans cette passe. Contrôle : `zizmor` ou `actionlint` + règle « unpinned-uses » en CI.
- **F2 (faible)** — `get_swagger_ui_html` / `get_redoc_html` chargent leurs scripts depuis
  `cdn.jsdelivr.net` (version majeure non figée, sans SRI) (`api/app.py:57-67`). *Piste* : passer
  `swagger_js_url` / `redoc_js_url` vers une version figée, ou servir `swagger-ui-dist` en local.
- **F3 (faible)** — images de base par tag (`python:3.13-slim`, `node:22-alpine`,
  `nginxinc/nginx-unprivileged:1.31-alpine`). *Piste* : `@sha256:…` (mis à jour par Dependabot).
- **F4 (faible)** — `npm audit` : 5 vulnérabilités *moderate* dans l'outillage de **dev**
  (`minimatch`/`glob`, via `editorconfig`), sans correctif amont ; rien n'est livré dans l'image.
  *Piste* : `overrides` npm quand un correctif existe ; `npm audit --omit=dev` en CI.

**Contrôle automatique** : Dependabot ; à ajouter en CI : `pip-audit`, `npm audit --omit=dev`,
Gitleaks.

### A04 — Défaillances cryptographiques

**Ce qui protège** : l'application ne stocke ni mot de passe, ni jeton, ni donnée personnelle. Le
TLS est terminé par l'ingress Azure Container Apps ; nginx joint l'API en HTTPS avec SNI
(`frontend/nginx/default.conf.template:21-24`, `infra/terraform/main.tf:179`). Déploiement par
OIDC : aucun secret Azure stocké dans GitHub (`.github/workflows/deploy.yml:61-66`). Les identifiants
Kaggle (facultatifs) restent dans l'environnement local, jamais dans le dépôt
(`scripts/download_m5.py`, `.env.example:17-21`).

**Ce qui manque** : rien de notable (HSTS : voir M1).

**Contrôle automatique** : à ajouter : Gitleaks sur l'historique en CI.

### A05 — Injection

**Ce qui protège**
- Toutes les entrées passent par des modèles Pydantic bornés : `order_id` au motif
  `^CMD-\d{6}$`, `seed` 0–10 000, `location_ids` ≤ 500 éléments de 32 caractères,
  `methods` dans une énumération, `time_limit_ms` ≤ 5 000 (`api/schemas.py:79-89`) ; `series_id`
  ≤ 64 caractères, `source` et `model` en `Literal` (`api/schemas.py:141-148`) ; hypothèses
  d'effectif bornées avec `extra="forbid"` (`forecast/staffing.py:26-39`).
- YAML lu par `yaml.safe_load` (`warehouse/layout.py:128`, `forecast/config.py:88`) ; aucun
  `eval`, `pickle`, `subprocess` ni SQL dans `src/`.
- Extraction de l'archive M5 limitée à une liste blanche de noms (pas de *zip slip*)
  (`scripts/download_m5.py:113-118`).
- Logs : JSON sérialisé par `json.dumps` (`api/logging.py:29`), pas d'injection de lignes ;
  `X-Request-ID` filtré par `[A-Za-z0-9._-]{1,64}` (`api/app.py:35,75`), testé par
  `test_request_id_is_generated_or_sanitised` (`tests/api/test_api.py:25`).
- Front : rendu Vue échappé, aucun `v-html` ni `innerHTML` ; appels API en chemins relatifs
  (`frontend/src/api/client.ts:13`).

**Ce qui manque** : rien de notable.

**Contrôle automatique** : tests paramétrés `test_optimize_route_errors` et `test_forecast_errors`
(422 sur entrées invalides) ; `eslint` + `vue-tsc` ; à ajouter : Semgrep (`p/python`,
`p/owasp-top-ten`).

### A06 — Conception non sécurisée

**H1 (élevée, corrigée)** — *Calculs lourds non bornés.* `/optimize-route` lance OR-Tools jusqu'à
5 s par requête avec un rappel Python qui garde le GIL (`routing/ortools_tsp.py:30-42`) ;
`/forecast` peut entraîner LightGBM et un backtest. Ces routes synchrones tournent dans le pool de
threads de Starlette (40 threads), tout comme `/health`. Quelques dizaines de requêtes en parallèle
d'un seul client anonyme saturaient le CPU (1 vCPU, une réplique) et le pool : la sonde de santé
ne répondait plus et Azure redémarrait le conteneur en boucle.
- **Correction** : un sémaphore borné (`WO_MAX_CONCURRENT_COMPUTATIONS`, 2 par défaut) protège les
  deux routes ; sans emplacement libre, la réponse est immédiate : **503** avec `Retry-After: 5`
  et un message clair, au lieu d'une file d'attente (`api/routes.py:65-81,182,267`,
  `api/app.py:125`, `api/settings.py:27`). L'emplacement est libéré même si la requête échoue.
- **Test** : `test_heavy_endpoints_are_rejected_when_all_compute_slots_are_busy`
  (`tests/api/test_api.py:169`), écrit avant la correction : emplacements occupés → 503 sur les deux
  routes, `/health` toujours à 200, libération après une 404 ; `test_max_concurrent_computations_is_positive`
  (`tests/api/test_api.py:193`).

**Ce qui protégeait déjà** : caches bornés (`lru_cache` de taille fixe, `api/routes.py:84,89`),
horizons d'entraînement limités à 5 paliers pour qu'un client ne force pas un réentraînement par
requête (`api/routes.py:51`), `max_locations` et `max_order_index` (`api/settings.py:24-25`).

**Ce qui manque**
- **M4 (moyenne)** — pas de limite de débit par client : un client peut encore occuper en
  permanence les emplacements de calcul (les autres reçoivent des 503). *Piste* : `limit_req_zone`
  par IP dans nginx sur `/api/optimize-route` et `/api/forecast` (après M2, sinon contournable),
  ou une règle de l'ingress Azure.

**Contrôle automatique** : tests ci-dessus (CI, job `python`).

### A07 — Défaillances d'authentification

Sans objet : l'application n'a ni compte, ni session, ni jeton. C'est un choix de conception pour une
démo publique sur des données simulées ou publiques. Si une authentification était ajoutée
(par exemple pour réserver les calculs lourds), ce chapitre serait à rouvrir.

**Contrôle automatique** : revue IA des PR (signale l'ajout de routes sensibles).

### A08 — Défaillances d'intégrité des logiciels ou des données

**Ce qui protège** : le déploiement réutilise la CI complète avant tout push (`deploy.yml:20-21,43`) ;
environnement GitHub `production` ; images taguées par SHA de commit (`deploy.yml:57,79,88`) ;
désérialisation sûre uniquement (JSON, `yaml.safe_load`) ; les résultats de benchmark lus par
l'API sont des fichiers du dépôt, validés (`api/routes.py:94-100`).

**Ce qui manque**
- **F7 (faible)** — images poussées sans signature ni attestation. *Piste* :
  `actions/attest-build-provenance` ou `provenance: mode=max` + `sbom: true` dans
  `docker/build-push-action`.

**Contrôle automatique** : CI obligatoire avant déploiement (`workflow_call`).

### A09 — Défaillances de journalisation et d'alerte

**Ce qui protège** : une ligne JSON par requête (méthode, chemin, statut, durée, identifiant de
requête propagé dans `X-Request-ID`) (`api/app.py:70-93`) ; pile d'erreur journalisée côté serveur
avec le même identifiant (`api/app.py:82`) ; refus « serveur occupé » journalisés en `warning`
(`api/routes.py:73`) ; logs centralisés dans Log Analytics avec quota journalier
(`infra/terraform/main.tf:23-31`). Test : `test_json_log_format`.

**Ce qui manque**
- **F5 (faible)** — aucune alerte. *Piste* : `azurerm_monitor_scheduled_query_rules_alert_v2` sur
  le taux de 5xx et de 503 « serveur occupé », et sur les redémarrages de réplique.

**Contrôle automatique** : `test_json_log_format`, `test_internal_error_is_a_generic_500`.

### A10 — Mauvaise gestion des conditions exceptionnelles

**Ce qui protège** : toute exception non prévue donne une 500 générique
`{"detail": "erreur interne", "request_id": …}`, sans détail interne (`api/app.py:80-83`), testé par
`test_internal_error_is_a_generic_500` (`tests/api/test_api.py:244`) ; jeu M5 absent → 503 sans
chemin serveur (`api/routes.py:245-247,290-292`), testé par `test_m5_not_downloaded_gives_503`
(`tests/api/test_api.py:258`) ; configuration invalide → échec au démarrage (`api/app.py:100-105`) ;
fichiers de résultats illisibles → `None` puis 404 (`api/routes.py:94-100`).

**Ce qui manque** : l'épuisement de ressources n'était pas géré (H1, corrigé : refus rapide
avec 503 plutôt que dégradation silencieuse).

**Contrôle automatique** : tests ci-dessus.

## OWASP Top 10 for LLM Applications (2025)

L'**application** n'appelle aucun LLM : cette section ne la concerne pas. En revanche, le workflow
`.github/workflows/audit-ia.yml` envoie le diff de chaque PR à Claude ; ses risques sont traités
ainsi :

| Risque | Mesure dans `audit-ia.yml` |
|---|---|
| LLM01 Injection de prompt | Le prompt déclare le contenu de la PR non fiable ; l'agent n'a que `Read`, `Grep`, `Glob` (Bash, écriture et web interdits) ; `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `.mcp.json` et les dossiers `.claude/` apportés par la PR sont supprimés de l'espace de travail **à toute profondeur** avant la revue (ils restent visibles dans le diff). |
| LLM02 Divulgation d'informations sensibles | Dépôt public : le code envoyé l'est déjà. Aucun identifiant git dans l'espace de travail (`persist-credentials: false`). **Nuance** : les jetons (`CLAUDE_CODE_OAUTH_TOKEN`, jeton GitHub) ne sont pas dans les fichiers du dépôt mais restent dans l'**environnement du processus** de l'action ; un agent capable de lire `/proc/<pid>/environ` pourrait les exfiltrer dans son commentaire. D'où l'interdiction `Read(//proc/**)` et `Read(//sys/**)` (deux barres = chemin absolu ; avec une seule, la règle serait relative au projet), `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1` (sous-processus sans les jetons), `--permission-mode dontAsk` (aucun outil hors liste autorisée), l'absence de Bash et le refus de publier un commentaire contenant un motif de jeton (`sk-ant-`, `ghp_`, `ghs_`, `gho_`, `github_pat_`). *Piste* : Gitleaks avant la revue, pour ne pas transmettre un secret ajouté par erreur. |
| LLM05 Traitement de sortie non sécurisé | Sortie imposée par un schéma JSON strict (`--json-schema`, `additionalProperties: false`), revalidée par `jq` dans une étape shell ; le commentaire est construit par `jq` à partir de fichiers et publié par `gh api --input`, jamais interpolé dans un script. |
| LLM06 Autonomie excessive | Jeton GitHub limité à `contents: read` + `pull-requests: write` ; pas d'`id-token` ; l'agent ne publie rien lui-même et ne peut rien pousser. |
| LLM10 Consommation non bornée | `--max-turns 30`, `timeout-minutes: 20`, une exécution par PR (`concurrency`), PR en brouillon et de forks ignorées. |

### Revue IA des PR : ce que l'agent peut et ne peut pas faire

| L'agent **peut** | L'agent **ne peut pas** |
|---|---|
| Lire les fichiers du dépôt à la tête de la PR (`Read`, `Grep`, `Glob`) | Exécuter une commande : ni Bash, ni `git`, ni `gh` (le diff `.audit-ia/pr.diff`, la liste `.audit-ia/pr.stat` et le journal `.audit-ia/pr.log` sont préparés avant lui par une étape shell) |
| Lire `docs/OWASP.md` pour croiser ses constats | Lire `/proc` ni `/sys` (où se trouvent les variables d'environnement, donc les jetons) |
| Rendre un JSON conforme au schéma (`critical`, `high`, `medium`, `low`, `summary_markdown`) | Écrire ou modifier un fichier, pousser, publier un commentaire, accéder au web, lancer un sous-agent |
| | Être piloté par une configuration d'agent apportée par la PR (supprimée à toute profondeur avant la revue) |
| | Suivre un lien symbolique apporté par la PR (tous les liens symboliques sont supprimés de l'espace de travail avant la revue) |

Le workflow est **fail-closed** : sortie absente, vide ou hors schéma ⇒ le job échoue ; constat
critique ⇒ le job échoue. Un seul commentaire de synthèse est publié ou mis à jour par une étape
shell, repéré par le marqueur `<!-- audit-ia -->`. Aucun texte de la PR (titre, corps, nom de
branche) n'est interpolé dans un bloc `run:`.
Les mentions `@` du texte du modèle sont neutralisées (`gsub("@"; "@\u200b")`) avant publication,
pour ne notifier personne.

**Contrôle automatique** : `actionlint` et `yaml.safe_load` sur le workflow ; `bash -n` sur chaque
bloc `run:` (5 blocs) et test du programme `jq` sur une sortie piégée (backticks, apostrophes,
`$(`, mention `@user`) lors de la rédaction.

## Historique

| Date | Commit | Changement |
|---|---|---|
| 2026-12-05 | `9e1208f` | Premier audit OWASP Top 10 (2025) ; correction de H1 ; ajout de la revue IA des PR. |
| 2026-12-05 | `8ff608c` | Revue IA durcie : configuration d'agent retirée à toute profondeur, lecture de `/proc` interdite, sortie validée (fail-closed) ; LLM02 nuancé (jetons dans l'environnement du processus). |
| 2026-12-05 | (ce commit) | Durcissement final : règles `Read(//proc/**)` et `Read(//sys/**)` en chemin absolu, `--permission-mode dontAsk`, `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB`, refus de publier un commentaire contenant un motif de jeton. |
| 2026-12-05 | (ce commit) | Suppression des liens symboliques apportés par la PR avant la revue ; mentions `@` neutralisées dans le commentaire publié ; `bash -n` et `yaml.safe_load` vérifiés. |
