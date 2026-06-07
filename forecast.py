#!/usr/bin/env python3
"""
forecast.py - dual-source marine wind forecast for the Dantes sailing agent.

Fetches the forecast from TWO independent providers and reports BOTH:
  - Windy Point Forecast API   (GFS global model)
  - Open-Meteo                 (best-match model; free, keyless)

Neither is a fallback. When both are available they are shown side by side, and the
tool raises a DISAGREEMENT flag when the two differ enough to matter tactically -
because a big split between two independent models IS the signal that the forecast is
uncertain. If one source is down, the other still returns, clearly marked, with a note
that no cross-check was possible.

The Windy key is read from the environment - never hard-code or commit it:
    export WINDY_API_KEY="your_point_forecast_key"

Usage:
    python3 forecast.py --spot "Coron"
    python3 forecast.py --spot "El Nido" --when tomorrow --json
    python3 forecast.py --lat 14.13 --lon 120.62 --when now --json
    python3 forecast.py --list
"""

import os
import sys
import json
import math
import argparse
import datetime as dt
import urllib.request
import urllib.error

WINDY_KEY = os.environ.get("WINDY_API_KEY", "").strip()
WINDY_URL = "https://api.windy.com/api/point-forecast/v2"
OPENMETEO_URL = "https://api.open-meteo.com/v1/forecast"

PH_OFFSET = dt.timedelta(hours=8)   # Philippines is UTC+8, no DST
HTTP_TIMEOUT = 20
MS_TO_KT = 1.94384

# Known spots (approximate - verify before relying on them for navigation)
SPOTS = {
    "puerto galera": (13.50, 120.95),
    "coron": (12.00, 120.20),
    "el nido": (11.18, 119.39),
    "boracay": (11.97, 121.92),
    "subic": (14.79, 120.28),
    "anilao": (13.76, 120.90),
    "cebu": (10.30, 123.90),
    "siargao": (9.85, 126.05),
    "camiguin": (9.17, 124.73),
    "puerto princesa": (9.74, 118.74),
}

# Disagreement thresholds - when exceeded, the two models are flagged as disagreeing
THRESH_WIND_KT = 6.0     # knots difference in wind speed
THRESH_WIND_DEG = 30.0   # degrees difference in wind direction


# -- helpers -------------------------------------------------------------------
def target_utc(when):
    """Target time in UTC. 'now' = current; 'today'/'tomorrow' = midday local PH."""
    now = dt.datetime.now(dt.timezone.utc)
    if when == "now":
        return now
    base = (now + PH_OFFSET).date()            # local PH date
    if when == "tomorrow":
        base = base + dt.timedelta(days=1)
    # 12:00 PH == 04:00 UTC
    return dt.datetime.combine(base, dt.time(4, 0), tzinfo=dt.timezone.utc)


def ang_diff(a, b):
    """Smallest circular difference between two compass bearings (degrees)."""
    d = abs(a - b) % 360
    return 360 - d if d > 180 else d


def nearest_index(epochs, target_epoch):
    best_i, best_d = 0, None
    for i, e in enumerate(epochs):
        d = abs(e - target_epoch)
        if best_d is None or d < best_d:
            best_i, best_d = i, d
    return best_i


def _http_json(url, data=None):
    headers = {}
    raw = None
    if data is not None:
        raw = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=raw, headers=headers)
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))

def _looks_like_placeholder_key(key):
    k = key.lower()
    return ("paste-your" in k
            or "your_point_forecast_key" in k
            or "your_api_key" in k)


def uv_to_speed_dir(u, v):
    """Windy gives wind as u (eastward) / v (northward) m/s. Return (knots, deg-FROM)."""
    speed_kt = round(math.hypot(u, v) * MS_TO_KT, 1)
    toward = math.degrees(math.atan2(u, v)) % 360      # direction wind blows TOWARD
    direction = round((toward + 180) % 360)            # meteorological FROM direction
    return speed_kt, direction


# -- Windy (GFS) ---------------------------------------------------------------
def fetch_windy(lat, lon, target):
    if not WINDY_KEY:
        return {"ok": False, "source": "Windy/GFS",
                "error": "WINDY_API_KEY not set in environment"}
    if _looks_like_placeholder_key(WINDY_KEY):
        return {"ok": False, "source": "Windy/GFS",
                "error": ("WINDY_API_KEY looks like a placeholder. "
                          "Set your real Point Forecast API key.")}
    try:
        body = {
            "lat": round(lat, 2), "lon": round(lon, 2),
            "model": "gfs",
            "parameters": ["wind", "windGust"],
            "levels": ["surface"],
            "key": WINDY_KEY,
        }
        d = _http_json(WINDY_URL, data=body)
        ts = d.get("ts") or []
        if not ts:
            return {"ok": False, "source": "Windy/GFS", "error": "no timestamps in response"}
        epochs = [t / 1000.0 for t in ts]               # ms -> s
        i = nearest_index(epochs, target.timestamp())
        speed_kt, direction = uv_to_speed_dir(d["wind_u-surface"][i], d["wind_v-surface"][i])
        gusts = d.get("gust-surface")
        gust_kt = round(gusts[i] * MS_TO_KT, 1) if gusts and gusts[i] is not None else None
        return {"ok": True, "source": "Windy/GFS",
                "wind_kt": speed_kt, "wind_dir": direction, "gust_kt": gust_kt,
                "valid_utc": dt.datetime.fromtimestamp(epochs[i], dt.timezone.utc).isoformat()}
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            raw = e.read().decode("utf-8", "replace").strip()
            if raw:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    msg = parsed.get("message") or parsed.get("error") or raw
                    detail = f": {msg}"
                else:
                    detail = f": {raw}"
        except Exception:
            pass
        if "Invalid API key" in detail:
            detail += " (use a Point Forecast API key, not a Map/Webcam key)"
        return {"ok": False, "source": "Windy/GFS",
                "error": f"HTTP {e.code} {e.reason}{detail}"}
    except Exception as e:
        return {"ok": False, "source": "Windy/GFS", "error": str(e)}


# -- Open-Meteo (best-match) ---------------------------------------------------
def fetch_openmeteo(lat, lon, target):
    try:
        # best-match model (robust). To force ECMWF instead, append: &models=ecmwf_ifs025
        q = (f"{OPENMETEO_URL}?latitude={lat:.4f}&longitude={lon:.4f}"
             "&hourly=wind_speed_10m,wind_direction_10m,wind_gusts_10m"
             "&wind_speed_unit=kn&timezone=UTC&forecast_days=4")
        d = _http_json(q)
        h = d.get("hourly", {})
        times = h.get("time") or []
        if not times:
            return {"ok": False, "source": "Open-Meteo", "error": "no hourly data"}
        epochs = [dt.datetime.fromisoformat(t).replace(tzinfo=dt.timezone.utc).timestamp()
                  for t in times]
        i = nearest_index(epochs, target.timestamp())
        gusts = h.get("wind_gusts_10m")
        return {"ok": True, "source": "Open-Meteo",
                "wind_kt": round(h["wind_speed_10m"][i], 1),
                "wind_dir": round(h["wind_direction_10m"][i]),
                "gust_kt": round(gusts[i], 1) if gusts and gusts[i] is not None else None,
                "valid_utc": dt.datetime.fromtimestamp(epochs[i], dt.timezone.utc).isoformat()}
    except urllib.error.HTTPError as e:
        return {"ok": False, "source": "Open-Meteo", "error": f"HTTP {e.code} {e.reason}"}
    except Exception as e:
        return {"ok": False, "source": "Open-Meteo", "error": str(e)}


# -- compare -------------------------------------------------------------------
def compare(a, b):
    if not (a.get("ok") and b.get("ok")):
        return {"cross_checked": False, "disagree": False,
                "note": "Only one model available - no cross-check possible."}
    d_speed = round(abs(a["wind_kt"] - b["wind_kt"]), 1)
    d_dir = round(ang_diff(a["wind_dir"], b["wind_dir"]))
    flags = []
    if d_speed > THRESH_WIND_KT:
        flags.append(f"wind speed differs by {d_speed} kt")
    if d_dir > THRESH_WIND_DEG:
        flags.append(f"wind direction differs by {d_dir} deg")
    return {"cross_checked": True, "disagree": bool(flags),
            "delta_wind_kt": d_speed, "delta_wind_dir": d_dir, "flags": flags}


def format_human(label, when, a, b, cmp):
    lines = [f"FORECAST - {label} ({when})"]
    for s in (a, b):
        if s.get("ok"):
            g = f", gust {s['gust_kt']}kt" if s.get("gust_kt") is not None else ""
            lines.append(f"  {s['source']}: {s['wind_kt']}kt @ {s['wind_dir']} deg{g}")
        else:
            lines.append(f"  {s['source']}: unavailable ({s.get('error')})")
    if cmp.get("cross_checked"):
        if cmp["disagree"]:
            lines.append("  [!] MODELS DISAGREE - " + "; ".join(cmp["flags"])
                         + ". Treat the forecast as uncertain; favour the conservative call.")
        else:
            lines.append(f"  [ok] Models agree (delta {cmp['delta_wind_kt']}kt,"
                         f" {cmp['delta_wind_dir']} deg) - higher confidence.")
    else:
        lines.append("  [!] " + cmp.get("note", ""))
    return "\n".join(lines)


# -- main ----------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description="Dual-source wind forecast (Windy + Open-Meteo).")
    p.add_argument("--spot")
    p.add_argument("--lat", type=float)
    p.add_argument("--lon", type=float)
    p.add_argument("--when", default="now", choices=["now", "today", "tomorrow"])
    p.add_argument("--json", action="store_true")
    p.add_argument("--list", action="store_true")
    args = p.parse_args()

    if args.list:
        names = sorted(SPOTS.keys())
        print(json.dumps(names) if args.json
              else "Known spots: " + ", ".join(n.title() for n in names))
        return

    if args.spot:
        key = args.spot.strip().lower()
        if key not in SPOTS:
            msg = f"Unknown spot '{args.spot}'. Use --lat/--lon or --list."
            print(json.dumps({"error": msg}) if args.json else msg)
            sys.exit(1)
        lat, lon = SPOTS[key]
        label = args.spot.title()
    elif args.lat is not None and args.lon is not None:
        lat, lon = args.lat, args.lon
        label = f"{lat:.2f},{lon:.2f}"
    else:
        msg = "Provide --spot NAME or --lat LAT --lon LON (or --list)."
        print(json.dumps({"error": msg}) if args.json else msg)
        sys.exit(1)

    target = target_utc(args.when)
    windy = fetch_windy(lat, lon, target)
    om = fetch_openmeteo(lat, lon, target)
    cmp = compare(windy, om)

    if args.json:
        print(json.dumps({"spot": label, "lat": lat, "lon": lon, "when": args.when,
                          "target_utc": target.isoformat(),
                          "windy": windy, "openmeteo": om, "comparison": cmp}, indent=2))
    else:
        print(format_human(label, args.when, windy, om, cmp))


if __name__ == "__main__":
    main()
