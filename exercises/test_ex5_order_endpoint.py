"""Exercice J5 : ajouter l'endpoint GET /orders/{order_id}.

Dans `src/warehouse_optimizer/api/routes.py`, ajoute une route qui renvoie une commande
simulée (même format que les éléments de GET /orders/sample) :
- 200 avec la commande si l'identifiant est valide (ex. CMD-000003, paramètre ?seed=42) ;
- 404 si l'index dépasse `settings.max_order_index` ;
- 422 si l'identifiant n'a pas le format CMD-NNNNNN.
Indice : réutilise `_order()` et `_order_out()`.
"""

from fastapi.testclient import TestClient

from warehouse_optimizer.api.app import create_app
from warehouse_optimizer.api.settings import Settings


def _client() -> TestClient:
    return TestClient(create_app(Settings(log_format="text")))


def test_get_order_matches_sample() -> None:
    with _client() as c:
        sample = c.get("/orders/sample", params={"count": 3}).json()[2]
        r = c.get(f"/orders/{sample['id']}")
        assert r.status_code == 200
        assert r.json() == sample


def test_unknown_and_invalid_ids() -> None:
    with _client() as c:
        assert c.get("/orders/CMD-999999").status_code == 404
        assert c.get("/orders/hello").status_code == 422
