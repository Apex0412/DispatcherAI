import json
import os
import threading
import time
from typing import Dict, List, Optional

from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry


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

        self.routes_geojson: Dict = {
            "type": "FeatureCollection",
            "features": [],
        }

        self._log: List[str] = []
        self._eta: str = ""
        self.is_running: bool = False

        self.load_session()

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
        with self.lock:
            self.roads_geojson = roads_geojson
        self.log("Дорожных сегментов: %d" % len(roads_geojson.get("features", [])))

    def set_grid_geojson(self, grid_geojson: Dict) -> None:
        with self.lock:
            self.grid_geojson = grid_geojson
        self.log("Сетка обновлена: %d ячеек" % len(grid_geojson.get("features", [])))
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
        self.save_session()
        return True

    def replace_cell_assignments(self, assignments: Dict[str, int]) -> None:
        with self.lock:
            self.assign_cells = {k: int(v) for k, v in assignments.items()}
        self.save_session()

    def replace_line_assignments(self, assignments: Dict[str, int]) -> None:
        with self.lock:
            self.assign_lines = {k: int(v) for k, v in assignments.items()}
        self.save_session()

    def clear_assignments(self) -> None:
        with self.lock:
            self.assign_cells = {}
            self.assign_lines = {}
        self.save_session()

    # ------------------------------------------------------------------
    # Routes access
    def get_routes_geojson(self) -> Dict:
        with self.lock:
            return self.routes_geojson

    def set_routes_geojson(self, routes_geojson: Dict) -> None:
        with self.lock:
            self.routes_geojson = routes_geojson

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
