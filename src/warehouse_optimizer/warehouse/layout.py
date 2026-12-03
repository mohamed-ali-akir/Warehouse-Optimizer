"""Warehouse model: configuration (YAML), geometry and storage locations.

Geometry (single-block layout, the classic setting of picker-routing literature):

    y
    ^   back cross-aisle (centre line y = y_back)
    |  |R|  |RR|  |RR|  |R|
    |  |R|a0|RR|a1|RR|a2|R|      racks (R) between vertical aisles (a0, a1, ...)
    |  |R|  |RR|  |RR|  |R|
    |   front cross-aisle (centre line y = y_front)      * depot (shipping zone)
    +------------------------------------------------------------> x

* Pickers walk on the centre lines of aisles and cross-aisles (lateral moves inside an
  aisle are neglected, a standard assumption).
* A location is picked from the centre line of its aisle, at the height of its bay.
* Racks cannot be crossed: moving between two aisles requires a cross-aisle.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Literal

import numpy as np
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

Side = Literal["L", "R"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AislesConfig(_StrictModel):
    count: int = Field(ge=1, le=100, description="Number of parallel picking aisles")
    length_m: float = Field(gt=0, le=500, description="Length of the storage zone of an aisle")
    width_m: float = Field(gt=0, le=20, description="Walking width of an aisle")


class RacksConfig(_StrictModel):
    depth_m: float = Field(gt=0, le=5, description="Depth of one rack")
    bays_per_side: int = Field(ge=1, le=500, description="Bays along one side of an aisle")
    levels: int = Field(ge=1, le=20, description="Storage levels per bay")


class CrossAislesConfig(_StrictModel):
    front_width_m: float = Field(gt=0, le=20)
    back_width_m: float = Field(gt=0, le=20)


class DepotConfig(_StrictModel):
    x_m: float | None = Field(
        default=None,
        description="Position of the shipping zone along the front cross-aisle (None = centre)",
    )
    label: str = "Zone d'expédition"


class ProductsConfig(_StrictModel):
    count: int = Field(ge=1, description="Number of distinct SKUs stored")
    pareto_alpha: float = Field(
        default=1.0,
        ge=0.2,
        le=10,
        description="Pareto shape: popularity of the SKU of rank r is proportional to r^(-1/alpha)",
    )
    storage_policy: Literal["random", "popularity"] = Field(
        default="random",
        description="random: SKUs placed at random; popularity: best sellers closest to the depot",
    )
    seed: int = 0


class OrdersConfig(_StrictModel):
    """Order profile. ``mean_lines`` is the mean of the law before clipping to ``max_lines``."""

    min_lines: int = Field(default=3, ge=1)
    mean_lines: float = Field(default=12.0, gt=0)
    max_lines: int = Field(default=40, ge=1)
    mean_quantity: float = Field(default=2.0, ge=1)

    @model_validator(mode="after")
    def _check_bounds(self) -> OrdersConfig:
        if not self.min_lines <= self.mean_lines <= self.max_lines:
            raise ValueError("il faut min_lines <= mean_lines <= max_lines")
        return self


class WarehouseConfig(_StrictModel):
    name: str = "Entrepôt simulé"
    aisles: AislesConfig
    racks: RacksConfig
    cross_aisles: CrossAislesConfig
    depot: DepotConfig = DepotConfig()
    products: ProductsConfig
    orders: OrdersConfig = OrdersConfig()

    @property
    def location_count(self) -> int:
        return self.aisles.count * 2 * self.racks.bays_per_side * self.racks.levels

    @model_validator(mode="after")
    def _check_consistency(self) -> WarehouseConfig:
        if self.products.count > self.location_count:
            raise ValueError(
                f"{self.products.count} produits pour seulement {self.location_count} "
                "emplacements : augmentez les allées, les travées ou les niveaux"
            )
        if self.orders.max_lines > self.products.count:
            raise ValueError("max_lines ne peut pas dépasser le nombre de produits")
        width = self.aisles.count * (self.aisles.width_m + 2 * self.racks.depth_m)
        if self.depot.x_m is not None and not 0 <= self.depot.x_m <= width:
            raise ValueError(f"depot.x_m doit être compris entre 0 et {width:g} m")
        return self


class WarehouseConfigError(ValueError):
    """Raised when a warehouse YAML file is missing or invalid."""


def load_config(path: str | Path) -> WarehouseConfig:
    """Load and validate a warehouse configuration from a YAML file."""
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise WarehouseConfigError(f"Fichier de configuration introuvable : {path}") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise WarehouseConfigError(f"Impossible de lire {path} : {exc}") from exc
    except yaml.YAMLError as exc:
        raise WarehouseConfigError(f"YAML invalide dans {path} : {exc}") from exc
    if not isinstance(raw, dict):
        raise WarehouseConfigError(f"{path} doit contenir un objet YAML (clé: valeur)")
    try:
        return WarehouseConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'racine'}: {err['msg']}"
            for err in exc.errors()
        )
        raise WarehouseConfigError(f"Configuration invalide ({path}) : {details}") from exc


@dataclass(frozen=True, slots=True)
class Location:
    """A storage location, picked from the centre line of its aisle."""

    id: str
    aisle: int
    side: Side
    bay: int
    level: int
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class Point:
    """A point on the walking network (aisle or cross-aisle centre line)."""

    x: float
    y: float


class Warehouse:
    """Geometry of a single-block warehouse, built from a :class:`WarehouseConfig`."""

    def __init__(self, config: WarehouseConfig) -> None:
        self.config = config
        a, r, c = config.aisles, config.racks, config.cross_aisles
        self.aisle_count = a.count
        self.aisle_length = a.length_m
        self.aisle_width = a.width_m
        self.rack_depth = r.depth_m
        self.bays_per_side = r.bays_per_side
        self.levels = r.levels
        self.bay_length = a.length_m / r.bays_per_side
        self.pitch = a.width_m + 2 * r.depth_m
        self.width = a.count * self.pitch
        self.y_front = c.front_width_m / 2
        self.y_storage_start = c.front_width_m
        self.y_storage_end = c.front_width_m + a.length_m
        self.y_back = self.y_storage_end + c.back_width_m / 2
        self.depth = self.y_storage_end + c.back_width_m
        depot_x = config.depot.x_m if config.depot.x_m is not None else self.width / 2
        self.depot = Point(depot_x, self.y_front)

    @classmethod
    def from_yaml(cls, path: str | Path) -> Warehouse:
        return cls(load_config(path))

    def aisle_x(self, aisle: int) -> float:
        """x coordinate of the centre line of an aisle (0-based)."""
        if not 0 <= aisle < self.aisle_count:
            raise IndexError(f"allée {aisle} hors limites (0..{self.aisle_count - 1})")
        return self.rack_depth + self.aisle_width / 2 + aisle * self.pitch

    def bay_y(self, bay: int) -> float:
        """y coordinate of the picking point of a bay (0-based, from the front)."""
        if not 0 <= bay < self.bays_per_side:
            raise IndexError(f"travée {bay} hors limites (0..{self.bays_per_side - 1})")
        return self.y_storage_start + (bay + 0.5) * self.bay_length

    @staticmethod
    def location_id(aisle: int, side: Side, bay: int, level: int) -> str:
        """Human-readable id, e.g. ``A03-L-12-2`` (aisle 3, left, bay 12, level 2)."""
        return f"A{aisle + 1:02d}-{side}-{bay + 1:02d}-{level + 1}"

    @cached_property
    def locations(self) -> tuple[Location, ...]:
        locs: list[Location] = []
        for aisle in range(self.aisle_count):
            x = self.aisle_x(aisle)
            for side in ("L", "R"):
                for bay in range(self.bays_per_side):
                    y = self.bay_y(bay)
                    for level in range(self.levels):
                        locs.append(
                            Location(
                                self.location_id(aisle, side, bay, level),
                                aisle,
                                side,
                                bay,
                                level,
                                x,
                                y,
                            )
                        )
        return tuple(locs)

    @cached_property
    def locations_by_id(self) -> dict[str, Location]:
        return {loc.id: loc for loc in self.locations}

    def location(self, location_id: str) -> Location:
        try:
            return self.locations_by_id[location_id]
        except KeyError as exc:
            raise KeyError(f"emplacement inconnu : {location_id}") from exc

    def depot_distance(self, loc: Location) -> float:
        """Shortest walking distance between the depot and a location (via the front aisle)."""
        return abs(loc.x - self.depot.x) + (loc.y - self.y_front)

    @cached_property
    def popularity(self) -> np.ndarray:
        """Normalised demand share of each SKU rank (rank-size Pareto law)."""
        p = self.config.products
        ranks = np.arange(1, p.count + 1, dtype=float)
        weights = ranks ** (-1.0 / p.pareto_alpha)
        result: np.ndarray = weights / weights.sum()
        return result

    @cached_property
    def sku_ids(self) -> tuple[str, ...]:
        """SKU ids, ordered by popularity rank (SKU-0001 is the best seller)."""
        width = max(4, len(str(self.config.products.count)))
        return tuple(f"SKU-{i:0{width}d}" for i in range(1, self.config.products.count + 1))

    @cached_property
    def slotting(self) -> dict[str, Location]:
        """Assignment SKU -> location according to the storage policy (deterministic)."""
        p = self.config.products
        if p.storage_policy == "popularity":
            # Best sellers on the lowest level of the locations closest to the depot.
            order = sorted(
                self.locations, key=lambda loc: (self.depot_distance(loc), loc.level, loc.id)
            )
        else:
            rng = np.random.default_rng(p.seed)
            perm = rng.permutation(len(self.locations))
            order = [self.locations[i] for i in perm]
        return dict(zip(self.sku_ids, order[: p.count], strict=True))

    def top_share(self, fraction: float = 0.2) -> float:
        """Share of the demand carried by the top ``fraction`` of SKUs (e.g. 0.2 -> 80/20)."""
        if not 0 < fraction <= 1:
            raise ValueError("fraction doit être dans ]0, 1]")
        k = max(1, round(fraction * len(self.popularity)))
        return float(self.popularity[:k].sum())

    def to_dict(self) -> dict[str, object]:
        """Geometry summary, used by the API to draw the plan."""
        return {
            "name": self.config.name,
            "width_m": self.width,
            "depth_m": self.depth,
            "aisle_count": self.aisle_count,
            "aisle_width_m": self.aisle_width,
            "aisle_length_m": self.aisle_length,
            "rack_depth_m": self.rack_depth,
            "bays_per_side": self.bays_per_side,
            "levels": self.levels,
            "aisle_x_m": [self.aisle_x(i) for i in range(self.aisle_count)],
            "y_front_m": self.y_front,
            "y_back_m": self.y_back,
            "y_storage_start_m": self.y_storage_start,
            "y_storage_end_m": self.y_storage_end,
            "depot": {"x_m": self.depot.x, "y_m": self.depot.y, "label": self.config.depot.label},
        }
