---
paths:
  - "frontend/**"
---
# Front (Vue 3 + TypeScript)

- Composition API avec `<script setup lang="ts">`, pas d'Options API.
- Tous les appels HTTP passent par `src/api/client.ts` (URL relative `/api`, jamais d'URL en dur).
- Les types de l'API sont dans `src/api/types.ts` et doivent suivre les schémas Pydantic de `src/warehouse_optimizer/api/schemas.py`.
- Chaque composant ou composable avec de la logique a un test Vitest dans `src/**/__tests__/`.
- Vérification : `cd frontend && npm run check` (lint, vue-tsc, vitest, build).
