---
paths:
  - "infra/**"
  - ".github/workflows/**"
  - "docker/**"
  - "docker-compose.yml"
  - "frontend/Dockerfile"
---
# Infra, Docker, CI

- Ne jamais lancer `terraform apply` ni `terraform destroy` : préparer le code, l'utilisateur l'exécute.
- Aucun secret en clair : variables Terraform sans valeur sensible par défaut, secrets/variables GitHub,
  authentification Azure par OIDC (`azure/login` avec `client-id`, `tenant-id`, `subscription-id`).
- Images : multi-étapes, utilisateur non-root, tag = SHA du commit (jamais seulement `latest`).
- Coût : SKU minimaux, `min_replicas = 0` ; toute ressource payante est justifiée dans `docs/DECISIONS.md`.
- Vérifier : `terraform fmt -check -recursive infra` et `terraform validate`, `docker compose config -q`.
