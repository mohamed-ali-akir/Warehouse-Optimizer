"""Exercice J4 : coder la métrique sMAPE (symmetric MAPE).

La MAPE divise l'erreur par la valeur réelle : elle explose quand le réel est proche de 0 et
n'est pas définie quand il vaut 0. La sMAPE divise par la moyenne du réel et de la prévision :

    sMAPE = 100 × moyenne( 2 × |y - ŷ| / (|y| + |ŷ|) )

Règles à respecter :
- résultat en pourcentage, entre 0 et 200 ;
- un jour où réel ET prévision valent 0 compte comme une erreur nulle (0 / 0 → 0) ;
- lever ``ValueError`` si les deux listes n'ont pas la même longueur ou sont vides.

Validation : ``uv run pytest exercises/test_ex4_smape.py -q``
Pour comparer, regarde comment ``mape`` est écrite dans
``src/warehouse_optimizer/forecast/metrics.py``.
"""

from collections.abc import Sequence


def smape(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    """Symmetric mean absolute percentage error, in percent (0 to 200)."""
    raise NotImplementedError("À toi de jouer : implémente la sMAPE.")
