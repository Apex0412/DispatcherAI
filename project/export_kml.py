from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Tuple

import simplekml

from settings_store import DATA_DIR

ROUTES_FILE = DATA_DIR / "routes_grid.kml"


COLORS = [
    "ff0000ff",
    "ff00ff00",
    "ffff0000",
    "ff00ffff",
    "ffff00ff",
    "ffffff00",
    "ff7f00ff",
    "ff007fff",
]


def export_routes_kml(routes: Dict[str, List[List[Tuple[float, float]]]]) -> None:
    kml = simplekml.Kml()

    for idx, (tractor_id, segments) in enumerate(sorted(routes.items())):
        folder = kml.newfolder(name=tractor_id.upper())
        color = COLORS[idx % len(COLORS)]
        linestring = folder.newlinestring(name=f"Маршрут {tractor_id.upper()}")
        coords = []
        for segment in segments:
            coords.extend([(lon, lat, 0.0) for lon, lat in segment])
        linestring.coords = coords
        linestring.style.linestyle.width = 3
        linestring.style.linestyle.color = color

    kml.save(str(ROUTES_FILE))


__all__ = ["export_routes_kml", "ROUTES_FILE"]
