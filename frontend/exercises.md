# Exercice J6 (front)

Ajoute dans `src/utils/format.ts` une fonction `formatDuration(meters: number, speedMps = 1.2)` qui
convertit une distance de marche en durée lisible (`"5 min 33 s"` pour 400 m à 1,2 m/s), puis
affiche cette durée sous la distance de chaque tuile de `RoutesView.vue`.

Validation : crée `src/utils/__tests__/duration.test.ts` avec au moins
`expect(formatDuration(400)).toBe("5 min 33 s")` et `expect(formatDuration(30)).toBe("25 s")`,
puis `cd frontend && npx vitest run`.
