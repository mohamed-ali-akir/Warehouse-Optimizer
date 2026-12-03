from exercises.ex2_abc import abc_classes
from warehouse_optimizer.paths import DEFAULT_WAREHOUSE_CONFIG
from warehouse_optimizer.warehouse.layout import Warehouse
from warehouse_optimizer.warehouse.orders import OrderGenerator, sku_line_counts


def test_abc_on_hand_computed_example() -> None:
    counts = {"S1": 50, "S2": 30, "S3": 10, "S4": 6, "S5": 4}  # total 100
    # cumul avant ajout : S1 0 %, S2 50 %, S3 80 %, S4 90 %, S5 96 %
    assert abc_classes(counts) == {"S1": "A", "S2": "A", "S3": "B", "S4": "B", "S5": "C"}


def test_abc_with_project_orders() -> None:
    wh = Warehouse.from_yaml(DEFAULT_WAREHOUSE_CONFIG)
    classes = abc_classes(sku_line_counts(OrderGenerator(wh).generate(500)))
    share_a = sum(1 for c in classes.values() if c == "A") / len(classes)
    assert share_a < 0.4  # loi de Pareto : peu de références font l'essentiel des lignes


def test_empty_input() -> None:
    assert abc_classes({}) == {}
