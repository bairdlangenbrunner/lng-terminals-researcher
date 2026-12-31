"""
Small coordinate helpers for the review page: reading a coordinate, distances, Google Maps links and web tile math. No network. Copied from gogpt-researcher/scripts/geo.py, where they were first written.
"""
from __future__ import annotations

import math
import re

SATELLITE = "https://www.google.com/maps/@?api=1&map_action=map&center={lat},{lon}&zoom={zoom}&basemap=satellite"
PIN = "https://www.google.com/maps/search/?api=1&query={lat},{lon}"
# Esri World Imagery: no key, but the credit must be shown with the pictures
ESRI_TILE = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"

COORD_RE = re.compile(r"^\s*([-+]?\d+(?:\.\d+)?)\s*$")


def parse_coord(value):
    """A cell or string as a float, or None when blank or not a number."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = COORD_RE.match(str(value))
    return float(m.group(1)) if m else None


def fmt5(x) -> str:
    """A coordinate written with five decimals, the way the step stages it."""
    return f"{float(x):.5f}"


def valid_point(lat, lon) -> bool:
    lat, lon = parse_coord(lat), parse_coord(lon)
    return (lat is not None and lon is not None
            and -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0))


def distance_m(lat1, lon1, lat2, lon2):
    """Great-circle distance in meters, or None when a coordinate is missing."""
    pts = [parse_coord(v) for v in (lat1, lon1, lat2, lon2)]
    if any(v is None for v in pts):
        return None
    a1, o1, a2, o2 = pts
    p = math.pi / 180
    h = (0.5 - math.cos((a2 - a1) * p) / 2
         + math.cos(a1 * p) * math.cos(a2 * p) * (1 - math.cos((o2 - o1) * p)) / 2)
    return 12_742_000 * math.asin(math.sqrt(max(0.0, min(1.0, h))))


def satellite_link(lat, lon, zoom=17) -> str:
    return SATELLITE.format(lat=fmt5(lat), lon=fmt5(lon), zoom=int(zoom))


def pin_link(lat, lon) -> str:
    return PIN.format(lat=fmt5(lat), lon=fmt5(lon))


def links_for(lat, lon) -> dict:
    """{"satellite", "pin"} for a point, or {} when it is not a valid point."""
    if not valid_point(lat, lon):
        return {}
    return {"satellite": satellite_link(lat, lon), "pin": pin_link(lat, lon)}


def tile_xy(lat, lon, zoom):
    """Fractional tile coordinates (x, y) of a point at a zoom level
    (Web Mercator, the scheme Esri and OpenStreetMap tiles use)."""
    lat, lon = float(lat), float(lon)
    n = 2 ** int(zoom)
    x = (lon + 180.0) / 360.0 * n
    lat_r = math.radians(max(-85.05112878, min(85.05112878, lat)))
    y = (1.0 - math.log(math.tan(lat_r) + 1.0 / math.cos(lat_r)) / math.pi) / 2.0 * n
    return x, y


def tile_url(x, y, zoom) -> str:
    return ESRI_TILE.format(z=int(zoom), x=int(x), y=int(y))
