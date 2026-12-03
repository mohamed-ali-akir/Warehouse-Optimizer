"""Exercice J2 : classification ABC des références.

En logistique, on classe les références selon leur part cumulée des lignes de commande :
- classe A : les références les plus demandées, jusqu'à 80 % des lignes cumulées (incluses) ;
- classe B : les suivantes, jusqu'à 95 % cumulés ;
- classe C : le reste.

Complète `abc_classes`. Indice : trie les références par nombre de lignes décroissant, puis
parcours-les en cumulant leur part du total. Une référence est en A si la part cumulée AVANT
de l'ajouter est < 0,80 (ainsi la référence qui fait franchir le seuil reste en A).
"""


def abc_classes(line_counts: dict[str, int], a: float = 0.80, b: float = 0.95) -> dict[str, str]:
    """Return {sku: "A" | "B" | "C"}."""
    raise NotImplementedError("À toi de jouer !")
