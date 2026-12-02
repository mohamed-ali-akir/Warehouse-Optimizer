# Déployer sur Azure (Azure for Students)

Ce guide crée l'infrastructure avec Terraform, puis laisse GitHub Actions construire et déployer les
images à chaque merge sur `main`. **Aucun secret n'est stocké** : GitHub s'authentifie auprès d'Azure par
fédération OIDC (jetons de courte durée), et les Container Apps tirent les images avec une identité managée.

```mermaid
flowchart LR
  dev[git push / merge sur main] --> gha[GitHub Actions<br/>CI puis deploy.yml]
  gha -- OIDC, sans secret --> az[Azure]
  gha -- docker push --> acr[(Azure Container Registry)]
  subgraph cae[Container Apps Environment]
    web[ca-…-web<br/>nginx + Vue] -- /api --> api[ca-…-api<br/>FastAPI]
  end
  acr -- AcrPull<br/>identité managée --> cae
  cae -- logs JSON --> law[(Log Analytics)]
  user[Navigateur] --> web
```

## Coût estimé

| Ressource | SKU | Coût |
|---|---|---|
| Container Apps (2 apps) | Consumption, `min_replicas = 0` | **0 €** au repos ; franchise mensuelle gratuite de 180 000 vCPU-s, 360 000 Gio-s et 2 M de requêtes, largement suffisante pour une démo |
| Log Analytics | PerGB2018, rétention 30 j, plafond 0,1 Go/jour | ~0 € (5 Go/mois gratuits par compte de facturation) |
| Container Registry | Basic | **≈ 0,17 $/jour, soit environ 5 $/mois**, pris sur le crédit étudiant de 100 $ |
| Identité managée, groupe de ressources | — | gratuit |

**Total ≈ 5 $/mois**, entièrement couvert par le crédit Azure for Students. Pour tout arrêter :
`terraform destroy` (voir la fin du guide).

Limite connue : avec `min_replicas = 0`, la première requête après une période d'inactivité réveille
l'application (démarrage à froid de 10 à 30 s). Pour une démo en entretien, ouvrez l'URL une minute avant.

## Prérequis

- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) et [Terraform ≥ 1.6](https://developer.hashicorp.com/terraform/install)
- [GitHub CLI](https://cli.github.com/) (facultatif, pour créer les variables en ligne de commande)
- Docker, seulement si vous voulez pousser les premières images depuis votre poste (option B)

## 1. Se connecter et préparer Azure

```bash
az login
az account show --query "{abonnement:name, id:id}" -o table   # vérifier l'abonnement Azure for Students
export ARM_SUBSCRIPTION_ID=$(az account show --query id -o tsv)

# Fournisseurs de ressources (une seule fois par abonnement ; Terraform le fait aussi)
for ns in Microsoft.App Microsoft.ContainerRegistry Microsoft.ManagedIdentity Microsoft.OperationalInsights; do
  az provider register --namespace "$ns"
done
```

## 2. Créer l'infrastructure de base (1er `apply`)

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars
# Éditez terraform.tfvars : github_repository = "VOTRE-COMPTE/Warehouse-Optimizer"
terraform init
terraform plan -out tfplan
terraform apply tfplan
terraform output github_variables
```

Ce premier `apply` crée le groupe de ressources, Log Analytics, l'ACR, l'identité managée,
l'environnement Container Apps et l'application Entra ID fédérée avec GitHub. Les applications
elles-mêmes sont créées à l'étape 4, une fois les images disponibles.

> **Erreur `RequestDisallowedByAzure` ?** La politique de l'abonnement étudiant interdit la région :
> mettez `location = "swedencentral"` (ou `westeurope`, `northeurope`) dans `terraform.tfvars`.
>
> **Erreur lors de la création de l'application Entra ID (`Authorization_RequestDenied`) ?** Votre
> tenant (souvent celui de l'école) interdit de créer des applications. Mettez
> `create_github_oidc = false`, refaites `apply`, puis demandez à votre école une identité, ou utilisez
> l'option B ci-dessous pour déployer depuis votre poste. Le pipeline GitHub reste fonctionnel pour la CI.

## 3. Configurer GitHub et pousser les premières images

Créez les variables du dépôt (Settings › Secrets and variables › Actions › **Variables**) avec les
valeurs de `terraform output github_variables`, ou en ligne de commande :

```bash
terraform output -json github_variables | python3 -c "
import json, subprocess, sys
for k, v in json.load(sys.stdin).items():
    if v:  # AZURE_CLIENT_ID est vide si create_github_oidc = false : le déploiement reste sauté
        subprocess.run(['gh', 'variable', 'set', k, '--body', v], check=True)"
```

Ces identifiants (client, tenant, abonnement) **ne sont pas des secrets** : sans la fédération OIDC,
limitée à la branche `main` et à l'environnement GitHub `production` de votre dépôt, ils ne donnent
aucun accès.

**Option A, sans Docker en local (recommandée)** : lancez le workflow « Deploy » (onglet Actions ›
Deploy › Run workflow, ou mergez une PR dans `main`). Il exécute la CI, puis construit et pousse les
deux images avec le tag du commit. Comme les applications n'existent pas encore, il s'arrête là avec
une notice qui affiche le tag. Récupérez-le (il s'agit du SHA complet du commit construit) :

```bash
git fetch origin main
TAG=$(git rev-parse origin/main)   # ou copiez le tag affiché dans la notice du workflow
```

**Option B, depuis votre poste** :

```bash
ACR=$(terraform output -raw acr_name)
TAG=$(git rev-parse --short HEAD)
az acr login --name "$ACR"
# --platform : Container Apps exécute des images amd64 (indispensable sur Mac Apple Silicon)
docker build --platform linux/amd64 -f ../../docker/api.Dockerfile -t "$ACR.azurecr.io/warehouse-optimizer-api:$TAG" ../..
docker build --platform linux/amd64 -t "$ACR.azurecr.io/warehouse-optimizer-web:$TAG" ../../frontend
docker push "$ACR.azurecr.io/warehouse-optimizer-api:$TAG"
docker push "$ACR.azurecr.io/warehouse-optimizer-web:$TAG"
```

## 4. Créer les applications (2e `apply`)

```bash
LOGIN=$(terraform output -raw acr_login_server)
terraform apply \
  -var "api_image=$LOGIN/warehouse-optimizer-api:$TAG" \
  -var "web_image=$LOGIN/warehouse-optimizer-web:$TAG"
terraform output web_url    # l'interface
terraform output api_url    # l'API ; documentation sur <api_url>/docs
curl -fsS "$(terraform output -raw web_url)/api/health"
```

Ajoutez ensuite les deux lignes `api_image` / `web_image` dans `terraform.tfvars`, pour que les
prochains `apply` ne suppriment pas les applications. Terraform ignore ensuite les changements d'image :
c'est le pipeline qui déploie les nouvelles versions.

## 5. Déploiements suivants

Chaque merge sur `main` déclenche `deploy.yml` : CI complète (lint, types, tests, Terraform, build
Docker), push des images taguées avec le SHA du commit, `az containerapp update`, puis test de fumée sur
`/api/health`.

### Sans OIDC (`create_github_oidc = false`)

Le pipeline continue de vérifier le code (CI), mais le déploiement est sauté. Pour publier une nouvelle
version depuis votre poste : reconstruisez et poussez les images (option B, avec un nouveau `TAG`), puis
mettez à jour les applications. Un `terraform apply` ne suffit pas, car Terraform ignore les changements
d'image.

```bash
RG=$(terraform output -raw resource_group); LOGIN=$(terraform output -raw acr_login_server)
az containerapp update -n "$(terraform output -raw api_app_name)" -g "$RG" --image "$LOGIN/warehouse-optimizer-api:$TAG"
az containerapp update -n "$(terraform output -raw web_app_name)" -g "$RG" --image "$LOGIN/warehouse-optimizer-web:$TAG"
```

## Consulter les logs

```bash
RG=$(terraform output -raw resource_group)
az containerapp logs show -n "$(terraform output -raw api_app_name)" -g "$RG" --follow
```

Ou dans Log Analytics (portail › Logs), avec une requête KQL :

```kusto
ContainerAppConsoleLogs_CL
| where ContainerAppName_s endswith "-api"
| extend log = parse_json(Log_s)
| project TimeGenerated, status = log.status, path = log.path, duration_ms = log.duration_ms, request_id = log.request_id
| order by TimeGenerated desc
```

## Tout supprimer

```bash
cd infra/terraform
terraform destroy
```
