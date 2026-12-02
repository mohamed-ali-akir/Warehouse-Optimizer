"""Exercice J3 : l'heuristique « return » (aller-retour).

Politique : pour chaque allée contenant au moins un prélèvement, de gauche à droite,
le préparateur entre par l'allée transversale AVANT, monte jusqu'au prélèvement le plus
éloigné, puis redescend par le même chemin. Il revient enfin à la zone d'expédition.

Complète `return_distance` : distance totale en mètres (dépôt -> allées -> dépôt).
Indices : `problem.warehouse.depot`, `problem.warehouse.y_front`, `aisle_x(aisle)` et
`loc.y` suffisent. Le trajet horizontal le long de l'allée avant est
|x_dépôt - x_première| + (x_dernière - x_première) + |x_dernière - x_dépôt|.
"""

from warehouse_optimizer.routing.base import RoutingProblem


def return_distance(problem: RoutingProblem) -> float:
    raise NotImplementedError("À toi de jouer !")
