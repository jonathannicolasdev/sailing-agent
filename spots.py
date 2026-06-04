"""Known Philippine sailing spots -> coordinates.

Add your own by dropping a new entry into SPOTS. Keys are lowercase;
lookups are forgiving (exact, then prefix, then substring match).
"""

# name key (lowercase) -> (latitude, longitude, display name)
SPOTS = {
    "puerto galera":   (13.5024, 120.9542, "Puerto Galera"),
    "coron":           (12.0053, 120.2047, "Coron"),
    "el nido":         (11.1949, 119.4013, "El Nido"),
    "boracay":         (11.9674, 121.9248, "Boracay"),
    "subic":           (14.8160, 120.2842, "Subic Bay"),
    "anilao":          (13.7560, 120.8990, "Anilao"),
    "cebu":            (10.3100, 123.9700, "Cebu (Mactan)"),
    "siargao":         ( 9.7833, 126.1667, "Siargao"),
    "camiguin":        ( 9.1730, 124.7290, "Camiguin"),
    "puerto princesa": ( 9.7392, 118.7353, "Puerto Princesa"),
}

# casual names people might type -> canonical key above
ALIASES = {
    "galera":   "puerto galera",
    "mactan":   "cebu",
    "princesa": "puerto princesa",
    "palawan":  "el nido",
}


def list_spots():
    """Return display names of all known spots."""
    return [v[2] for v in SPOTS.values()]


def resolve_spot(name):
    """Return (lat, lon, display) for a spot name, or None if not found.

    Matching is forgiving: exact key, then alias, then prefix, then substring.
    """
    if not name:
        return None
    q = name.strip().lower()
    if q in ALIASES:
        q = ALIASES[q]
    if q in SPOTS:
        return SPOTS[q]
    for key, val in SPOTS.items():        # prefix match: "cor" -> coron
        if key.startswith(q):
            return val
    for key, val in SPOTS.items():        # substring match: "nido" -> el nido
        if q in key:
            return val
    return None
