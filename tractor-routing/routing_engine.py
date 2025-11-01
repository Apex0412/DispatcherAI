"""Routing logic for tractors combining fixed road lines with Directions jumps."""

from __future__ import annotations

import json
import math
import os
import threading
import time
from typing import Dict, Iterable, List, Sequence, Tuple

import requests
from shapely.geometry import LineString, Point

from state import AppState

REQUEST_PAUSE = 0.35


def _haversine(p1: Tuple[float, float], p2: Tuple[float, float]) -> float:
    lon1, lat1 = p1
    lon2, lat2 = p2
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _line_length_km(coords: Sequence[Tuple[float, float]]) -> float:
    return sum(_haversine(coords[i], coords[i + 1]) for i in range(len(coords) - 1))


def _format_eta(seconds: float) -> str:
    if seconds <= 0:
        return "--"
    minutes, sec = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours > 0:
        return f"{hours:d}ч {minutes:02d}м"
    if minutes > 0:
        return f"{minutes:d}м {sec:02d}с"
    return f"{sec:d}с"


def _load_base_coordinates(base_path: str) -> Tuple[float, float]:
    if not os.path.exists(base_path):
        raise FileNotFoundError("Отсутствует файл BASE.json")
    with open(base_path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)
    lat = float(payload.get("lat"))
    lon = float(payload.get("lon"))
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise ValueError("Неверные координаты базы")
    if abs(lat) < 1e-6 and abs(lon) < 1e-6:
        raise ValueError("Неверные координаты базы")
    return lat, lon


def _decode_polyline(points: Iterable[Dict]) -> List[Tuple[float, float]]:
    coords: List[Tuple[float, float]] = []
    for step in points:
        lat = step["lat"]
        lng = step["lng"]
        coords.append((lng, lat))
    return coords


def _request_directions(state: AppState, origin: Tuple[float, float], destination: Tuple[float, float]) -> List[Tuple[float, float]]:
    if not state.google_key:
        state.log("[GOOGLE] ключ отсутствует, переезды будут прямыми сегментами")
        return []
    params = {
        "origin": f"{origin[1]},{origin[0]}",
        "destination": f"{destination[1]},{destination[0]}",
        "mode": state.travel_mode,
        "key": state.google_key,
    }
    try:
        response = requests.get("https://maps.googleapis.com/maps/api/directions/json", params=params, timeout=20)
        response.raise_for_status()
        data = response.json()
    except Exception as exc:
        state.log(f"[GOOGLE] запрос не удался: {exc}")
        return []
    if data.get("status") != "OK":
        state.log(f"[GOOGLE] ошибка: {data.get('status')}")
        return []
    coords: List[Tuple[float, float]] = []
    for route in data.get("routes", []):
        for leg in route.get("legs", []):
            for step in leg.get("steps", []):
                start_loc = step.get("start_location")
                end_loc = step.get("end_location")
                if start_loc:
                    coords.append((start_loc["lng"], start_loc["lat"]))
                if end_loc:
                    coords.append((end_loc["lng"], end_loc["lat"]))
    return coords


def _extend_path(path: List[Tuple[float, float]], new_points: List[Tuple[float, float]]) -> None:
    for point in new_points:
        if path and path[-1] == point:
            continue
        path.append(point)


def _select_next_line(current: Tuple[float, float], remaining: Dict[str, LineString]) -> Tuple[str, LineString]:
    closest_id = None
    closest_geom = None
    closest_distance = float("inf")
    current_point = Point(current)
    for line_id, geom in remaining.items():
        distance = current_point.distance(geom)
        if distance < closest_distance:
            closest_distance = distance
            closest_geom = geom
            closest_id = line_id
    if closest_id is None or closest_geom is None:
        raise RuntimeError("Не найдена следующая линия")
    return closest_id, closest_geom


def _assemble_line_coords(geom: LineString) -> List[Tuple[float, float]]:
    return [(x, y) for x, y in geom.coords]


def build_routes_for_all(state: AppState) -> None:
    base_path = os.path.join(os.path.dirname(__file__), "data", "BASE.json")
    try:
        base_lat, base_lon = _load_base_coordinates(base_path)
    except Exception as exc:
        state.log(f"[ROUTING] {exc}")
        state.is_running = False
        state.clear_progress()
        state.set_eta("")
        return

    with state.lock:
        road_features = list(state.roads_geojson.get("features", [])) if state.roads_geojson else []
        manual_assignments = dict(state.assign_lines) if state.use_roads else {}
        cell_assignments = dict(state.assign_cells)
        grid_features = list(state.grid_geojson.get("features", [])) if state.grid_geojson else []
        tractors = state.tractors
        use_grid = state.use_grid

    if not road_features:
        state.log("[ROUTING] Нет дорожных сегментов")
        state.is_running = False
        state.clear_progress()
        state.set_eta("")
        return

    from shapely.geometry import shape
    tractor_cells: Dict[int, List[LineString]] = {i: [] for i in range(1, tractors + 1)}
    if use_grid and grid_features:
        for feature in grid_features:
            fid = feature.get("id")
            if not fid:
                continue
            tractor = cell_assignments.get(fid)
            if not tractor:
                continue
            tractor_cells.setdefault(tractor, []).append(shape(feature["geometry"]))

    tractor_lines: Dict[int, Dict[str, LineString]] = {i: {} for i in range(1, tractors + 1)}
    remaining_lines: Dict[str, LineString] = {}
    for feature in road_features:
        fid = feature.get("id")
        if not fid:
            continue
        geom = shape(feature["geometry"])
        remaining_lines[fid] = geom
    # Manual assignments
    for fid, tractor in manual_assignments.items():
        geom = remaining_lines.get(fid)
        if geom is None:
            continue
        tractor_lines.setdefault(tractor, {})[fid] = geom
        remaining_lines.pop(fid, None)

    # Grid based assignments
    if use_grid and tractor_cells:
        for fid, geom in list(remaining_lines.items()):
            best_tractor = None
            best_overlap = 0.0
            for tractor, cells in tractor_cells.items():
                if not cells:
                    continue
                for cell in cells:
                    overlap = geom.intersection(cell.buffer(1e-6)).length
                    if overlap > best_overlap:
                        best_overlap = overlap
                        best_tractor = tractor
            if best_tractor:
                tractor_lines.setdefault(best_tractor, {})[fid] = geom
                remaining_lines.pop(fid, None)

    # Distribute leftovers evenly
    leftover_keys = list(remaining_lines.keys())
    for index, fid in enumerate(leftover_keys):
        tractor = (index % tractors) + 1
        tractor_lines.setdefault(tractor, {})[fid] = remaining_lines[fid]

    routes_features: List[Dict] = []
    total_targets = sum(len(lines) for lines in tractor_lines.values())
    processed_lines = 0
    state.set_progress("Маршрутизация", 0, max(1, total_targets))
    start_time = time.time()

    for tractor in range(1, tractors + 1):
        assigned = dict(tractor_lines.get(tractor, {}))
        if not assigned:
            state.log(f"[ROUTING] Трактор {tractor:02d}: нет линий для маршрута")
            continue
        state.log(f"[ROUTING] Трактор {tractor:02d}: старт маршрута, линий {len(assigned)}")
        current_point = (base_lon, base_lat)
        path: List[Tuple[float, float]] = [current_point]
        used_lines: set[str] = set()
        total_distance = 0.0
        while assigned:
            try:
                next_id, geom = _select_next_line(current_point, assigned)
            except RuntimeError:
                break
            line_coords = _assemble_line_coords(geom)
            jump_target = line_coords[0]
            state.log(
                f"Трактор {tractor:02d}: переезд от {current_point[1]:.5f},{current_point[0]:.5f} к линии {next_id}"
            )
            jump_points = _request_directions(state, current_point, jump_target)
            if not jump_points:
                jump_points = [current_point, jump_target]
                state.log(
                    f"Трактор {tractor:02d}: используется прямой переезд к {next_id} (fallback)"
                )
            else:
                state.log(
                    f"Трактор {tractor:02d}: переезд к {next_id} — получено {len(jump_points)} точек"
                )
            _extend_path(path, jump_points)
            state.log(f"Трактор {tractor:02d}: прохожу линию {next_id} ({len(line_coords)} точек)")
            _extend_path(path, line_coords)
            total_distance = _line_length_km(path)
            current_point = line_coords[-1]
            used_lines.add(next_id)
            assigned.pop(next_id, None)
            state.log(
                f"Трактор {tractor:02d}: добавлена линия {next_id}, длина маршрута {total_distance:.2f} км"
            )
            processed_lines += 1
            state.advance_progress()
            elapsed = max(0.0, time.time() - start_time)
            if processed_lines > 0 and total_targets > 0:
                avg = elapsed / processed_lines
                remaining = max(0, total_targets - processed_lines)
                eta_seconds = avg * remaining
                state.set_eta(f"~{_format_eta(eta_seconds)}")
            time.sleep(REQUEST_PAUSE)
            if total_distance >= state.limit_km:
                state.log(f"Трактор {tractor:02d}: достигнут лимит {state.limit_km:.1f} км")
                break
        feature = {
            "type": "Feature",
            "id": f"R{tractor}",
            "properties": {
                "tractor": tractor,
                "distance_km": round(total_distance, 3),
                "color": state.get_tractor_color(tractor),
            },
            "geometry": {
                "type": "LineString",
                "coordinates": path,
            },
        }
        state.log(
            f"[ROUTING] Трактор {tractor:02d}: завершён маршрут, длина {total_distance:.2f} км, сегментов {len(used_lines)}"
        )
        routes_features.append(feature)

    state.set_routes_geojson({"type": "FeatureCollection", "features": routes_features})
    state.log("[ROUTING] Построение маршрутов завершено")
    state.is_running = False
    state.set_eta("")
    state.clear_progress()


def run_async(state: AppState) -> threading.Thread:
    state.is_running = True
    state.reset_routes()
    state.set_eta("В работе…")
    state.set_progress("Подготовка", 0, 1)
    thread = threading.Thread(target=build_routes_for_all, args=(state,), daemon=True)
    thread.start()
    return thread
