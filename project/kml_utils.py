from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Tuple

from lxml import etree
from shapely.geometry import Polygon

KML_NS = {"kml": "http://www.opengis.net/kml/2.2"}


def _parse_coordinates(text: str) -> List[Tuple[float, float]]:
    coords: List[Tuple[float, float]] = []
    for entry in text.strip().split():
        parts = entry.split(",")
        if len(parts) < 2:
            continue
        try:
            lon = float(parts[0])
            lat = float(parts[1])
        except ValueError:
            continue
        coords.append((lon, lat))
    return coords


def _iter_polygon_coordinates(doc: etree._ElementTree) -> Iterable[List[Tuple[float, float]]]:
    xpath_expressions = [
        "//kml:Placemark/kml:Polygon/kml:outerBoundaryIs/kml:LinearRing/kml:coordinates",
        "//kml:Placemark/kml:Polygon//kml:coordinates",
        "//kml:Placemark/kml:MultiGeometry//kml:Polygon//kml:coordinates",
    ]
    for expr in xpath_expressions:
        for node in doc.xpath(expr, namespaces=KML_NS):
            text = node.text or ""
            coords = _parse_coordinates(text)
            if len(coords) >= 3:
                yield coords


def _iter_linestring_coordinates(doc: etree._ElementTree) -> Iterable[List[Tuple[float, float]]]:
    xpath_expressions = [
        "//kml:Placemark//kml:LineString/kml:coordinates",
        "//kml:Placemark/kml:MultiGeometry//kml:LineString/kml:coordinates",
    ]
    seen: set[str] = set()
    for expr in xpath_expressions:
        for node in doc.xpath(expr, namespaces=KML_NS):
            text = node.text or ""
            coords = _parse_coordinates(text)
            if len(coords) < 2:
                continue
            key = ";".join(f"{c[0]:.6f},{c[1]:.6f}" for c in coords[:5])
            if key in seen:
                continue
            seen.add(key)
            yield coords


def load_geozone_polygons(path: Path | str) -> List[Polygon]:
    path = Path(path)
    if not path.exists():
        return []
    try:
        doc = etree.parse(str(path))
    except (etree.XMLSyntaxError, OSError):
        return []

    polygons: List[Polygon] = []
    for coords in _iter_polygon_coordinates(doc):
        poly = Polygon(coords)
        if poly.is_valid and not poly.is_empty:
            polygons.append(poly)
    return polygons


def load_road_lines(path: Path | str) -> List[List[Tuple[float, float]]]:
    path = Path(path)
    if not path.exists():
        return []
    try:
        doc = etree.parse(str(path))
    except (etree.XMLSyntaxError, OSError):
        return []

    lines: List[List[Tuple[float, float]]] = []
    for coords in _iter_linestring_coordinates(doc):
        if len(coords) >= 2:
            lines.append(coords)
    return lines


__all__ = ["load_geozone_polygons", "load_road_lines"]
