# Préparer l'entretien : 15 questions sur Warehouse Optimizer

Pour chaque question : une réponse courte que tu peux dire à l'oral, puis les **notions à maîtriser**.
Les sections de `APPRENDRE.md` approfondissent chaque jalon.

---

### 1. « Présentez votre projet en une minute. »
J'ai été préparateur de commandes pendant deux étés et j'ai vu beaucoup de trajets inutiles. J'ai
simulé un entrepôt, puis comparé trois façons d'ordonner les prélèvements. Sur 1 000 commandes, le
solveur OR-Tools réduit la distance de 52 % par rapport à l'ordre de la commande, et de 14 % par rapport
à l'heuristique S-shape utilisée sur le terrain. J'ai aussi prévu la demande sur les ventes réelles
d'un e-commerçant britannique : une moyenne saisonnière fait 7 % d'erreur en moins qu'une référence
naïve, alors que LightGBM, qui divisait l'erreur par 2 sur mes données synthétiques, ne fait pas mieux.
J'en déduis le nombre de préparateurs par jour.
Le tout est servi par une API FastAPI et une interface Vue, conteneurisé, et déployable sur Azure par
Terraform et GitHub Actions.
**Notions** : savoir donner le problème, la méthode, le résultat chiffré et la stack en moins de 60 s.

### 2. « Qu'est-ce que le problème du voyageur de commerce, et pourquoi est-il difficile ? »
Il s'agit de trouver le plus court circuit qui passe une fois par chaque point. Le nombre de circuits
possibles est (n−1)!/2 : pour 20 points, c'est environ 6 × 10¹⁶. Le problème est **NP-difficile** : on
ne connaît pas d'algorithme exact en temps polynomial.
**Notions** : complexité factorielle et exponentielle, classes P et NP, pourquoi la force brute
s'effondre.

### 3. « Heuristique ou optimisation exacte : comment choisir ? »
Une heuristique (S-shape, plus proche voisin) est instantanée et simple, mais sans garantie. Un
algorithme exact (Held-Karp, PLNE) est optimal, mais son coût explose avec la taille. OR-Tools est un
compromis : une métaheuristique qui donne une très bonne solution en temps borné. Je l'ai **vérifié**
contre l'optimum exact : il est optimal sur 100 % des commandes de 10 lignes ou moins.
**Notions** : compromis qualité/temps, métaheuristique, recherche locale (2-opt), guided local search,
borne de temps.

### 4. « Comment calculez-vous la distance entre deux emplacements ? »
Dans la même allée, c'est l'écart vertical. Sinon, il faut sortir par l'allée transversale avant ou
arrière, en prenant la plus courte : |Δx| + min(détour avant, détour arrière). Les rayonnages ne sont
jamais traversés. La formule est testée : symétrie, inégalité triangulaire, cas calculés à la main.
**Notions** : distance de Manhattan, plus court chemin dans un graphe, matrice de distances,
vectorisation numpy.

### 5. « Votre gain de 52 % est-il réaliste ? »
C'est un **majorant** : sur le terrain, les listes sont souvent déjà triées. Le chiffre le plus honnête
est le gain face au S-shape, soit −14 %. Le modèle est aussi simplifié : un seul bloc, pas de capacité
de chariot, pas de congestion. Je l'indique dans les limites du README.
**Notions** : esprit critique sur ses résultats, choix de la bonne référence (*baseline*), biais d'un
benchmark.

### 6. « Pourquoi une validation temporelle, et pas une validation croisée classique ? »
Une validation croisée aléatoire mélange passé et futur : le modèle apprend sur des jours postérieurs à
ceux qu'il prévoit, et les scores sont trop optimistes. J'utilise une validation à **origine
glissante** : 12 coupures successives, entraînement sur le passé, test sur les 14 jours suivants.
**Notions** : fuite de données (*data leakage*), *backtesting*, *walk-forward*, sur-apprentissage.

### 7. « Qu'est-ce qu'une fuite de données ? Comment l'avez-vous évitée ? »
C'est utiliser pendant l'entraînement une information qu'on n'aura pas au moment de prévoir. Mes
variables de retard (*lags*) sont toutes au moins égales à l'horizon : 14 jours ou plus pour une
prévision à 14 jours. Seules les variables calendaires connues à l'avance (fériés, promotions
planifiées) sont données pour le futur. Un test modifie le futur et vérifie que la prévision ne change
pas.
**Notions** : lags, horizon de prévision, *feature engineering* temporel.

### 8. « MAE, RMSE, MAPE : quelle différence, et laquelle choisir ? »
- **MAE** : l'erreur moyenne en unités réelles (lignes par jour), facile à traduire en préparateurs.
- **RMSE** : pénalise davantage les grosses erreurs.
- **MAPE** : l'erreur en pourcentage, lisible, mais non définie quand la valeur réelle vaut 0 (les
  dimanches, entrepôt fermé) et biaisée sur les petites valeurs.

J'ai donc ajouté la **WAPE**, qui reste stable dans ces cas.
**Notions** : choix de métrique selon l'usage métier, sensibilité aux valeurs extrêmes et aux zéros.

### 9. « Pourquoi LightGBM, et pas un réseau de neurones ou ARIMA ? »
LightGBM est rapide (environ 1 s d'entraînement), gère bien les variables calendaires et apprend un
modèle unique pour toutes les catégories. ARIMA demande un modèle par série et gère mal les
événements. Un LSTM demanderait beaucoup plus de données et de réglages. Et surtout, je l'ai comparé à
deux références simples : un modèle complexe n'a de valeur que s'il les bat.
**Notions** : *gradient boosting*, arbres de décision, *baseline*, modèle global contre modèle par
série.

### 10. « Comment passez-vous de la prévision au nombre de préparateurs ? »
Préparateurs = arrondi supérieur de lignes × (1 + marge) / (lignes par heure × heures par poste). On
arrondit au-dessus pour ne pas laisser de commandes en retard. La marge absorbe l'erreur de prévision.
**Notions** : capacité, productivité, marge de sécurité. Piste d'évolution : une prévision par
quantiles pour choisir un niveau de risque.

### 11. « Qu'est-ce qu'un conteneur ? Pourquoi des images multi-étapes ? »
Un conteneur isole une application avec ses dépendances. Il partage le noyau de l'hôte, ce qui le
rend plus léger qu'une machine virtuelle. Une image multi-étapes construit l'application dans une image
« atelier », puis ne copie que le résultat dans une image finale minimale, sans compilateur. Mes
images tournent en **utilisateur non-root**, avec un healthcheck.
**Notions** : image contre conteneur, couches et cache, docker compose, réseau entre conteneurs,
principe de moindre privilège.

### 12. « Pourquoi Azure Container Apps plutôt que Kubernetes (AKS) ? »
J'ai 2 conteneurs sans état. AKS m'obligerait à administrer un cluster et à payer des nœuds en
permanence. Container Apps est *serverless* : HTTPS, révisions, mise à l'échelle jusqu'à zéro, coût
nul au repos. AKS deviendrait pertinent avec des dizaines de services.
**Notions** : IaaS, PaaS et CaaS, *scale to zero*, démarrage à froid, coût total de possession.

### 13. « Qu'est-ce que l'infrastructure as code ? Qu'apporte Terraform ? »
On décrit l'infrastructure dans des fichiers versionnés, relus en PR, qu'on applique de façon
reproductible et qu'on peut détruire en une commande. Terraform compare l'état voulu à l'état réel et
calcule un plan avant de l'appliquer.
**Notions** : déclaratif contre impératif, *state*, `plan` puis `apply`, idempotence, dérive de
configuration (*drift*).

### 14. « Comment votre pipeline déploie-t-il sans stocker de secret ? »
Avec la **fédération OIDC** : GitHub fournit au workflow un jeton signé, et Azure l'échange contre un
accès temporaire, seulement pour la branche `main` et l'environnement `production` de mon dépôt. Les
applications tirent leurs images avec une **identité managée**. Il n'y a aucun mot de passe à stocker
ni à renouveler.
**Notions** : CI/CD, OIDC, identité managée, RBAC, rôles et périmètre (*scope*), rotation des secrets.

### 15. « Comment avez-vous garanti la qualité du code ? »
Il y a 283 tests Python (98,7 % de couverture, seuil de 80 % imposé en CI) et 30 tests du front.
S'y ajoutent le typage strict (mypy et TypeScript), les linters et une seule commande `make check`
lancée à chaque PR. Les tests portent sur le métier : distances calculées à la main, comparaison à
l'optimum exact, absence de fuite temporelle. Enfin, chaque phase a été relue avant d'être mergée.
**Notions** : pyramide des tests, tests unitaires et d'intégration, couverture (ce qu'elle prouve et ce
qu'elle ne prouve pas), intégration continue, revue de code.
