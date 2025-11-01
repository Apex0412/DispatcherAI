from __future__ import annotations

import os
from collections import deque
from typing import Dict, List, Optional, Set

from flask import Flask, jsonify, render_template, request
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

from kml_utils import grid_over_polygon, load_geo_polygon, load_road_lines_as_geojson
from routing_engine import run_async
from state import AppState

app = Flask(__name__, static_folder="static", template_folder="templates")
state = AppState()

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
GEO_PATH = os.path.join(DATA_DIR, "GEO.kml")
ROADS_PATH = os.path.join(DATA_DIR, "RoadCity.kml")


@app.route("/")
def index() -> str:
    return render_template("index.html")


@app.get("/api/config")
def get_config():
    return jsonify(state.get_config())


@app.post("/api/config")
def update_config():
    payload = request.get_json(force=True) or {}
    state.update_config(payload)
    state.log("Настройки обновлены")
    return jsonify({"ok": True, "config": state.get_config()})


@app.post("/api/validate_key")
def validate_key():
    payload = request.get_json(force=True) or {}
    key = payload.get("google_key", "")
    if not key:
        state.set_google_key("", False)
        return jsonify({"ok": False, "message": "Ключ не задан"})
    import requests

    params = {
        "origin": "54.9201,37.4082",
        "destination": "54.9210,37.4100",
        "mode": "driving",
        "key": key,
    }
    try:
        response = requests.get(
            "https://maps.googleapis.com/maps/api/directions/json", params=params, timeout=10
        )
        response.raise_for_status()
        data = response.json()
    except Exception as exc:
        state.set_google_key(key, False)
        return jsonify({"ok": False, "message": f"Ошибка запроса: {exc}"})
    if data.get("status") == "OK":
        state.set_google_key(key, True)
        return jsonify({"ok": True, "message": "Ключ подтверждён"})
    state.set_google_key(key, False)
    return jsonify({"ok": False, "message": data.get("status", "Неизвестная ошибка")})


@app.get("/api/load")
def load_data():
    try:
        polygon = load_geo_polygon(GEO_PATH)
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)})
    try:
        roads_geojson = load_road_lines_as_geojson(ROADS_PATH, polygon)
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)})
    state.set_city_polygon(mapping(polygon), polygon)
    state.set_roads_geojson(roads_geojson)
    polygon_geojson = mapping(polygon)
    response = {
        "ok": True,
        "polygon": polygon_geojson,
        "roads": state.get_colored_roads(),
        "assignments": state.get_assignment_snapshot(),
        "colors": state.get_tractor_colors(),
    }
    grid = state.get_colored_grid()
    if grid:
        response["grid"] = grid
    return jsonify(response)


@app.post("/api/grid")
def generate_grid():
    payload = request.get_json(force=True) or {}
    cells = int(payload.get("cells", state.grid_cells))
    if not state.city_polygon:
        return jsonify({"ok": False, "error": "Сначала загрузите геозону"})
    try:
        grid = grid_over_polygon(state.city_polygon, cells)
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)})
    state.set_grid_geojson(grid)
    return jsonify({"ok": True, "grid": state.get_colored_grid(), "assignments": state.get_assignment_snapshot()})


@app.post("/api/assign/cell")
def assign_cell():
    payload = request.get_json(force=True) or {}
    if not payload:
        return jsonify({"ok": False, "error": "Пустой запрос"})
    cell_id = payload.get("cell_id")
    tractor = payload.get("tractor")
    if not cell_id or tractor is None:
        return jsonify({"ok": False, "error": "Неверные параметры"})
    if not state.assign_cell(cell_id, int(tractor)):
        return jsonify({"ok": False, "error": "Ячейка не найдена"})
    return jsonify(
        {
            "ok": True,
            "assignments": state.get_assignment_snapshot(),
            "grid": state.get_colored_grid(),
        }
    )


@app.post("/api/assign/line")
def assign_line():
    payload = request.get_json(force=True) or {}
    if not payload:
        return jsonify({"ok": False, "error": "Пустой запрос"})
    line_id = payload.get("line_id")
    tractor = payload.get("tractor")
    if not line_id or tractor is None:
        return jsonify({"ok": False, "error": "Неверные параметры"})
    if not state.assign_line(line_id, int(tractor)):
        return jsonify({"ok": False, "error": "Линия не найдена"})
    return jsonify(
        {
            "ok": True,
            "assignments": state.get_assignment_snapshot(),
            "roads": state.get_colored_roads(),
        }
    )


@app.post("/api/assign/clear")
def clear_assignments():
    state.clear_assignments()
    return jsonify(
        {
            "ok": True,
            "assignments": state.get_assignment_snapshot(),
            "grid": state.get_colored_grid(),
            "roads": state.get_colored_roads(),
        }
    )


def _build_adjacency(features: List[Dict]) -> Dict[str, Set[str]]:
    adjacency: Dict[str, Set[str]] = {}
    geometries: Dict[str, object] = {}
    for feature in features:
        fid = feature.get("id")
        if not fid:
            continue
        geometries[fid] = shape(feature["geometry"])
        adjacency[fid] = set()
    ids = list(geometries.keys())
    for i, left_id in enumerate(ids):
        left_geom = geometries[left_id]
        for right_id in ids[i + 1 :]:
            right_geom = geometries[right_id]
            if left_geom.touches(right_geom) or left_geom.intersects(right_geom):
                adjacency[left_id].add(right_id)
                adjacency[right_id].add(left_id)
    return adjacency


def _select_seed_cells(features: List[Dict], tractors: int) -> List[str]:
    centroids = []
    for feature in features:
        fid = feature.get("id")
        if not fid:
            continue
        centroid = shape(feature["geometry"]).centroid
        centroids.append((fid, centroid.x, centroid.y))
    centroids.sort(key=lambda item: (item[1], item[2]))
    if not centroids:
        return []
    step = max(1, len(centroids) // tractors)
    seeds: List[str] = []
    for idx in range(tractors):
        pos = min(idx * step, len(centroids) - 1)
        seeds.append(centroids[pos][0])
    return seeds


def _auto_assign_cells(features: List[Dict], tractors: int) -> Dict[str, int]:
    if not features or tractors <= 0:
        return {}
    adjacency = _build_adjacency(features)
    features_by_id = {feature.get("id"): feature for feature in features if feature.get("id")}
    unassigned: Set[str] = set(features_by_id.keys())
    seeds = _select_seed_cells(features, tractors)
    assignments: Dict[str, int] = {}
    queues: Dict[int, deque[str]] = {}
    for tractor, fid in enumerate(seeds, start=1):
        if fid and fid in unassigned:
            assignments[fid] = tractor
            unassigned.remove(fid)
            queues[tractor] = deque([fid])
        else:
            queues[tractor] = deque()
    if unassigned:
        for tractor in range(1, tractors + 1):
            if not queues[tractor] and unassigned:
                fid = unassigned.pop()
                assignments[fid] = tractor
                queues[tractor].append(fid)
    while unassigned:
        progress = False
        for tractor in range(1, tractors + 1):
            queue = queues.get(tractor)
            if not queue:
                continue
            current = queue.popleft()
            for neighbor in adjacency.get(current, set()):
                if neighbor in unassigned:
                    assignments[neighbor] = tractor
                    unassigned.remove(neighbor)
                    queue.append(neighbor)
                    progress = True
        if not progress:
            fid = unassigned.pop()
            target_centroid = shape(features_by_id[fid]["geometry"]).centroid
            if assignments:
                nearest = min(
                    assignments.items(),
                    key=lambda pair: target_centroid.distance(
                        shape(features_by_id[pair[0]]["geometry"]).centroid
                    ),
                )
                assignments[fid] = nearest[1]
            else:
                assignments[fid] = 1
            queues.setdefault(assignments[fid], deque()).append(fid)
    return assignments


def _auto_assign_lines(
    roads: List[Dict],
    tractors: int,
    cell_assignments: Optional[Dict[str, int]] = None,
    cell_features: Optional[List[Dict]] = None,
    existing: Optional[Dict[str, int]] = None,
) -> Dict[str, int]:
    assignments = dict(existing or {})
    manual_ids = set(assignments.keys())
    if not roads:
        return assignments
    if cell_assignments and cell_features:
        cell_map = {feature.get("id"): shape(feature["geometry"]) for feature in cell_features if feature.get("id")}
        tractor_polygons: Dict[int, object] = {}
        for fid, tractor in cell_assignments.items():
            geom = cell_map.get(fid)
            if not geom:
                continue
            tractor_polygons.setdefault(tractor, []).append(geom)
        tractor_polygons = {
            tractor: unary_union(geoms) for tractor, geoms in tractor_polygons.items()
        }
    else:
        tractor_polygons = {}
    fallback_counter = 0
    for feature in roads:
        fid = feature.get("id")
        if not fid or fid in manual_ids:
            continue
        geom = shape(feature["geometry"])
        best_tractor = None
        best_overlap = 0.0
        for tractor, union_geom in tractor_polygons.items():
            overlap = geom.intersection(union_geom.buffer(1e-6)).length
            if overlap > best_overlap:
                best_overlap = overlap
                best_tractor = tractor
        if best_tractor is None:
            tractor = (fallback_counter % tractors) + 1
            fallback_counter += 1
            assignments[fid] = tractor
        else:
            assignments[fid] = best_tractor
    return assignments


@app.post("/api/auto_assign")
def auto_assign():
    payload = request.get_json(force=True) or {}
    mode = payload.get("mode", "grid")
    if mode not in {"grid", "roads", "both"}:
        return jsonify({"ok": False, "error": "Неверный режим"})
    grid_features = state.grid_geojson.get("features", []) if state.grid_geojson else []
    road_features = state.roads_geojson.get("features", []) if state.roads_geojson else []
    tractors = state.tractors
    if mode in {"grid", "both"}:
        assignments = _auto_assign_cells(grid_features, tractors)
        state.replace_cell_assignments(assignments)
    else:
        assignments = dict(state.assign_cells)
    line_assignments = dict(state.assign_lines)
    if mode in {"roads", "both"}:
        line_assignments = _auto_assign_lines(
            road_features,
            tractors,
            assignments if mode == "both" else None,
            grid_features if mode == "both" else None,
            existing=state.assign_lines,
        )
        state.replace_line_assignments(line_assignments)
    state.save_session()
    return jsonify(
        {
            "ok": True,
            "cells": assignments,
            "lines": line_assignments,
            "grid": state.get_colored_grid(),
            "roads": state.get_colored_roads(),
            "colors": state.get_tractor_colors(),
        }
    )


@app.post("/api/build")
def build_routes():
    if state.is_running:
        return jsonify({"ok": False, "error": "Маршрутизация уже выполняется"})
    if not state.roads_geojson:
        return jsonify({"ok": False, "error": "Нет дорожных линий"})
    run_async(state)
    state.log("Маршрутизация запущена")
    return jsonify({"ok": True})


@app.get("/api/status")
def get_status():
    assignments = state.get_assignment_snapshot()
    return jsonify(
        {
            "running": state.is_running,
            "eta": state.get_eta(),
            "log": state.get_log_tail(200),
            "google_ok": state.google_ok,
            "assign_cells": assignments["cells"],
            "assign_lines": assignments["lines"],
            "tractor_colors": state.get_tractor_colors(),
            "progress": state.get_progress(),
        }
    )


@app.get("/api/routes")
def get_routes():
    return jsonify(state.get_routes_geojson())


@app.get("/api/export_kml")
def export_kml():
    routes = state.get_routes_geojson()
    if not routes.get("features"):
        return jsonify({"ok": False, "error": "Маршруты отсутствуют"})
    from simplekml import Kml

    kml = Kml()
    for feature in routes.get("features", []):
        props = feature.get("properties", {})
        coords = feature.get("geometry", {}).get("coordinates", [])
        name = f"Трактор {props.get('tractor', '?'):02d} — {props.get('distance_km', 0):.2f} км"
        linestring = kml.newlinestring(name=name)
        linestring.coords = [(lon, lat) for lon, lat in coords]
        color = props.get("color", "#ff0000")
        aabbggrr = "ff" + color[5:7] + color[3:5] + color[1:3]
        linestring.style.linestyle.color = aabbggrr
        linestring.style.linestyle.width = 4
    export_path = os.path.join(DATA_DIR, "routes_export.kml")
    kml.save(export_path)
    return jsonify({"ok": True, "file": "routes_export.kml"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
