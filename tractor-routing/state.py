import json
import os
import random
import threading
import time
from typing import Dict, List, Optional

from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry


COLOR_PALETTE = [
    "#e41a1c",
    "#377eb8",
    "#4daf4a",
    "#984ea3",
    "#ff7f00",
    "#ffff33",
    "#a65628",
    "#f781bf",
    "#999999",
    "#1b9e77",
    "#d95f02",
    "#7570b3",
    "#e7298a",
    "#66a61e",
    "#a6cee3",
]


SESSION_PATH = os.path.join(os.path.dirname(__file__), "data", "session.json")


class AppState:
    """Thread-safe container for configuration, assignments, and runtime data."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.tractors: int = 4
        self.limit_km: float = 30.0
        self.travel_mode: str = "driving"
        self.max_waypoints: int = 23
        self.use_grid: bool = True
        self.use_roads: bool = True
        self.grid_cells: int = 64
        self.google_key: str = ""
        self.google_ok: bool = False

        self.city_polygon: Optional[BaseGeometry] = None
        self.city_polygon_geojson: Optional[Dict] = None
        self.roads_geojson: Optional[Dict] = None
        self.grid_geojson: Optional[Dict] = None

        self.assign_cells: Dict[str, int] = {}
        self.assign_lines: Dict[str, int] = {}

        self.tractor_colors: Dict[int, str] = {}

        self.routes_geojson: Dict = {
            "type": "FeatureCollection",
            "features": [],
        }

        self._log: List[str] = []
        self._eta: str = ""
        self.is_running: bool = False

        self._progress = {"stage": "", "current": 0, "total": 0}

        self.load_session()
        self._ensure_tractor_colors()

    # ------------------------------------------------------------------
    # Internal helpers
    def _pick_new_color(self, used: Optional[List[str]] = None) -> str:
        used = set(used or [])
        palette = COLOR_PALETTE[:]
        random.shuffle(palette)
        for candidate in palette:
            if candidate not in used:
                return candidate
        while True:
            color = "#" + "".join(random.choice("0123456789ABCDEF") for _ in range(6))
            if color not in used:
                return color

    def _ensure_tractor_colors(self) -> None:
        with self.lock:
            current_ids = set(range(1, self.tractors + 1))
            existing_ids = set(self.tractor_colors.keys())
            changed = False
            if existing_ids - current_ids:
                for tid in list(existing_ids):
                    if tid not in current_ids:
                        self.tractor_colors.pop(tid, None)
                        changed = True
            used_colors = list(self.tractor_colors.values())
            for tid in sorted(current_ids):
                if tid not in self.tractor_colors:
                    self.tractor_colors[tid] = self._pick_new_color(used_colors)
                    used_colors.append(self.tractor_colors[tid])
                    changed = True
        if changed:
            self.save_session()

    # ------------------------------------------------------------------
    # Logging helpers
    def log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        entry = f"[{timestamp}] {message}"
        with self.lock:
            self._log.append(entry)
            if len(self._log) > 2000:
                self._log = self._log[-2000:]
        print(entry)

    def set_eta(self, eta: str) -> None:
        with self.lock:
            self._eta = eta

    def get_eta(self) -> str:
        with self.lock:
            return self._eta

    def set_progress(self, stage: str, current: int, total: int) -> None:
        with self.lock:
            self._progress = {
                "stage": stage,
                "current": max(0, current),
                "total": max(0, total),
            }

    def advance_progress(self, step: int = 1) -> None:
        with self.lock:
            current = self._progress.get("current", 0) + step
            total = max(self._progress.get("total", 0), 0)
            self._progress["current"] = max(0, current)
            self._progress["total"] = total

    def clear_progress(self) -> None:
        self.set_progress("", 0, 0)

    def get_progress(self) -> Dict:
        with self.lock:
            progress = dict(self._progress)
        total = progress.get("total", 0) or 0
        current = progress.get("current", 0)
        percent = 0
        if total > 0:
            percent = min(100, max(0, int(round((current / total) * 100))))
        progress["percent"] = percent
        return progress

    def get_log_tail(self, lines: int = 200) -> List[str]:
        with self.lock:
            if lines <= 0:
                return list(self._log)
            return self._log[-lines:]

    # ------------------------------------------------------------------
    # Configuration
    def get_config(self) -> Dict:
        with self.lock:
            return {
                "tractors": self.tractors,
                "limit_km": self.limit_km,
                "travel_mode": self.travel_mode,
                "max_waypoints": self.max_waypoints,
                "use_grid": self.use_grid,
                "use_roads": self.use_roads,
                "grid_cells": self.grid_cells,
                "google_ok": self.google_ok,
                "tractor_colors": dict(self.tractor_colors),
            }

    def update_config(self, payload: Dict) -> None:
        with self.lock:
            self.tractors = int(payload.get("tractors", self.tractors))
            self.limit_km = float(payload.get("limit_km", self.limit_km))
            self.travel_mode = payload.get("travel_mode", self.travel_mode)
            self.max_waypoints = int(payload.get("max_waypoints", self.max_waypoints))
            self.use_grid = bool(payload.get("use_grid", self.use_grid))
            self.use_roads = bool(payload.get("use_roads", self.use_roads))
            self.grid_cells = int(payload.get("grid_cells", self.grid_cells))
        self._ensure_tractor_colors()
        self.save_session()

    def set_google_key(self, key: str, valid: bool) -> None:
        with self.lock:
            self.google_key = key
            self.google_ok = valid
        self.save_session()

    # ------------------------------------------------------------------
    # Data setters
    def set_city_polygon(self, polygon_geojson: Dict, polygon_shape: BaseGeometry) -> None:
        with self.lock:
            self.city_polygon = polygon_shape
            self.city_polygon_geojson = polygon_geojson
        vertex_count = 0
        try:
            vertex_count = len(getattr(polygon_shape, "exterior").coords)
        except Exception:
            vertex_count = 0
        self.log(f"Геополигон загружен: {vertex_count} вершин")

    def set_roads_geojson(self, roads_geojson: Dict) -> None:
        removed: List[str] = []
        with self.lock:
            self.roads_geojson = roads_geojson
            valid_ids = {feat.get("id") for feat in roads_geojson.get("features", [])}
            removed = [key for key in list(self.assign_lines) if key not in valid_ids]
            for key in removed:
                self.assign_lines.pop(key, None)
        self.log("Дорожных сегментов: %d" % len(roads_geojson.get("features", [])))
        if removed:
            self.log(f"[ASSIGN] Сброшено {len(removed)} назначений линий вне актуального набора")

    def set_grid_geojson(self, grid_geojson: Dict) -> None:
        removed: List[str] = []
        with self.lock:
            self.grid_geojson = grid_geojson
            valid_ids = {feat.get("id") for feat in grid_geojson.get("features", [])}
            removed = [key for key in list(self.assign_cells) if key not in valid_ids]
            for key in removed:
                self.assign_cells.pop(key, None)
        self.log("Сетка обновлена: %d ячеек" % len(grid_geojson.get("features", [])))
        if removed:
            self.log(f"[ASSIGN] Сброшено {len(removed)} назначений клеток вне сетки")
        self.save_session()

    def reset_routes(self) -> None:
        with self.lock:
            self.routes_geojson = {"type": "FeatureCollection", "features": []}

    # ------------------------------------------------------------------
    # Assignments
    def assign_cell(self, cell_id: str, tractor: int) -> bool:
        with self.lock:
            if not self.grid_geojson:
                return False
            valid_ids = {feat.get("id") for feat in self.grid_geojson.get("features", [])}
            if cell_id not in valid_ids:
                return False
            self.assign_cells[cell_id] = int(tractor)
        self.log(f"[ASSIGN] Клетка {cell_id} -> трактор {int(tractor):02d}")
        self.save_session()
        return True

    def assign_line(self, line_id: str, tractor: int) -> bool:
        with self.lock:
            if not self.roads_geojson:
                return False
            valid_ids = {feat.get("id") for feat in self.roads_geojson.get("features", [])}
            if line_id not in valid_ids:
                return False
            self.assign_lines[line_id] = int(tractor)
        self.log(f"[ASSIGN] Линия {line_id} -> трактор {int(tractor):02d}")
        self.save_session()
        return True

    def replace_cell_assignments(self, assignments: Dict[str, int]) -> None:
        with self.lock:
            self.assign_cells = {k: int(v) for k, v in assignments.items()}
        self.log("[ASSIGN] Обновлены назначения клеток (bulk)")
        self.save_session()

    def replace_line_assignments(self, assignments: Dict[str, int]) -> None:
        with self.lock:
            self.assign_lines = {k: int(v) for k, v in assignments.items()}
        self.log("[ASSIGN] Обновлены назначения линий (bulk)")
        self.save_session()

    def clear_assignments(self) -> None:
        with self.lock:
            self.assign_cells = {}
            self.assign_lines = {}
        self.log("[ASSIGN] Очистка назначений")
        self.save_session()

    def get_assignment_snapshot(self) -> Dict[str, Dict[str, int]]:
        with self.lock:
            return {
                "cells": dict(self.assign_cells),
                "lines": dict(self.assign_lines),
            }

    def _copy_feature_with_color(self, feature: Dict, tractor: Optional[int]) -> Dict:
        new_feature = {k: v for k, v in feature.items() if k != "properties"}
        props = dict(feature.get("properties", {}))
        if tractor:
            props["tractor"] = tractor
            props["color"] = self.get_tractor_color(tractor)
        new_feature["properties"] = props
        return new_feature

    def get_colored_grid(self) -> Optional[Dict]:
        with self.lock:
            if not self.grid_geojson:
                return None
            assignments = dict(self.assign_cells)
            features = [
                self._copy_feature_with_color(feature, assignments.get(feature.get("id")))
                for feature in self.grid_geojson.get("features", [])
            ]
        return {"type": "FeatureCollection", "features": features}

    def get_colored_roads(self) -> Optional[Dict]:
        with self.lock:
            if not self.roads_geojson:
                return None
            assignments = dict(self.assign_lines)
            features = [
                self._copy_feature_with_color(feature, assignments.get(feature.get("id")))
                for feature in self.roads_geojson.get("features", [])
            ]
        return {"type": "FeatureCollection", "features": features}

    # ------------------------------------------------------------------
    # Routes access
    def get_routes_geojson(self) -> Dict:
        with self.lock:
            return self.routes_geojson

    def set_routes_geojson(self, routes_geojson: Dict) -> None:
        with self.lock:
            self.routes_geojson = routes_geojson

    def get_tractor_color(self, tractor: int) -> str:
        with self.lock:
            color = self.tractor_colors.get(tractor)
        if color:
            return color
        fallback = COLOR_PALETTE[(tractor - 1) % len(COLOR_PALETTE)]
        return fallback

    def get_tractor_colors(self) -> Dict[int, str]:
        with self.lock:
            return dict(self.tractor_colors)

    # ------------------------------------------------------------------
    # Persistence
    def load_session(self) -> None:
        if not os.path.exists(SESSION_PATH):
            return
        try:
            with open(SESSION_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception as exc:
            print(f"Не удалось загрузить сессию: {exc}")
            return
        config = data.get("config", {})
        self.tractors = int(config.get("tractors", self.tractors))
        self.limit_km = float(config.get("limit_km", self.limit_km))
        self.travel_mode = config.get("travel_mode", self.travel_mode)
        self.max_waypoints = int(config.get("max_waypoints", self.max_waypoints))
        self.use_grid = bool(config.get("use_grid", self.use_grid))
        self.use_roads = bool(config.get("use_roads", self.use_roads))
        self.grid_cells = int(config.get("grid_cells", self.grid_cells))
        self.assign_cells = {k: int(v) for k, v in data.get("assign_cells", {}).items()}
        self.assign_lines = {k: int(v) for k, v in data.get("assign_lines", {}).items()}
        self.google_key = config.get("google_key", self.google_key)
        self.google_ok = bool(config.get("google_ok", self.google_ok))
        self.tractor_colors = {int(k): v for k, v in config.get("tractor_colors", {}).items() if v}

    def save_session(self) -> None:
        payload = {
            "assign_cells": self.assign_cells,
            "assign_lines": self.assign_lines,
            "config": {
                "tractors": self.tractors,
                "limit_km": self.limit_km,
                "travel_mode": self.travel_mode,
                "max_waypoints": self.max_waypoints,
                "use_grid": self.use_grid,
                "use_roads": self.use_roads,
                "grid_cells": self.grid_cells,
                "google_key": self.google_key,
                "google_ok": self.google_ok,
                "tractor_colors": self.tractor_colors,
            },
        }
        os.makedirs(os.path.dirname(SESSION_PATH), exist_ok=True)
        with open(SESSION_PATH, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)

    # ------------------------------------------------------------------
    # Utilities
    def get_grid_shapes(self) -> Dict[str, BaseGeometry]:
        if not self.grid_geojson:
            return {}
        result: Dict[str, BaseGeometry] = {}
        for feature in self.grid_geojson.get("features", []):
            fid = feature.get("id")
            if not fid:
                continue
            result[fid] = shape(feature.get("geometry"))
        return result

    def get_line_shapes(self) -> Dict[str, BaseGeometry]:
        if not self.roads_geojson:
            return {}
        result: Dict[str, BaseGeometry] = {}
        for feature in self.roads_geojson.get("features", []):
            fid = feature.get("id")
            if not fid:
                continue
            result[fid] = shape(feature.get("geometry"))
        return result
