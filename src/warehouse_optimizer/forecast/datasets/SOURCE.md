# Données incluses

## `online_retail_ii_daily.csv`

Nombre de lignes de commande (lignes de facture de produits) par jour, en deux séries :
`united_kingdom` et `international` (tous les autres pays), du 2009-12-01 au 2011-12-08.

- **Source** : Chen, D. (2019). *Online Retail II*. UCI Machine Learning Repository.
  <https://doi.org/10.24432/C5CG6D> — transactions réelles d'un e-commerçant britannique
  (cadeaux et décoration), 1 067 371 lignes.
- **Licence** : [Creative Commons Attribution 4.0 (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
- **Modifications** : agrégation journalière par `scripts/build_online_retail.py`. Seules les
  ventes réelles sont gardées (facture à 6 chiffres, quantité et prix positifs, code produit
  commençant par 5 chiffres ; annulations, frais de port et ajustements exclus). Le dernier jour
  de l'extrait, partiel (arrêt à 12 h 50), est retiré.

Régénérer le fichier depuis la source officielle :

```bash
uv run --extra retail python scripts/build_online_retail.py
```

Le script n'accepte l'archive téléchargée que si sa somme SHA-256 est celle de la constante
`EXPECTED_SHA256`. Tant qu'elle est vide, il s'arrête et affiche la somme reçue : la renseigner
après un premier téléchargement vérifié (le CSV régénéré doit être identique, `git diff` vide).
Avec `--archive`, un fichier local n'est pas comparé à cette somme.
