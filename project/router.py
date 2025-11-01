from __future__ import annotations

import math
import os
from collections import defaultdict
from typing import Dict, Iterable, List, Sequence, Tuple

import requests
from dotenv import dotenv_values
from shapely.geometry import LineString

from assigner import load_assignments
from export_kml import export_routes_kml
from grid_utils import GridData, GridCell, load_grid
from kml_utils import load_road_lines
from settings_store import DATA_DIR, get_settings

ROADS_FILE = DATA_DIR / "RoadCity.kml"
ENV_FILE = DATA_DIR.parent / ".env"
ENV_EXAMPLE = DATA_DIR.parent / ".env.example"


class RouteBuildError(Exception):
    pass


def _validate_base(settings: Dict[str, float]) -> None:
    lat = settings.get("base_lat")
    lon = settings.get("base_lon")
    if lat is None or lon is None:
        raise RouteBuildError("Неверные координаты базы")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise RouteBuildError("Неверные координаты базы")
    if abs(lat) < 1e-6 and abs(lon) < 1e-6:
        raise RouteBuildError("Неверные координаты базы")


def _load_roads_linestrings() -> List[LineString]:
    lines = []
    for coords in load_road_lines(ROADS_FILE):
        if len(coords) >= 2:
            lines.append(LineString([(lon, lat) for lon, lat in coords]))
    return lines


def _cells_for_tractor(grid: GridData, assignments: Dict[str, str], tractor_id: str) -> List[GridCell]:
    assigned_ids = {cell_id for cell_id, tid in assignments.items() if tid == tractor_id}
    return [cell for cell in grid.cells if cell.id in assigned_ids]


def _lines_in_cells(lines: Iterable[LineString], cells: Sequence[GridCell]) -> List[LineString]:
    result: List[LineString] = []
    for line in lines:
        for cell in cells:
            if line.intersects(cell.polygon):
                result.append(line)
                break
    return result


def _distance(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _order_lines_simple(lines: List[LineString], base: Tuple[float, float]) -> List[LineString]:
    remaining = lines[:]
    ordered: List[LineString] = []
    current_point = base
    while remaining:
        next_line = min(
            remaining,
            key=lambda line: min(
                _distance(current_point, line.coords[0]),
                _distance(current_point, line.coords[-1]),
            ),
        )
        ordered.append(next_line)
        remaining.remove(next_line)
        current_point = next_line.coords[-1]
    return ordered


def _order_lines_advanced(lines: List[LineString], base: Tuple[float, float]) -> List[LineString]:
    remaining = [LineString(line.coords[:]) for line in lines]
    ordered: List[LineString] = []
    current_point = base
    while remaining:
        best_index = 0
        best_score = float("inf")
        best_line = remaining[0]
        for idx, line in enumerate(remaining):
            start = (line.coords[0][0], line.coords[0][1])
            end = (line.coords[-1][0], line.coords[-1][1])
            score = min(_distance(current_point, start), _distance(current_point, end))
            if score < best_score:
                best_score = score
                best_index = idx
                if _distance(current_point, end) < _distance(current_point, start):
                    best_line = LineString(list(reversed(line.coords)))
                else:
                    best_line = line
        ordered.append(best_line)
        remaining.pop(best_index)
        current_point = (best_line.coords[-1][0], best_line.coords[-1][1])
    return ordered


def _directions_polyline(
    start: Tuple[float, float],
    end: Tuple[float, float],
    settings: Dict,
    log,
) -> List[Tuple[float, float]]:
    api_key = _env_value("GOOGLE_API_KEY")
    if not api_key:
        log("[ROUTE] GOOGLE_API_KEY отсутствует, используем прямую линию")
        return [start, end]
    params = {
        "origin": f"{start[1]},{start[0]}",
        "destination": f"{end[1]},{end[0]}",
        "mode": settings.get("travel_mode", "driving"),
        "key": api_key,
    }
    try:
        response = requests.get("https://maps.googleapis.com/maps/api/directions/json", params=params, timeout=15)
        response.raise_for_status()
        data = response.json()
        legs = data.get("routes", [{}])[0].get("legs", [])
        points: List[Tuple[float, float]] = []
        for leg in legs:
            for step in leg.get("steps", []):
                polyline = step.get("polyline", {}).get("points")
                if polyline:
                    points.extend(_decode_polyline(polyline))
        if not points:
            log("[ROUTE] Directions API вернул пустой ответ, fallback на прямую")
        return points or [start, end]
    except requests.RequestException as exc:
        log(f"[ROUTE] Ошибка Google Directions: {exc}")
        return [start, end]


def _decode_polyline(polyline: str) -> List[Tuple[float, float]]:
    index, lat, lng = 0, 0, 0
    coordinates = []

    while index < len(polyline):
        shift, result = 0, 0
        while True:
            b = ord(polyline[index]) - 63
            index += 1
            result |= (b & 0x1F) << shift
            shift += 5
            if b < 0x20:
                break
        delta_lat = ~(result >> 1) if result & 1 else (result >> 1)
        lat += delta_lat

        shift, result = 0, 0
        while True:
            b = ord(polyline[index]) - 63
            index += 1
            result |= (b & 0x1F) << shift
            shift += 5
            if b < 0x20:
                break
        delta_lng = ~(result >> 1) if result & 1 else (result >> 1)
        lng += delta_lng

        coordinates.append((lng / 1e5, lat / 1e5))
    return coordinates


def build_routes(socketio) -> Dict[str, List[List[Tuple[float, float]]]]:
    settings = get_settings()
    _validate_base(settings)

    assignments = load_assignments()
    if not assignments:
        raise RouteBuildError("Нет назначений клеток тракторам")

    grid = load_grid()
    lines = _load_roads_linestrings()

    base_point = (settings["base_lon"], settings["base_lat"])

    routes: Dict[str, List[List[Tuple[float, float]]]] = defaultdict(list)
    total_units = settings["n_units"]

    def log(message: str) -> None:
        socketio.emit("log", {"msg": message})

    for idx in range(1, total_units + 1):
        tractor_id = f"tractor_{idx:02d}"
        cells = _cells_for_tractor(grid, assignments, tractor_id)
        tractor_lines = _lines_in_cells(lines, cells)
        if not tractor_lines:
            log(f"Трактор {idx:02d}: нет линий в назначенных клетках")
            continue
        if settings.get("advanced_opt"):
            ordered = _order_lines_advanced(tractor_lines, base_point)
        else:
            ordered = _order_lines_simple(tractor_lines, base_point)

        current_point = base_point
        for step_index, line in enumerate(ordered, start=1):
            start = (line.coords[0][0], line.coords[0][1])
            log(f"Трактор {idx:02d}: переезд к линии длиной {line.length:.2f}")
            if not settings.get("use_base_as_start") and step_index == 1:
                drive_segment = [start]
            else:
                drive_segment = _directions_polyline(current_point, start, settings, log)
            if len(drive_segment) >= 2:
                socketio.emit(
                    "route_segment",
                    {"tractor_id": tractor_id, "type": "drive", "coords": [(lat, lon) for lon, lat in drive_segment]},
                )
                routes[tractor_id].append([(lon, lat) for lon, lat in drive_segment])

            socketio.emit(
                "route_segment",
                {
                    "tractor_id": tractor_id,
                    "type": "line",
                    "coords": [(lat, lon) for lon, lat in line.coords],
                },
            )
            routes[tractor_id].append([(lon, lat) for lon, lat in line.coords])
            current_point = (line.coords[-1][0], line.coords[-1][1])
            socketio.emit(
                "progress",
                {
                    "stage": "routing",
                    "step": step_index,
                    "total": len(ordered),
                    "percent": int((step_index / max(len(ordered), 1)) * 100),
                },
            )
        socketio.emit("log", {"msg": f"Трактор {idx:02d}: обработано {len(ordered)} линий"})
        socketio.emit(
            "progress",
            {
                "stage": "routing_units",
                "step": idx,
                "total": total_units,
                "percent": int((idx / max(total_units, 1)) * 100),
            },
        )

    export_routes_kml(routes)
    socketio.emit(
        "progress",
        {
            "stage": "export",
            "step": 1,
            "total": 1,
            "percent": 100,
        },
    )
    return routes


__all__ = ["build_routes", "RouteBuildError"]


def _env_value(name: str) -> str:
    if name in os.environ and os.environ[name]:
        return os.environ[name]
    values = {}
    if ENV_EXAMPLE.exists():
        values.update(dotenv_values(str(ENV_EXAMPLE)))
    if ENV_FILE.exists():
        values.update(dotenv_values(str(ENV_FILE)))
    return values.get(name, "") or ""
