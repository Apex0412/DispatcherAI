from __future__ import annotations

import json
from collections import deque
from typing import Callable, Dict, Iterable, List, Optional

from shapely.geometry import LineString, Point

from grid_utils import GridData, GridCell
from settings_store import DATA_DIR

ASSIGNMENTS_FILE = DATA_DIR / "assignments.json"


def _load_roads(roads_geojson: Dict) -> List[LineString]:
    lines: List[LineString] = []
    for feature in roads_geojson.get("features", []):
        geom = feature.get("geometry")
        if geom and geom.get("type") == "LineString":
            lines.append(LineString(geom.get("coordinates", [])))
    return lines


def _line_length_in_cell(line: LineString, cell: GridCell) -> float:
    inter = line.intersection(cell.polygon)
    if inter.is_empty:
        return 0.0
    if inter.geom_type == "MultiLineString":
        return sum(segment.length for segment in inter.geoms)
    if inter.geom_type == "LineString":
        return inter.length
    return 0.0


def _compute_cell_load(cell: GridCell, roads: Iterable[LineString]) -> float:
    return sum(_line_length_in_cell(line, cell) for line in roads)


def _select_seed_cells(cells: List[GridCell], n_units: int) -> List[GridCell]:
    if not cells:
        return []
    sorted_cells = sorted(cells, key=lambda c: (c.centroid[0], c.centroid[1]))
    step = max(len(sorted_cells) // max(n_units, 1), 1)
    seeds = [sorted_cells[i] for i in range(0, len(sorted_cells), step)][:n_units]
    if len(seeds) < n_units:
        seeds.extend(sorted_cells[: n_units - len(seeds)])
    return seeds


def auto_assign(
    grid: GridData,
    roads_geojson: Dict,
    target_km: float,
    n_units: int,
    progress_cb: Optional[Callable[[str, int, int], None]] = None,
    logger: Optional[Callable[[str], None]] = None,
) -> Dict[str, str]:
    lines = _load_roads(roads_geojson)
    loads = {cell.id: _compute_cell_load(cell, lines) for cell in grid.cells}

    seeds = _select_seed_cells(grid.cells, n_units)
    if not seeds:
        ASSIGNMENTS_FILE.write_text(json.dumps({}, indent=2), encoding="utf-8")
        return {}
    assignments: Dict[str, str] = {}
    queues: Dict[str, deque] = {}

    for idx, seed in enumerate(seeds, start=1):
        tractor_id = f"tractor_{idx:02d}"
        assignments[seed.id] = tractor_id
        queues[tractor_id] = deque([seed.id])
        if logger:
            logger(f"[ASSIGN] Seed {seed.id} -> {tractor_id}")

    # BFS growth
    remaining = set(cell.id for cell in grid.cells if cell.id not in assignments)
    while remaining:
        changed = False
        for tractor_id, queue in queues.items():
            if not queue:
                continue
            current_cell_id = queue.popleft()
            current_cell = next((c for c in grid.cells if c.id == current_cell_id), None)
            if not current_cell:
                continue
            assigned_cells = [cid for cid, tid in assignments.items() if tid == tractor_id]
            current_load = sum(loads[cid] for cid in assigned_cells)
            if current_load >= target_km * 1000:  # convert to meters (approx)
                continue
            for neighbor_id in grid.adjacency.get(current_cell_id, []):
                if neighbor_id in assignments:
                    continue
                assignments[neighbor_id] = tractor_id
                queue.append(neighbor_id)
                remaining.discard(neighbor_id)
                changed = True
                if logger:
                    logger(f"[ASSIGN] {neighbor_id} -> {tractor_id}")
                if progress_cb:
                    progress_cb(tractor_id, len(assignments), len(grid.cells))
        if not changed:
            break

    # Assign leftovers to nearest seed
    for cell_id in list(remaining):
        cell = next((c for c in grid.cells if c.id == cell_id), None)
        if not cell:
            continue
        nearest = min(
            seeds,
            key=lambda seed: Point(cell.centroid).distance(Point(seed.centroid)),
        )
        idx = seeds.index(nearest) + 1
        tractor_id = f"tractor_{idx:02d}"
        assignments[cell_id] = tractor_id
        remaining.discard(cell_id)
        if logger:
            logger(f"[ASSIGN] Остаток {cell_id} -> {tractor_id}")
        if progress_cb:
            progress_cb(tractor_id, len(assignments), len(grid.cells))

    ASSIGNMENTS_FILE.write_text(json.dumps(assignments, indent=2, sort_keys=True), encoding="utf-8")
    return assignments


def load_assignments() -> Dict[str, str]:
    if not ASSIGNMENTS_FILE.exists():
        return {}
    try:
        return json.loads(ASSIGNMENTS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


__all__ = ["auto_assign", "load_assignments", "ASSIGNMENTS_FILE"]
