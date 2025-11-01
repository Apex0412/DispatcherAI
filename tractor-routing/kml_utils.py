"""Utilities for loading KML data, clipping geometries, and building grids."""

from __future__ import annotations

import math
import os
from typing import Dict, Iterable, List, Tuple

from lxml import etree
from shapely.geometry import LineString, MultiLineString, Polygon, box, mapping, shape
from shapely.ops import unary_union


KML_NAMESPACES = [
    "http://www.opengis.net/kml/2.2",
    "http://earth.google.com/kml/2.2",
    "http://earth.google.com/kml/2.1",
    "http://earth.google.com/kml/2.0",
]


def _parse_coordinates(text: str) -> List[Tuple[float, float]]:
    coords: List[Tuple[float, float]] = []
    if not text:
        return coords
    for chunk in text.strip().replace("\n", " ").split():
        parts = chunk.split(",")
        if len(parts) < 2:
            continue
        lon = float(parts[0])
        lat = float(parts[1])
        coords.append((lon, lat))
    return coords


def _iter_elements(tree: etree._ElementTree, tag: str) -> Iterable[etree._Element]:
    for ns in KML_NAMESPACES:
        yield from tree.findall(f".//{{{ns}}}{tag}")


def load_geo_polygon(path: str) -> Polygon:
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    tree = etree.parse(path)
    for polygon_el in _iter_elements(tree, "Polygon"):
        coords_nodes = polygon_el.findall(".//{*}coordinates")
        for node in coords_nodes:
            coords = _parse_coordinates(node.text or "")
            if len(coords) < 3:
                continue
            return Polygon(coords)
    raise ValueError("Не найден полигон в GEO.kml")


def load_road_lines_as_geojson(path: str, clip_poly: Polygon) -> Dict:
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    tree = etree.parse(path)
    features: List[Dict] = []
    counter = 1
    for line_el in _iter_elements(tree, "LineString"):
        coords_nodes = line_el.findall(".//{*}coordinates")
        if not coords_nodes:
            continue
        coords = _parse_coordinates(coords_nodes[0].text or "")
        if len(coords) < 2:
            continue
        line = LineString(coords)
        clipped = line.intersection(clip_poly)
        if clipped.is_empty:
            continue
        pieces: List[LineString]
        if isinstance(clipped, LineString):
            pieces = [clipped]
        elif isinstance(clipped, MultiLineString):
            pieces = [geom for geom in clipped.geoms if geom.length > 0]
        else:
            continue
        for piece in pieces:
            feature = {
                "type": "Feature",
                "id": f"L{counter}",
                "properties": {},
                "geometry": mapping(piece),
            }
            counter += 1
            features.append(feature)
    return {"type": "FeatureCollection", "features": features}


def grid_over_polygon(polygon: Polygon, approx_cells: int) -> Dict:
    if approx_cells <= 0:
        raise ValueError("Количество ячеек должно быть положительным")
    minx, miny, maxx, maxy = polygon.bounds
    side = int(max(1, round(math.sqrt(approx_cells))))
    dx = (maxx - minx) / side
    dy = (maxy - miny) / side
    features: List[Dict] = []
    counter = 1
    for ix in range(side):
        for iy in range(side):
            cell = box(minx + ix * dx, miny + iy * dy, minx + (ix + 1) * dx, miny + (iy + 1) * dy)
            clipped = cell.intersection(polygon)
            if clipped.is_empty:
                continue
            clipped = clipped.simplify(0.0)
            feature = {
                "type": "Feature",
                "id": f"C{counter}",
                "properties": {
                    "row": iy,
                    "col": ix,
                },
                "geometry": mapping(clipped),
            }
            counter += 1
            features.append(feature)
    return {"type": "FeatureCollection", "features": features}


def dissolve_cells_by_assignments(features: List[Dict], assignments: Dict[str, int]) -> Dict[int, Polygon]:
    buckets: Dict[int, List[Polygon]] = {}
    for feature in features:
        fid = feature.get("id")
        if not fid or fid not in assignments:
            continue
        tractor = assignments[fid]
        buckets.setdefault(tractor, []).append(shape(feature["geometry"]))
    return {tractor: unary_union(geoms) for tractor, geoms in buckets.items()}


def features_to_geojson(features: List[Dict]) -> Dict:
    return {"type": "FeatureCollection", "features": features}
