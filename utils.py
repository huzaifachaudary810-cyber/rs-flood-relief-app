import math
import re
import config

CNIC_PATTERN = re.compile(r"^\d{5}-\d{7}-\d$")


def normalize_name(name: str) -> str:
    """Lowercase and collapse extra spaces for reliable name comparison."""
    return " ".join((name or "").strip().lower().split())


def is_valid_cnic(cnic: str) -> bool:
    """Validate XXXXX-XXXXXXX-X format."""
    return bool(CNIC_PATTERN.match((cnic or "").strip()))


def mask_cnic(cnic: str) -> str:
    """Hide all digits except the last 4 while preserving dashes."""
    if not cnic:
        return ""
    chars = list(cnic)
    digits_seen = 0
    for i in range(len(chars) - 1, -1, -1):
        if chars[i].isdigit():
            digits_seen += 1
            if digits_seen > 4:
                chars[i] = "*"
    return "".join(chars)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in metres between two WGS84 coordinates."""
    r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def classify_flood(flooded_fraction):
    """
    Return (zone_colour, triage_result) based on config thresholds.
    Never auto-rejects on flood data alone.
    """
    if flooded_fraction is None:
        return "none", "Manual review"
    if flooded_fraction >= config.FLOOD_RED_THRESHOLD:
        return "red", "Likely affected"
    if flooded_fraction >= config.FLOOD_LIKELY_THRESHOLD:
        return "orange", "Likely affected"
    return "yellow", "Manual review"


def find_nearest_flood_cell(pin_lat: float, pin_lon: float, conn):
    """
    Find the nearest flood cell to (pin_lat, pin_lon) using an indexed bounding box.
    Returns (flooded_fraction, distance_m) if within MAX_MATCH_DISTANCE_M, else (None, None).
    """
    # Generous bounding box (~1.1 km around the pin) so index narrows 40k+ rows to ~20
    delta_deg = max(0.01, (config.MAX_MATCH_DISTANCE_M / 111320.0) * 2.0)
    candidates = conn.execute(
        """
        SELECT lat, lon, flooded_fraction
        FROM flood_cells
        WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?
        """,
        (pin_lat - delta_deg, pin_lat + delta_deg, pin_lon - delta_deg, pin_lon + delta_deg),
    ).fetchall()

    best_dist = None
    best_fraction = None

    for cell in candidates:
        dist = haversine_m(pin_lat, pin_lon, cell["lat"], cell["lon"])
        if best_dist is None or dist < best_dist:
            best_dist = dist
            best_fraction = cell["flooded_fraction"]

    if best_dist is not None and best_dist <= config.MAX_MATCH_DISTANCE_M:
        return best_fraction, round(best_dist, 1)

    return None, (round(best_dist, 1) if best_dist is not None else None)
