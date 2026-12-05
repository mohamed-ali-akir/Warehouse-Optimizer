# Décisions techniques

Chaque décision suit le même format : **contexte**, **décision**, **alternatives écartées** et
**conséquences**. Elles sont regroupées par domaine.

---

## 1. Optimisation des trajets

### D1 — Entrepôt à un bloc et distance en formule fermée

- **Contexte** : il faut une distance qui respecte les allées, puisqu'un préparateur ne traverse pas un
  rayonnage.
- **Décision** : l'entrepôt est un bloc d'allées parallèles, avec une allée transversale à l'avant et
  une à l'arrière. Entre deux allées différentes, la distance vaut |Δx| + min(détour par l'avant, détour
  par l'arrière). Dans une même allée, c'est |Δy|. Cette formule est exacte : passer par deux allées
  transversales différentes n'est jamais plus court.
- **Alternatives** :
  - un graphe général avec Dijkstra (networkx) : plus flexible, mais plus lent, et inutile pour ce
    modèle ;
  - la distance euclidienne : fausse, car elle traverse les racks.
- **Conséquences** : le calcul est vectorisé avec numpy (matrice 41 × 41 en quelques microsecondes) et
  testé : symétrie, inégalité triangulaire, chemins qui restent dans les allées. Les entrepôts
  multi-blocs sont hors périmètre (voir les limites du README).

### D2 — Le S-shape est une politique, pas un ordre de visite

- **Contexte** : le S-shape est l'heuristique de référence du terrain. Le préparateur parcourt chaque
  allée contenant un article d'un bout à l'autre, en alternant le sens.
- **Décision** : la distance du S-shape est mesurée sur son trajet réel, avec des allées traversées
  entièrement et un aller-retour dans la dernière allée quand leur nombre est impair. On garde le
  meilleur des deux sens de balayage.
- **Alternative écartée** : évaluer l'ordre de visite du S-shape avec le plus court chemin. Le résultat
  serait meilleur que ce que fait vraiment un préparateur, ce qui fausserait la comparaison.
- **Conséquences** : le gain d'OR-Tools face au S-shape (−13,9 %) est un chiffre honnête. C'est lui,
  plus que le gain face à l'ordre de la commande, qui mesure l'apport de l'algorithme.

### D3 — OR-Tools pour le problème du voyageur de commerce

- **Contexte** : ordonner 3 à 40 prélèvements revient à résoudre un TSP, qui est NP-difficile.
- **Décision** : Google OR-Tools, avec une première solution par *path cheapest arc* (gloutonne), puis
  une amélioration par *guided local search* pendant 100 ms par commande.
- **Alternatives** :
  - 2-opt maison : instructif, mais moins bon et à maintenir soi-même ;
  - LKH-3 : excellent, mais binaire externe et licence restrictive ;
  - programmation linéaire en nombres entiers (PuLP, Gurobi) : exacte mais lente, et Gurobi est
    payant ;
  - algorithme génétique : réglages délicats, résultats moins stables.
- **Conséquences** : OR-Tools est gratuit, maintenu et utilisé dans l'industrie. Il atteint l'optimum
  sur 100 % des commandes de 10 lignes ou moins (voir D4). En contrepartie, l'image Docker est plus
  lourde et chaque calcul prend 100 ms, ce qui reste acceptable pour une requête interactive.

### D4 — Held-Karp comme vérité terrain

- **Contexte** : sans optimum connu, on ne peut pas savoir si un solveur est bon.
- **Décision** : une programmation dynamique exacte, Held-Karp en O(n²·2ⁿ), calcule l'optimum des
  petites commandes (jusqu'à 12 lignes ; le benchmark l'utilise pour celles de 10 lignes ou moins,
  soit 564 commandes). Le benchmark mesure l'écart d'OR-Tools et du S-shape à cet optimum.
- **Alternative écartée** : la force brute (n!), impraticable au-delà de 9 points.
- **Conséquences** : la qualité de la solution est **prouvée** sur les petites commandes, et pas
  seulement supposée.

### D5 — Batching heuristique

- **Décision** : on prend la commande la plus ancienne comme graine, puis on lui ajoute les commandes
  d'une fenêtre qui partagent le plus d'allées avec elle (similarité de Jaccard). On compare au
  regroupement FCFS (premier arrivé, premier servi).
- **Alternative écartée** : un regroupement optimal (clustering + VRP), hors du périmètre « optionnel ».
- **Conséquences** : la distance par commande baisse de 63,7 %. Le chiffre ne tient pas compte de la
  capacité du chariot ni du tri des articles en fin de tournée.

---

## 2. Prévision de la demande

### D6 — Jeu réel Online Retail II par défaut, synthétique et M5 en option

- **Contexte** : le projet doit fonctionner sans compte ni téléchargement, et ses chiffres de prévision
  doivent être crédibles. Un jeu synthétique ne mesure que la capacité d'un modèle à retrouver les
  règles du générateur.
- **Décision** : par défaut, le jeu public **Online Retail II** (UCI, CC BY 4.0) : les lignes de facture
  d'un e-commerçant britannique, comptées par jour en deux séries (Royaume-Uni, international). Une
  ligne de facture correspond à une ligne à préparer. L'agrégat pèse 43 ko : il est inclus dans le
  paquet, et `scripts/build_online_retail.py` le reconstruit depuis la source officielle (HTTPS seul,
  redirections comprises, taille plafonnée, somme SHA-256 épinglée, contrôle du nombre de lignes
  brutes). Le calendrier (samedis, fériés anglais, Pâques, fermeture de fin d'année)
  est codé, car il est connu à l'avance ; un test vérifie qu'il explique tous les jours de l'historique
  sauf un samedi travaillé. Le générateur synthétique (`--source synthetic`) et M5 (`--source m5`)
  restent disponibles.
- **Alternatives** :
  - M5 par défaut : 450 Mo, compte Kaggle obligatoire, licence de compétition ;
  - Online Retail (première version, 1 an) : trop court pour un an d'apprentissage plus 6 mois de test ;
  - téléchargement au premier lancement : l'API et la CI dépendraient du réseau.
- **Conséquences** : sur ces données réelles, LightGBM ne bat pas la moyenne saisonnière (voir D7),
  ce que le README indique. Le dernier jour de l'extrait (arrêté à midi) est retiré.

### D7 — LightGBM global avec variables calendaires

- **Décision** :
  - **un seul modèle** pour toutes les séries ;
  - des variables calendaires (jour de semaine, mois, fériés, événements, promotions connues à
    l'avance) ;
  - des lags au moins égaux à l'horizon ;
  - une cible rapportée au niveau récent de la série.
- **Alternatives** :
  - ARIMA ou SARIMA par série : un modèle par série, gère mal les fériés mobiles et les variables
    externes ;
  - Prophet : dépendance lourde, moins précis en général sur ce type de données ;
  - réseau de neurones (LSTM) : beaucoup de données nécessaires, réglage long, peu interprétable.
- **Conséquences** : sur le jeu synthétique, la MAE est divisée par 2 par rapport au modèle naïf ; sur
  Online Retail II, LightGBM fait légèrement moins bien que le naïf (MAE 283 contre 279) et la moyenne
  saisonnière gagne (260). Deux ans d'historique ne suffisent pas à ce modèle. L'entraînement prend environ
  1 s, assez peu pour une requête d'API. Le modèle est déterministe (graine, un seul thread).

### D8 — Validation à origine glissante et métriques

- **Décision** : 12 coupures successives. À chaque coupure, on entraîne sur le passé et on teste sur
  les 14 jours suivants. Les métriques sont la MAE (lisible en lignes, donc en préparateurs), la RMSE
  (qui pénalise les grosses erreurs), la MAPE calculée sans les jours fermés et la WAPE.
- **Alternatives écartées** :
  - une validation croisée aléatoire : elle mélange passé et futur, et ses scores sont trop optimistes ;
  - une MAPE seule : non définie quand la valeur réelle vaut 0, ce qui est le cas les dimanches.
- **Conséquences** : un test automatique vérifie qu'en modifiant les valeurs futures, la prévision ne
  change pas. Les modèles de référence prévoient eux aussi 0 un jour connu comme fermé, pour une
  comparaison équitable.

### D9 — De la prévision à l'effectif

- **Décision** : préparateurs = ⌈ lignes × (1 + marge) / (lignes par heure × heures par poste) ⌉, avec
  un minimum d'un préparateur un jour ouvert. Les paramètres viennent de `configs/forecast.yaml` et
  sont modifiables depuis l'interface.
- **Alternative écartée** : l'arrondi classique, qui laisserait des commandes non préparées.

---

## 3. Application

### D10 — FastAPI, Vue 3 et proxy `/api`

- **API** : FastAPI génère la validation et la documentation OpenAPI à partir des types Pydantic.
  Flask demanderait plus de code ; Django REST est trop lourd pour 7 endpoints.
- **Front** : Vue 3 avec la Composition API et TypeScript strict. Les types sont calqués sur les
  schémas Pydantic.
- **Proxy** : le front appelle toujours `/api`. En développement, c'est le proxy de Vite qui relaie ;
  en production, c'est nginx, dont la cible vient de la variable `API_UPSTREAM`. On a ainsi une seule
  image pour le local et Azure, sans CORS ni URL figée au build. Le proxy envoie `X-Forwarded-Prefix`,
  pour que Swagger UI fonctionne sous `/api/docs`.

### D11 — Robustesse de l'API

- **Entrées bornées** : taille des listes, graine, horizon, temps OR-Tools. Les modèles de prévision
  ne sont entraînés que pour 5 horizons standard (7, 14, 28, 42 et 60 jours), puis tronqués : un client
  ne peut donc pas forcer un réentraînement à chaque requête.
- **Erreurs typées** : 404, 422, 503, et un 500 générique accompagné d'un `request_id`. Le détail
  n'apparaît que dans les logs.
- **Logs JSON** : une ligne par requête, directement exploitable dans Log Analytics.

---

## 4. Conteneurs, cloud et livraison

### D12 — Docker multi-étapes, non-root

- **API** : construction du virtualenv avec `uv`, puis copie dans `python:3.13-slim`, avec `libgomp1`
  pour LightGBM.
- **Front** : build avec Node, puis service par `nginx-unprivileged`.
- **Points communs** : utilisateurs non-root, healthchecks. `docker-compose.yml` lance tout avec une
  seule commande.
- **Conséquence** : l'image de l'API pèse environ 900 Mo à cause d'OR-Tools et de LightGBM. On pourrait
  l'alléger en séparant le service de prévision.

### D13 — Azure Container Apps plutôt qu'AKS ou App Service

| Critère | Container Apps | AKS | App Service |
|---|---|---|---|
| Exploitation | aucune (serverless) | cluster, nœuds, mises à jour | faible |
| Coût au repos | **0 €** (`min_replicas = 0`) | nœuds payés en permanence (≥ 30 €/mois) | plan payant dès le niveau B1 |
| Conteneurs, révisions, HTTPS | oui | oui (à configurer) | oui |
| Pertinence pour 2 conteneurs sans état | **forte** | surdimensionné | correcte |

**Conséquence** : la première requête après inactivité subit un démarrage à froid de 10 à 30 s. AKS
deviendrait pertinent avec des dizaines de services ou des besoins réseau spécifiques.

### D14 — Registre : ACR Basic

- **Contexte** : le prompt demande un ACR. C'est la seule ressource payante, à environ 5 $/mois.
- **Décision** : le SKU Basic (le moins cher), sans compte admin. Les Container Apps tirent les images
  avec une identité managée qui a le rôle `AcrPull`.
- **Alternative** : GitHub Container Registry, gratuit, mais hors Azure. Il demanderait de stocker un
  jeton d'accès dans Container Apps. Cette option reste possible si le crédit étudiant est épuisé.
- **Log Analytics** : rétention de 30 jours (incluse dans le tarif) et plafond d'ingestion de
  0,1 Go/jour, pour qu'aucune boucle de logs ne puisse générer de coût.

### D15 — Terraform et OIDC, aucun secret

- **Décision** : Terraform décrit toute l'infrastructure. GitHub Actions s'authentifie par
  **fédération OIDC**, limitée à la branche `main` et à l'environnement `production`.
- **Alternatives écartées** :
  - Bicep : natif Azure, mais Terraform est plus répandu et réutilisable sur d'autres clouds ;
  - un secret de service principal dans GitHub : il expire, peut fuiter et doit être renouvelé.
- **Compromis** : le pipeline a le rôle `Contributor` **sur le seul groupe de ressources du projet**
  (variable `github_deploy_role`), plus `AcrPush`. Un rôle personnalisé limité à
  `Microsoft.App/containerApps/*` serait plus strict, mais le rôle intégré évite des erreurs de
  permissions difficiles à diagnostiquer sur un compte étudiant.
- **Premier déploiement en deux temps** : un premier `apply` crée le socle, puis le pipeline pousse les
  images, puis un second `apply` crée les applications. Ensuite, Terraform ignore les changements
  d'image : le pipeline déploie avec des tags égaux au SHA du commit.

### D16 — CI/CD

- **CI** : sur chaque PR, Python, front, Terraform (`fmt` et `validate`) et build des images.
- **Déploiement** : sur `main`, la CI est réutilisée, puis viennent le push des images, la mise à jour
  des applications et un test de fumée sur `/api/health`.
- **Sans configuration Azure**, le déploiement est sauté avec un message, sans échec.

---

## 5. Méthode de travail

### D17 — Une PR par phase, sur des branches empilées

- **Décision** : les branches `phase-1-simulation` à `phase-6-docs` partent chacune de la précédente.
  Chaque PR cible la branche précédente, pour que son diff ne montre que sa phase. On merge dans
  l'ordre avec « Create a merge commit ».
- **Qualité** : chaque phase passe `make check` (seuil de couverture à 80 %), une revue de code
  automatisée et un relecteur indépendant. Les corrections issues des revues sont tracées dans les PR
  et dans `SPEC.md`.
