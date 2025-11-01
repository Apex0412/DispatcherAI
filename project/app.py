from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import eventlet
import flask
import flask_socketio
from flask import Flask, Response, jsonify, render_template, request
from flask_socketio import SocketIO

from assigner import auto_assign
from export_kml import ROUTES_FILE
from grid_utils import GRID_FILE, GridData, generate_grid, load_grid
from kml_utils import load_geozone_polygons, load_road_lines
from router import RouteBuildError, build_routes
from settings_store import DATA_DIR, env_status, get_settings, update_settings

eventlet.monkey_patch()

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dispatcher-secret")
socketio = SocketIO(app, cors_allowed_origins="*")

GEO_FILE = DATA_DIR / "GEO.kml"
ROADS_FILE = DATA_DIR / "RoadCity.kml"



def emit_log(message: str) -> None:
    timestamp = datetime.utcnow().strftime("%H:%M:%S")
    socketio.emit("log", {"msg": f"[{timestamp}] {message}"})


def load_roads_geojson() -> Dict:
    lines = load_road_lines(ROADS_FILE)
    features = []
    for idx, coords in enumerate(lines, start=1):
        features.append(
            {
                "type": "Feature",
                "id": f"road_{idx:04d}",
                "properties": {"length": len(coords)},
                "geometry": {"type": "LineString", "coordinates": [[lon, lat] for lon, lat in coords]},
            }
        )
    return {"type": "FeatureCollection", "features": features}


@app.route("/")
def index() -> str:
    return render_template("index.html")


@app.get("/api/settings")
def api_settings() -> Response:
    return jsonify(get_settings())


@app.post("/api/settings")
def api_settings_update() -> Response:
    data = request.json or {}
    before = get_settings()
    settings = update_settings(data)
    socketio.emit("settings", settings)
    emit_log("[SETTINGS] Обновлены настройки")
    if settings["grid_cells"] != before["grid_cells"]:
        emit_log("[SETTINGS] Изменены параметры сетки — пересоздание")
        socketio.start_background_task(generate_grid_async)
    return jsonify({"ok": True, "settings": settings})


@app.get("/api/grid")
def api_grid() -> Response:
    if not GRID_FILE.exists():
        return jsonify({"ok": False, "error": "grid.geojson отсутствует"}), 404
    try:
        data = json.loads(GRID_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return jsonify({"ok": False, "error": "Некорректный grid.geojson"}), 500
    return jsonify(data)


def generate_grid_async() -> None:
    settings = get_settings()
    polygons = load_geozone_polygons(GEO_FILE)
    if not polygons:
        emit_log("[GRID] Не найдены полигоны GEO.kml")
        socketio.emit("grid_status", {"ok": False, "error": "Нет полигонов геозоны"})
        return
    emit_log(f"[GRID] Загружено полигонов: {len(polygons)}")
    socketio.emit("progress", {"stage": "geo", "step": len(polygons), "total": len(polygons), "percent": 100})
    grid = generate_grid(polygons, settings["grid_cells"])
    socketio.emit("grid", grid.to_geojson())
    socketio.emit(
        "grid_status",
        {"ok": True, "cells": len(grid.cells), "grid_cells": settings["grid_cells"]},
    )
    socketio.emit(
        "progress",
        {
            "stage": "grid",
            "step": len(grid.cells),
            "total": len(grid.cells) or 1,
            "percent": 100,
        },
    )
    emit_log(f"[GRID] Сгенерировано клеток: {len(grid.cells)}")


@app.post("/api/grid/generate")
def api_grid_generate() -> Response:
    socketio.start_background_task(generate_grid_async)
    return jsonify({"ok": True})


@app.get("/api/roads")
def api_roads() -> Response:
    geojson = load_roads_geojson()
    socketio.emit("roads", geojson)
    socketio.emit(
        "progress",
        {
            "stage": "roads",
            "step": len(geojson.get("features", [])),
            "total": len(geojson.get("features", [])) or 1,
            "percent": 100,
        },
    )
    return jsonify(geojson)


def _assign_background() -> None:
    settings = get_settings()
    grid = load_grid()
    if not grid.cells:
        emit_log("[ASSIGN] Сетка не найдена")
        return
    emit_log("[ASSIGN] Старт автораспределения")
    roads_geojson = load_roads_geojson()

    def progress_cb(tractor_id: str, assigned: int, total: int) -> None:
        socketio.emit(
            "progress",
            {
                "stage": "assign",
                "step": assigned,
                "total": total,
                "percent": int((assigned / max(total, 1)) * 100),
            },
        )

    assignments = auto_assign(
        grid,
        roads_geojson,
        target_km=settings["target_km"],
        n_units=settings["n_units"],
        progress_cb=progress_cb,
        logger=emit_log,
    )
    socketio.emit("assignments", assignments)
    emit_log("[ASSIGN] Автораспределение завершено")


@app.post("/api/assign/auto")
def api_assign_auto() -> Response:
    socketio.start_background_task(_assign_background)
    return jsonify({"ok": True})


@app.post("/api/routes/clear")
def api_routes_clear() -> Response:
    socketio.emit("route_segment", {"type": "clear"})
    emit_log("[ROUTE] Маршруты очищены")
    return jsonify({"ok": True})


def _routes_background() -> None:
    emit_log("[ROUTE] Запуск построения маршрутов")
    socketio.emit(
        "progress",
        {"stage": "routing_units", "step": 0, "total": get_settings()["n_units"], "percent": 0},
    )
    try:
        build_routes(socketio)
        emit_log("[ROUTE] Построение завершено")
        socketio.emit("progress", {"stage": "routing_units", "step": 1, "total": 1, "percent": 100})
    except RouteBuildError as exc:
        emit_log(f"[ROUTE ERROR] {exc}")
        socketio.emit("progress", {"stage": "routing_units", "step": 0, "total": 1, "percent": 0})
    except Exception as exc:  # pylint: disable=broad-except
        emit_log(f"[ROUTE ERROR] {exc}")
        socketio.emit("progress", {"stage": "routing_units", "step": 0, "total": 1, "percent": 0})


@app.post("/api/routes/build")
def api_routes_build() -> Response:
    socketio.start_background_task(_routes_background)
    return jsonify({"ok": True})


@app.get("/api/health")
def api_health() -> Response:
    geo_polygons = load_geozone_polygons(GEO_FILE)
    road_lines = load_road_lines(ROADS_FILE)
    grid = load_grid()

    files_info = {
        "GEO.kml": {"exists": GEO_FILE.exists(), "polygons": len(geo_polygons)},
        "RoadCity.kml": {"exists": ROADS_FILE.exists(), "lines": len(road_lines)},
        "grid.geojson": {"exists": GRID_FILE.exists(), "cells": len(grid.cells)},
    }

    settings = get_settings()
    deps = {
        "flask": flask.__version__,
        "flask_socketio": flask_socketio.__version__,
        "eventlet": eventlet.__version__,
    }
    apis = env_status()
    health = {
        "files": files_info,
        "settings": {
            "grid_cells": settings["grid_cells"],
            "n_units": settings["n_units"],
            "target_km": settings["target_km"],
            "max_waypoints": settings["max_waypoints"],
            "use_base_as_start": settings["use_base_as_start"],
            "base_lat": settings["base_lat"],
            "base_lon": settings["base_lon"],
            "center_lat": settings["center_lat"],
            "center_lon": settings["center_lon"],
        },
        "deps": deps,
        "apis": apis,
    }

    if not files_info["GEO.kml"]["exists"] or not files_info["RoadCity.kml"]["exists"]:
        health["status"] = "error"
    elif files_info["grid.geojson"]["cells"] == 0:
        health["status"] = "warn"
    else:
        health["status"] = "ok"

    return jsonify(health)


def main() -> None:
    settings = get_settings()
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", settings.get("port", 8080)))
    socketio.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
