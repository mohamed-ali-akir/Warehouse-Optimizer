from pathlib import Path

import pytest

from tests.conftest import make_config
from warehouse_optimizer.warehouse.layout import (
    DepotConfig,
    OrdersConfig,
    ProductsConfig,
    Warehouse,
    WarehouseConfigError,
    load_config,
)


def test_default_config_loads(default_warehouse: Warehouse) -> None:
    cfg = default_warehouse.config
    assert len(default_warehouse.locations) == cfg.location_count == 1600
    assert len(default_warehouse.slotting) == cfg.products.count


def test_geometry_of_small_warehouse(small_warehouse: Warehouse) -> None:
    wh = small_warehouse
    # pitch = width 2 + 2 racks of 1 m; aisle centre lines at x = 2, 6, 10.
    assert wh.pitch == 4
    assert [wh.aisle_x(i) for i in range(3)] == [2, 6, 10]
    assert wh.width == 12
    # front cross-aisle centre y=1, storage 2..12 (bays of 2 m), back centre y=13.
    assert (wh.y_front, wh.y_storage_start, wh.y_storage_end, wh.y_back) == (1, 2, 12, 13)
    assert [wh.bay_y(b) for b in range(5)] == [3, 5, 7, 9, 11]
    assert wh.depot.x == 0
    assert wh.depot.y == wh.y_front


def test_location_ids_are_unique_and_readable(small_warehouse: Warehouse) -> None:
    ids = [loc.id for loc in small_warehouse.locations]
    assert len(ids) == len(set(ids)) == 3 * 2 * 5 * 2
    loc = small_warehouse.location("A02-R-03-2")
    assert (loc.aisle, loc.side, loc.bay, loc.level) == (1, "R", 2, 1)
    assert (loc.x, loc.y) == (6, 7)


def test_unknown_location_raises(small_warehouse: Warehouse) -> None:
    with pytest.raises(KeyError, match="inconnu"):
        small_warehouse.location("Z99-L-01-1")


@pytest.mark.parametrize("bad", [-1, 3])
def test_aisle_index_out_of_range(small_warehouse: Warehouse, bad: int) -> None:
    with pytest.raises(IndexError):
        small_warehouse.aisle_x(bad)


def test_bay_index_out_of_range(small_warehouse: Warehouse) -> None:
    with pytest.raises(IndexError):
        small_warehouse.bay_y(5)


def test_depot_defaults_to_centre() -> None:
    wh = Warehouse(make_config(depot=DepotConfig()))
    assert wh.depot.x == wh.width / 2


def test_depot_distance_goes_through_front_aisle(small_warehouse: Warehouse) -> None:
    loc = small_warehouse.location("A03-L-05-1")  # x=10, y=11
    assert small_warehouse.depot_distance(loc) == 10 + (11 - 1)


def test_popularity_is_decreasing_and_normalised(default_warehouse: Warehouse) -> None:
    pop = default_warehouse.popularity
    assert pop.sum() == pytest.approx(1.0)
    assert all(pop[i] >= pop[i + 1] for i in range(len(pop) - 1))
    # Pareto effect: the top 20 % of SKUs carry at least 60 % of the demand.
    assert default_warehouse.top_share(0.2) >= 0.6


def test_top_share_rejects_invalid_fraction(small_warehouse: Warehouse) -> None:
    with pytest.raises(ValueError, match="fraction"):
        small_warehouse.top_share(0)


def test_random_slotting_is_deterministic() -> None:
    a = Warehouse(make_config()).slotting
    b = Warehouse(make_config()).slotting
    assert a == b
    assert len({loc.id for loc in a.values()}) == len(a)  # one SKU per location


def test_popularity_slotting_puts_best_sellers_near_depot() -> None:
    wh = Warehouse(make_config(products=ProductsConfig(count=50, storage_policy="popularity")))
    distances = [wh.depot_distance(wh.slotting[sku]) for sku in wh.sku_ids]
    assert distances == sorted(distances)


def test_to_dict_contains_drawing_geometry(small_warehouse: Warehouse) -> None:
    d = small_warehouse.to_dict()
    assert d["aisle_x_m"] == [2, 6, 10]
    assert d["depot"] == {"x_m": 0, "y_m": 1, "label": "Zone d'expédition"}


# --- configuration validation -------------------------------------------------


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "wh.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_missing_file_has_clear_message(tmp_path: Path) -> None:
    with pytest.raises(WarehouseConfigError, match="introuvable"):
        load_config(tmp_path / "absent.yaml")


def test_invalid_yaml_syntax(tmp_path: Path) -> None:
    with pytest.raises(WarehouseConfigError, match="YAML invalide"):
        load_config(_write(tmp_path, "aisles: [unclosed"))


def test_yaml_must_be_a_mapping(tmp_path: Path) -> None:
    with pytest.raises(WarehouseConfigError, match="objet YAML"):
        load_config(_write(tmp_path, "- a\n- b\n"))


def test_negative_dimension_is_rejected_with_field_path(tmp_path: Path) -> None:
    text = (
        "aisles: {count: 2, length_m: -5, width_m: 3}\n"
        "racks: {depth_m: 1, bays_per_side: 4, levels: 1}\n"
        "cross_aisles: {front_width_m: 2, back_width_m: 2}\n"
        "products: {count: 4}\n"
        "orders: {min_lines: 1, mean_lines: 2, max_lines: 3}\n"
    )
    with pytest.raises(WarehouseConfigError, match=r"aisles\.length_m"):
        load_config(_write(tmp_path, text))


def test_unknown_key_is_rejected(tmp_path: Path) -> None:
    text = (
        "aisles: {count: 2, length_m: 5, width_m: 3, colour: red}\n"
        "racks: {depth_m: 1, bays_per_side: 4, levels: 1}\n"
        "cross_aisles: {front_width_m: 2, back_width_m: 2}\n"
        "products: {count: 4}\n"
        "orders: {min_lines: 1, mean_lines: 2, max_lines: 3}\n"
    )
    with pytest.raises(WarehouseConfigError, match="colour"):
        load_config(_write(tmp_path, text))


def test_too_many_products_for_locations() -> None:
    with pytest.raises(ValueError, match="emplacements"):
        make_config(products=ProductsConfig(count=1000))


def test_order_bounds_must_be_consistent() -> None:
    with pytest.raises(ValueError, match="min_lines"):
        OrdersConfig(min_lines=5, mean_lines=3, max_lines=10)


def test_max_lines_cannot_exceed_catalogue() -> None:
    with pytest.raises(ValueError, match="max_lines"):
        make_config(orders=OrdersConfig(min_lines=1, mean_lines=10, max_lines=60))


def test_depot_outside_building_is_rejected() -> None:
    with pytest.raises(ValueError, match=r"depot\.x_m"):
        make_config(depot=DepotConfig(x_m=99))


def test_unreadable_path_has_clear_message(tmp_path: Path) -> None:
    with pytest.raises(WarehouseConfigError, match="Impossible de lire"):
        load_config(tmp_path)  # a directory


def test_tiny_pareto_alpha_is_rejected() -> None:
    with pytest.raises(ValueError, match="pareto_alpha"):
        make_config(products=ProductsConfig(count=50, pareto_alpha=0.01))
