from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Dict, Iterable, List, Tuple

from shapely.geometry import Polygon, box, mapping, shape
from shapely.ops import unary_union

from settings_store import DATA_DIR

GRID_FILE = DATA_DIR / "grid.geojson"


@dataclass
class GridCell:
    id: str
    polygon: Polygon

    @property
    def centroid(self) -> Tuple[float, float]:
        point = self.polygon.centroid
        return (point.x, point.y)

    @property
    def bbox(self) -> Tuple[float, float, float, float]:
        return self.polygon.bounds


@dataclass
class GridData:
    cells: List[GridCell]
    adjacency: Dict[str, List[str]]

    def to_geojson(self) -> Dict:
        features = []
        for cell in self.cells:
            minx, miny, maxx, maxy = cell.bbox
            features.append(
                {
                    "type": "Feature",
                    "id": cell.id,
                    "properties": {
                        "centroid": {"lon": cell.centroid[0], "lat": cell.centroid[1]},
                        "bbox": [minx, miny, maxx, maxy],
                    },
                    "geometry": mapping(cell.polygon),
                }
            )
        return {"type": "FeatureCollection", "features": features}


def _build_square_grid(geozone: Polygon, grid_cells: int) -> List[GridCell]:
    minx, miny, maxx, maxy = geozone.bounds
    width = maxx - minx
    height = maxy - miny
    size = max(width, height) / max(grid_cells, 1)

    # Expand square to keep center aligned
    cx = (minx + maxx) / 2
    cy = (miny + maxy) / 2
    half = size * grid_cells / 2
    minx = cx - half
    maxx = cx + half
    miny = cy - half
    maxy = cy + half

    cells: List[GridCell] = []
    idx = 0
    for row in range(grid_cells):
        for col in range(grid_cells):
            cell_minx = minx + col * size
            cell_maxx = cell_minx + size
            cell_miny = miny + row * size
            cell_maxy = cell_miny + size
            cell_poly = box(cell_minx, cell_miny, cell_maxx, cell_maxy)
            if not cell_poly.intersects(geozone):
                continue
            idx += 1
            cell_id = f"cell_{idx:04d}"
            cells.append(GridCell(id=cell_id, polygon=cell_poly.intersection(geozone)))
    return cells


def _compute_adjacency(cells: List[GridCell]) -> Dict[str, List[str]]:
    adjacency: Dict[str, List[str]] = {cell.id: [] for cell in cells}
    for i, cell in enumerate(cells):
        for j in range(i + 1, len(cells)):
            other = cells[j]
            intersection = cell.polygon.intersection(other.polygon)
            if intersection.is_empty:
                continue
            if intersection.geom_type in {"LineString", "MultiLineString"}:
                adjacency[cell.id].append(other.id)
                adjacency[other.id].append(cell.id)
    return adjacency


def generate_grid(geozone_polygons: Iterable[Polygon], grid_cells: int) -> GridData:
    merged = unary_union(list(geozone_polygons))
    if merged.is_empty:
        return GridData([], {})

    cells = _build_square_grid(merged, grid_cells)
    adjacency = _compute_adjacency(cells)
    grid = GridData(cells=cells, adjacency=adjacency)
    GRID_FILE.write_text(json.dumps(grid.to_geojson(), indent=2), encoding="utf-8")
    return grid


def load_grid() -> GridData:
    if not GRID_FILE.exists():
        return GridData([], {})
    data = json.loads(GRID_FILE.read_text(encoding="utf-8"))
    cells: List[GridCell] = []
    for feature in data.get("features", []):
        geometry = feature.get("geometry")
        if not geometry:
            continue
        polygon = shape(geometry)
        cells.append(GridCell(id=feature.get("id", ""), polygon=polygon))
    adjacency = _compute_adjacency(cells)
    return GridData(cells=cells, adjacency=adjacency)


__all__ = ["generate_grid", "load_grid", "GridData", "GridCell", "GRID_FILE"]
