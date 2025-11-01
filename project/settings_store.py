import json
from pathlib import Path
from typing import Any, Dict

from dotenv import dotenv_values

DATA_DIR = Path(__file__).resolve().parent / "data"
SETTINGS_FILE = DATA_DIR / "settings.json"
ENV_FILE = Path(__file__).resolve().parent / ".env"
ENV_EXAMPLE = Path(__file__).resolve().parent / ".env.example"

DEFAULTS = {
    "GRID_CELLS": 20,
    "N_UNITS": 8,
    "TARGET_KM": 30,
    "MAX_WAYPOINTS": 23,
    "TRAVEL_MODE": "driving",
    "USE_BASE_AS_START": True,
    "BASE_LAT": 54.909901,
    "BASE_LON": 37.363422,
    "CENTER_LAT": 54.920101,
    "CENTER_LON": 37.408261,
    "ADVANCED_OPT": False,
    "STREET_SOURCE": "google",
}


def _coerce_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _coerce_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _coerce_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _ensure_settings_file() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not SETTINGS_FILE.exists():
        SETTINGS_FILE.write_text(json.dumps({}, indent=2), encoding="utf-8")


def _load_env() -> Dict[str, Any]:
    values: Dict[str, Any] = {}
    if ENV_EXAMPLE.exists():
        values.update(dotenv_values(str(ENV_EXAMPLE)))
    if ENV_FILE.exists():
        values.update(dotenv_values(str(ENV_FILE)))
    return values


def _load_json_settings() -> Dict[str, Any]:
    _ensure_settings_file()
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def get_settings() -> Dict[str, Any]:
    env_values = _load_env()
    json_values = _load_json_settings()

    settings: Dict[str, Any] = {}
    settings.update({k: v for k, v in DEFAULTS.items()})
    settings.update({k: env_values.get(k, v) for k, v in settings.items()})
    settings.update(json_values)

    normalized = {
        "grid_cells": _coerce_int(settings.get("GRID_CELLS")),
        "n_units": _coerce_int(settings.get("N_UNITS")),
        "target_km": float(settings.get("TARGET_KM", 0)),
        "max_waypoints": _coerce_int(settings.get("MAX_WAYPOINTS")),
        "travel_mode": (settings.get("TRAVEL_MODE") or "driving").lower(),
        "use_base_as_start": _coerce_bool(settings.get("USE_BASE_AS_START")),
        "base_lat": _coerce_float(settings.get("BASE_LAT")),
        "base_lon": _coerce_float(settings.get("BASE_LON")),
        "center_lat": _coerce_float(settings.get("CENTER_LAT")),
        "center_lon": _coerce_float(settings.get("CENTER_LON")),
        "advanced_opt": _coerce_bool(settings.get("ADVANCED_OPT")),
        "street_source": (settings.get("STREET_SOURCE") or "google").lower(),
    }
    return normalized


def update_settings(payload: Dict[str, Any]) -> Dict[str, Any]:
    current = get_settings()
    current.update(payload)

    persist = {
        "GRID_CELLS": int(current["grid_cells"]),
        "N_UNITS": int(current["n_units"]),
        "TARGET_KM": float(current["target_km"]),
        "MAX_WAYPOINTS": int(current["max_waypoints"]),
        "TRAVEL_MODE": current["travel_mode"],
        "USE_BASE_AS_START": bool(current["use_base_as_start"]),
        "BASE_LAT": float(current["base_lat"]),
        "BASE_LON": float(current["base_lon"]),
        "CENTER_LAT": float(current["center_lat"]),
        "CENTER_LON": float(current["center_lon"]),
        "ADVANCED_OPT": bool(current["advanced_opt"]),
        "STREET_SOURCE": current["street_source"],
    }

    _ensure_settings_file()
    SETTINGS_FILE.write_text(json.dumps(persist, indent=2, sort_keys=True), encoding="utf-8")
    return current


def env_status() -> Dict[str, str]:
    env = _load_env()
    return {
        "GOOGLE_API_KEY": "ok" if env.get("GOOGLE_API_KEY") else "missing",
        "YANDEX_API_KEY": "ok" if env.get("YANDEX_API_KEY") else "missing",
        "STREET_SOURCE": (env.get("STREET_SOURCE") or DEFAULTS["STREET_SOURCE"]).lower(),
    }


__all__ = ["get_settings", "update_settings", "env_status", "SETTINGS_FILE", "DATA_DIR"]
