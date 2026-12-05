# Héberger une démo gratuite

Ce guide met en ligne l'API et le frontend à partir des images publiées sur **ghcr.io**, sans Azure
et sans carte bancaire. Azure (Terraform, ≈ 5 $/mois) reste l'option payante : voir
[DEPLOIEMENT.md](DEPLOIEMENT.md).

> Les offres gratuites changent : vérifiez les limites sur le site de l'hébergeur avant de commencer.
> Aucun compte n'est créé par le dépôt ; c'est à vous de le faire.

## Les images

Chaque tag `vX.Y.Z` déclenche `.github/workflows/release.yml`, qui publie :

- `ghcr.io/mohamed-ali-akir/warehouse-optimizer-api` (port 8000, santé : `/health`)
- `ghcr.io/mohamed-ali-akir/warehouse-optimizer-web` (nginx, port 8080, santé : `/healthz`)

Étiquettes : `1.0.0`, `1.0` et `latest`. Les paquets ghcr.io sont **privés** à la première publication.
Pour que l'hébergeur les tire sans identifiants : GitHub → profil → *Packages* → chaque paquet →
*Package settings* → *Change visibility* → **Public**.

Le frontend sert l'interface et relaie `/api/*` vers l'API : seule la variable `API_UPSTREAM` (URL
publique de l'API, avec `https://`, sans `/` final) est à renseigner.

## Comparaison de deux options gratuites

| | **Render** (recommandé) | **Google Cloud Run** |
|---|---|---|
| Carte bancaire | Non pour l'offre gratuite | Oui (compte de facturation) |
| Images ghcr.io publiques | Directement | Non : il faut un dépôt Artifact Registry « distant » qui relaie ghcr.io |
| Configuration versionnée | `render.yaml` à la racine | Commandes `gcloud` |
| Démarrage à froid | Oui, 30 à 60 s après ~15 min d'inactivité | Oui, quelques secondes |
| Mémoire gratuite | 512 Mo | Réglable (1 Gio conseillé pour LightGBM / OR-Tools) |
| Risque de facture | Aucun sur l'offre gratuite | Possible si le quota gratuit est dépassé |
| Effort | Faible | Moyen |

**Recommandation : Render.** Pas de carte, pas de registre intermédiaire, et le `render.yaml` fourni
décrit les deux services. Contrepartie : le réveil est lent. Ouvrez l'URL une minute avant une
présentation, ou consultez d'abord `/api/health` pour réveiller l'API.

## Pas à pas avec Render

1. **Publier les images.** Après fusion sur `main`, posez le tag (`git tag v1.0.0 && git push origin v1.0.0`).
   Attendez la fin du workflow *Release*, puis passez les deux paquets en **Public** (voir plus haut).
2. **Créer le compte** sur render.com (connexion avec GitHub, sans carte).
3. **Créer le blueprint** : *New* → *Blueprint* → choisir ce dépôt (branche `main`). Render lit `render.yaml`
   et propose les deux services `warehouse-optimizer-api` et `warehouse-optimizer-web`.
4. **Renseigner la variable demandée** : `API_UPSTREAM` = l'URL publique de l'API. Elle est de la forme
   `https://warehouse-optimizer-api.onrender.com` (le nom exact s'affiche sur la page du service API ;
   s'il diffère, corrigez la variable dans *Environment* du service web).
5. **Valider** : *Apply*. Render tire les images et démarre les services.
6. **Vérifier** : `https://<service-web>.onrender.com/api/health` doit répondre, puis ouvrir
   `https://<service-web>.onrender.com`.

### Variables et secrets

| Variable | Service | Valeur | Secret ? |
|---|---|---|---|
| `PORT` | api / web | `8000` / `8080` | non |
| `WO_LOG_FORMAT` | api | `json` | non |
| `WO_MAX_CONCURRENT_COMPUTATIONS` | api | `1` (512 Mo de RAM) | non |
| `API_UPSTREAM` | web | URL publique de l'API | non |

Aucun secret n'est nécessaire : ne saisissez jamais de jeton GitHub ou de clé dans le dépôt.

### Mettre à jour la démo

Les services gratuits ne suivent pas `latest` tout seuls. Après une nouvelle release, dans Render :
*Manual Deploy* → *Deploy latest reference* sur chaque service (ou épinglez une étiquette
`:1.0.0` dans `render.yaml`).

## Variante : Google Cloud Run (aperçu)

À réserver si vous avez déjà un compte de facturation GCP. Cloud Run ne tire pas depuis ghcr.io :
créez un dépôt Artifact Registry de type *remote* pointant vers `https://ghcr.io`, puis :

```bash
gcloud run deploy wo-api --region europe-west1 --allow-unauthenticated --port 8000 \
  --memory 1Gi --max-instances 1 \
  --image <REGION>-docker.pkg.dev/<PROJET>/<DEPOT_DISTANT>/mohamed-ali-akir/warehouse-optimizer-api:1.0.0
gcloud run deploy wo-web --region europe-west1 --allow-unauthenticated --port 8080 \
  --max-instances 1 --set-env-vars API_UPSTREAM=https://<URL_DE_wo-api> \
  --image <REGION>-docker.pkg.dev/<PROJET>/<DEPOT_DISTANT>/mohamed-ali-akir/warehouse-optimizer-web:1.0.0
```

`--max-instances 1` plafonne la consommation. Cette variante n'a pas été exécutée depuis ce dépôt.

## Arrêter la démo

Render : *Settings* → *Delete Service* sur chacun des deux services. Cloud Run : `gcloud run services delete`.
