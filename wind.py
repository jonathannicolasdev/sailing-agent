#!/usr/bin/env python3
"""sailor-agent: a simple sailing conditions advisor for Philippine waters.

Fetches live wind + wave data from the free, keyless Open-Meteo APIs and
returns a plain-language GO / CAUTION / NO-GO assessment for a given spot.

This is a PLANNING AID, not an authority. Always check official PAGASA
marine bulletins and local harbor advice before heading out.

Usage:
    python3 wind.py --spot "Coron"
    python3 wind.py --spot "El Nido" --when tomorrow
    python3 wind.py --lat 13.50 --lon 120.95 --json
    python3 wind.py --list
"""

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone

import requests

from spots import resolve_spot, list_spots

# Philippines is UTC+8 year-round (no daylight saving) -> a fixed offset is
# correct and needs no timezone database.
PH_TZ = timezone(timedelta(hours=8))

WIND_URL = "https://api.open-meteo.com/v1/forecast"
MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
REQUEST_TIMEOUT = 15  # seconds

# --- Go / No-Go thresholds (knots and metres). Tune here. -------------------
# Conservative defaults for a small recreational boat. Your vessel and crew
# may safely handle more -- or should stay in for less. One place to edit.
WIND_CAUTION_KT = 15
WIND_NOGO_KT = 22
GUST_NOGO_KT = 30
WAVE_CAUTION_M = 1.0
WAVE_NOGO_M = 2.0

DISCLAIMER = ("Planning aid only - not an official forecast. "
              "Check PAGASA marine bulletins and local advice before departure.")


# --- small helpers ----------------------------------------------------------

def deg_to_compass(deg):
    """Convert a bearing in degrees to a 16-point compass label."""
    if deg is None:
        return None
    dirs = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
            "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return dirs[int((deg / 22.5) + 0.5) % 16]


def _parse(t):
    """Parse an Open-Meteo local time string (e.g. '2026-06-04T14:00')."""
    return datetime.fromisoformat(t).replace(tzinfo=PH_TZ)


def fmt_time(iso):
    return _parse(iso).strftime("%H:%M") if iso else None


def assess(wind_kt, gust_kt, wave_m):
    """Return (emoji, label, reason) for the worst-case conditions given."""
    reasons, nogo, caution = [], False, False

    if wind_kt is not None and wind_kt > WIND_NOGO_KT:
        nogo = True
        reasons.append(f"wind {round(wind_kt)} kt over {WIND_NOGO_KT} kt limit")
    if gust_kt is not None and gust_kt > GUST_NOGO_KT:
        nogo = True
        reasons.append(f"gusts {round(gust_kt)} kt over {GUST_NOGO_KT} kt limit")
    if wave_m is not None and wave_m > WAVE_NOGO_M:
        nogo = True
        reasons.append(f"waves {wave_m:.1f} m over {WAVE_NOGO_M} m limit")

    if not nogo:
        if wind_kt is not None and wind_kt >= WIND_CAUTION_KT:
            caution = True
            reasons.append(f"fresh wind {round(wind_kt)} kt")
        if wave_m is not None and wave_m >= WAVE_CAUTION_M:
            caution = True
            reasons.append(f"moderate swell {wave_m:.1f} m")

    if nogo:
        return ("🔴", "NO-GO", "; ".join(reasons))
    if caution:
        return ("🟡", "CAUTION", "; ".join(reasons))
    return ("🟢", "GO", "light and manageable")


# --- data fetching ----------------------------------------------------------

def _get_json(url, params):
    resp = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def fetch_conditions(lat, lon, days=3):
    """Fetch wind+daylight and wave data; return (hours_by_time, daily)."""
    wind = _get_json(WIND_URL, {
        "latitude": lat,
        "longitude": lon,
        "hourly": "wind_speed_10m,wind_direction_10m,wind_gusts_10m",
        "daily": "sunrise,sunset",
        "wind_speed_unit": "kn",
        "timezone": "Asia/Manila",
        "forecast_days": days,
    })
    marine = _get_json(MARINE_URL, {
        "latitude": lat,
        "longitude": lon,
        "hourly": "wave_height,wave_direction,wave_period",
        "timezone": "Asia/Manila",
        "forecast_days": days,
    })

    hours = {}
    wh = wind["hourly"]
    for i, t in enumerate(wh["time"]):
        hours[t] = {
            "time": t,
            "wind_kt": wh["wind_speed_10m"][i],
            "gust_kt": wh["wind_gusts_10m"][i],
            "wind_dir": wh["wind_direction_10m"][i],
            "wave_m": None, "wave_dir": None, "wave_period": None,
        }
    mh = marine.get("hourly", {})
    for i, t in enumerate(mh.get("time", [])):
        if t in hours:
            hours[t]["wave_m"] = mh["wave_height"][i]
            hours[t]["wave_dir"] = mh["wave_direction"][i]
            hours[t]["wave_period"] = mh["wave_period"][i]

    daily = {
        "dates": wind["daily"]["time"],
        "sunrise": wind["daily"]["sunrise"],
        "sunset": wind["daily"]["sunset"],
    }
    return hours, daily


# --- selecting the time window ----------------------------------------------

def nearest_now(hours):
    now = datetime.now(PH_TZ).replace(minute=0, second=0, microsecond=0)
    key = now.strftime("%Y-%m-%dT%H:00")
    if key in hours:
        return hours[key]
    return min(hours.values(), key=lambda h: abs(_parse(h["time"]) - now))


def date_for(when):
    today = datetime.now(PH_TZ).date()
    if when == "tomorrow":
        return (today + timedelta(days=1)).isoformat()
    return today.isoformat()


def window_summary(hours, date, start_h, end_h):
    """Worst-case summary across a time-of-day window on a given date."""
    sel = [h for h in hours.values()
           if _parse(h["time"]).date().isoformat() == date
           and start_h <= _parse(h["time"]).hour <= end_h]
    if not sel:
        return None
    winds = [h["wind_kt"] for h in sel if h["wind_kt"] is not None]
    gusts = [h["gust_kt"] for h in sel if h["gust_kt"] is not None]
    waves = [h["wave_m"] for h in sel if h["wave_m"] is not None]
    mid = sel[len(sel) // 2]
    return {
        "wind_min": min(winds) if winds else None,
        "wind_max": max(winds) if winds else None,
        "gust_max": max(gusts) if gusts else None,
        "wave_max": max(waves) if waves else None,
        "wind_dir": mid["wind_dir"],
        "wave_dir": mid["wave_dir"],
        "wave_period": mid["wave_period"],
    }


def daylight_for(daily, date):
    if date in daily["dates"]:
        ix = daily["dates"].index(date)
        return daily["sunrise"][ix], daily["sunset"][ix]
    return None, None


# --- building the report ----------------------------------------------------

def make_period(label, window, spot, wind_min, wind_max, gust_max,
                wind_dir, wave_max, wave_dir, wave_period):
    emoji, status, reason = assess(wind_max, gust_max, wave_max)
    if wind_min is None:
        wind_desc = "n/a"
    elif round(wind_min) == round(wind_max):
        wind_desc = f"{round(wind_max)} kt"
    else:
        wind_desc = f"{round(wind_min)}-{round(wind_max)} kt"
    return {
        "period": label,
        "window": window,
        "spot": spot,
        "emoji": emoji,
        "status": status,
        "reason": reason,
        "wind_desc": wind_desc,
        "wind_min_kt": wind_min,
        "wind_max_kt": wind_max,
        "gust_max_kt": gust_max,
        "wind_dir": deg_to_compass(wind_dir),
        "wind_dir_deg": wind_dir,
        "wave_max_m": wave_max,
        "wave_dir": deg_to_compass(wave_dir),
        "wave_period_s": wave_period,
    }


def build_report(spot_name, lat, lon, when):
    hours, daily = fetch_conditions(lat, lon)
    periods = []

    if when == "now":
        h = nearest_now(hours)
        periods.append(make_period(
            "Now", f"now, {fmt_time(h['time'])} PHT", spot_name,
            h["wind_kt"], h["wind_kt"], h["gust_kt"],
            h["wind_dir"], h["wave_m"], h["wave_dir"], h["wave_period"]))
        date = _parse(h["time"]).date().isoformat()
    else:
        date = date_for(when)
        for label, s, e in (("Morning", 6, 11), ("Afternoon", 12, 17)):
            w = window_summary(hours, date, s, e)
            if not w:
                continue
            periods.append(make_period(
                label, f"{when} {label.lower()} ({s:02d}:00-{e:02d}:00)",
                spot_name, w["wind_min"], w["wind_max"], w["gust_max"],
                w["wind_dir"], w["wave_max"], w["wave_dir"], w["wave_period"]))

    sunrise, sunset = daylight_for(daily, date)
    return {
        "spot": spot_name,
        "lat": lat, "lon": lon,
        "when": when, "date": date,
        "generated_pht": datetime.now(PH_TZ).strftime("%Y-%m-%d %H:%M"),
        "sunrise": fmt_time(sunrise),
        "sunset": fmt_time(sunset),
        "periods": periods,
        "disclaimer": DISCLAIMER,
    }


def format_human(r):
    lines = []
    for p in r["periods"]:
        lines.append(f"{p['emoji']} {p['status']} - {r['spot']} ({p['window']})")
        wind = f"  Wind: {p['wind_dir'] or '?'} {p['wind_desc']}"
        if p["gust_max_kt"] is not None:
            wind += f", gusts {round(p['gust_max_kt'])} kt"
        lines.append(wind)
        if p["wave_max_m"] is not None:
            wave = f"  Waves: {p['wave_max_m']:.1f} m"
            if p["wave_period_s"] is not None:
                wave += f" @ {round(p['wave_period_s'])}s"
            if p["wave_dir"]:
                wave += f" from {p['wave_dir']}"
            lines.append(wave)
        lines.append(f"  Reason: {p['reason']}")
        lines.append("")
    if r["sunrise"]:
        lines.append(f"Daylight: {r['sunrise']} - {r['sunset']} PHT")
    lines.append(r["disclaimer"])
    return "\n".join(lines)


# --- CLI --------------------------------------------------------------------

def main(argv=None):
    p = argparse.ArgumentParser(
        description="Sailing conditions advisor for Philippine waters.")
    p.add_argument("--spot", help="known spot name, e.g. 'Coron' (see --list)")
    p.add_argument("--lat", type=float, help="latitude (use with --lon)")
    p.add_argument("--lon", type=float, help="longitude (use with --lat)")
    p.add_argument("--when", choices=["now", "today", "tomorrow"],
                   default="now", help="time window (default: now)")
    p.add_argument("--json", action="store_true",
                   help="output JSON (intended for the agent)")
    p.add_argument("--list", action="store_true",
                   help="list known spots and exit")
    args = p.parse_args(argv)

    if args.list:
        print("Known spots: " + ", ".join(list_spots()))
        return 0

    if args.lat is not None and args.lon is not None:
        lat, lon, name = args.lat, args.lon, f"{args.lat:.3f},{args.lon:.3f}"
    elif args.spot:
        hit = resolve_spot(args.spot)
        if not hit:
            print(f"Unknown spot '{args.spot}'. Try --list or give --lat/--lon.",
                  file=sys.stderr)
            return 2
        lat, lon, name = hit
    else:
        p.error("give --spot NAME, or both --lat and --lon")

    try:
        report = build_report(name, lat, lon, args.when)
    except requests.RequestException as e:
        print(f"Could not reach weather service: {e}", file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json
          else format_human(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
