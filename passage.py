#!/usr/bin/env python3
"""sailor-agent: passage strategy planner for Philippine waters (v1).

Given a start and a destination, this works out the WIND strategy for the
leg: the rhumb-line bearing and distance, the point of sail, and where you
will need to TACK (upwind) or JIBE (downwind) -- using a generic cruising
Beneteau-style polar. It also estimates VMG, time, and the forecast wind
shift across the passage.

IMPORTANT -- read this twice:
    This plans WIND ANGLES, not a safe route. It has NO knowledge of land,
    reefs, shoals, depths, shipping lanes, or tidal streams. It is a
    planning / teaching aid that sits NEXT TO your charts, chartplotter and
    pilotage -- never a replacement. Verify every leg against proper charts
    and check PAGASA before departure.

Usage:
    python3 passage.py --from "Puerto Galera" --to "Coron"
    python3 passage.py --from "13.50,120.95" --to "12.01,120.20" --when tomorrow
    python3 passage.py --from "Anilao" --to "Puerto Galera" --json
"""

import argparse
import json
import math
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

import requests

from spots import resolve_spot, list_spots
from wind import (
    PH_TZ, DISCLAIMER, fetch_conditions, assess, deg_to_compass,
    fmt_time, _parse,
)

# --- generic cruising-Beneteau polar (APPROXIMATE) --------------------------
# Boat speed (kt) by true wind speed (kt) x true wind angle (deg). These are
# representative cruiser numbers, not a measured polar for any one boat. Tune
# them to your vessel -- one place to edit. TWA 0 = head to wind, 180 = dead
# downwind.
TWS_GRID = [6, 10, 14, 18, 22]
TWA_GRID = [45, 60, 90, 120, 150, 180]
POLAR = {
    6:  [3.0, 3.8, 4.5, 4.3, 3.3, 2.6],
    10: [4.8, 5.6, 6.2, 6.0, 5.0, 4.0],
    14: [5.6, 6.4, 6.9, 6.8, 6.0, 4.9],
    18: [6.0, 6.8, 7.3, 7.4, 6.6, 5.6],
    22: [6.2, 7.0, 7.6, 7.8, 7.1, 6.2],
}


def _interp(x, xs, ys):
    """1-D linear interpolation with edge clamping."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    for i in range(1, len(xs)):
        if x <= xs[i]:
            f = (x - xs[i - 1]) / (xs[i] - xs[i - 1])
            return ys[i - 1] + f * (ys[i] - ys[i - 1])
    return ys[-1]


def boat_speed(tws_kt, twa_deg):
    """Interpolated boat speed (kt) for a true wind speed and angle."""
    twa = min(max(abs(twa_deg), TWA_GRID[0]), TWA_GRID[-1])
    # speed-vs-TWA curve at each grid TWS, then interpolate across TWS
    speeds_at_twa = [_interp(twa, TWA_GRID, POLAR[t]) for t in TWS_GRID]
    return _interp(tws_kt, TWS_GRID, speeds_at_twa)


def best_upwind(tws_kt):
    """Return (beat_twa, boat_speed) maximising velocity made good to windward."""
    best = (45, 0.0, -1.0)
    for twa in range(45, 71):
        s = boat_speed(tws_kt, twa)
        vmg = s * math.cos(math.radians(twa))
        if vmg > best[2]:
            best = (twa, s, vmg)
    return best[0], best[1]


def best_downwind(tws_kt):
    """Return (run_twa, boat_speed) maximising velocity made good downwind."""
    best = (150, 0.0, -1.0)
    for twa in range(120, 181):
        s = boat_speed(tws_kt, twa)
        vmg = s * math.cos(math.radians(180 - twa))
        if vmg > best[2]:
            best = (twa, s, vmg)
    return best[0], best[1]


# --- geometry ---------------------------------------------------------------

def haversine_nm(lat1, lon1, lat2, lon2):
    r = 3440.065  # earth radius in nautical miles
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def initial_bearing(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def ang_norm180(a):
    return (a + 180) % 360 - 180


def ang_diff(a, b):
    """Smallest unsigned angle between two bearings, 0..180."""
    return abs(ang_norm180(a - b))


def reach_name(twa):
    if twa < 80:
        return "close reach"
    if twa <= 100:
        return "beam reach"
    return "broad reach"


# --- the plan ---------------------------------------------------------------

def plan_leg(bearing, twd, tws):
    """Classify the leg and return a dict describing the sailing strategy."""
    beat_twa, beat_spd = best_upwind(tws)
    run_twa, run_spd = best_downwind(tws)
    twa_direct = ang_diff(bearing, twd)   # mark angle off the wind

    if twa_direct < beat_twa:
        stbd = (twd - beat_twa) % 360      # wind over starboard side
        port = (twd + beat_twa) % 360      # wind over port side
        favored = "starboard" if ang_diff(stbd, bearing) <= ang_diff(port, bearing) else "port"
        vmg = beat_spd * math.cos(math.radians(beat_twa))
        return {
            "mode": "beat", "maneuver": "tack",
            "twa_direct": twa_direct, "beat_twa": beat_twa, "run_twa": run_twa,
            "headings": {"starboard": stbd, "port": port},
            "favored": favored, "boat_speed": beat_spd, "vmg": vmg,
        }

    if twa_direct <= run_twa:
        return {
            "mode": "reach", "maneuver": "none",
            "twa_direct": twa_direct, "beat_twa": beat_twa, "run_twa": run_twa,
            "reach": reach_name(twa_direct),
            "heading": bearing, "boat_speed": boat_speed(tws, twa_direct),
            "vmg": boat_speed(tws, twa_direct),
        }

    stbd = (twd - run_twa) % 360
    port = (twd + run_twa) % 360
    favored = "starboard" if ang_diff(stbd, bearing) <= ang_diff(port, bearing) else "port"
    vmg = run_spd * math.cos(math.radians(180 - run_twa))
    ddw = (twd + 180) % 360
    return {
        "mode": "run", "maneuver": "jibe",
        "twa_direct": twa_direct, "beat_twa": beat_twa, "run_twa": run_twa,
        "headings": {"starboard": stbd, "port": port}, "ddw_heading": ddw,
        "favored": favored, "boat_speed": run_spd, "vmg": vmg,
        "ddw_speed": boat_speed(tws, 180),
    }


def shift_note(plan, twd0, twd1):
    """Describe the forecast wind shift and which tack/jibe it favors."""
    delta = ang_norm180(twd1 - twd0)
    if abs(delta) < 5 or plan["maneuver"] == "none":
        return None
    direction = "veers" if delta > 0 else "backs"
    lifted = None
    if plan["mode"] == "beat" and "headings" in plan:
        for tack, h0 in plan["headings"].items():
            # heading tracks the wind 1:1; recompute at the later wind dir
            h1 = (h0 + delta) % 360
            # closer to the rhumb after the shift = lifted (more progress)
            # (compared per-tack; we report the favored one)
            if tack == plan["favored"]:
                before = ang_diff(h0, plan.get("bearing", h0))
                after = ang_diff(h1, plan.get("bearing", h0))
                lifted = "lifted" if after < before else "headed"
    return {"delta": round(delta), "direction": direction,
            "from": round(twd0), "to": round(twd1),
            "favored_tack_effect": lifted}


# --- time-window helpers ----------------------------------------------------

def start_record(hours, when):
    """Pick the hour record we treat as departure."""
    now = datetime.now(PH_TZ).replace(minute=0, second=0, microsecond=0)
    if when == "now":
        key = now.strftime("%Y-%m-%dT%H:00")
        return hours.get(key) or min(
            hours.values(), key=lambda h: abs(_parse(h["time"]) - now))
    base = now.date() + (timedelta(days=1) if when == "tomorrow" else timedelta())
    key = f"{base.isoformat()}T08:00"          # default coastal departure: 08:00
    return hours.get(key) or min(
        hours.values(),
        key=lambda h: abs(_parse(h["time"]) - datetime.combine(
            base, datetime.min.time()).replace(hour=8, tzinfo=PH_TZ)))


def record_after(hours, start_iso, add_hours):
    target = _parse(start_iso) + timedelta(hours=max(1, round(add_hours)))
    key = target.strftime("%Y-%m-%dT%H:00")
    if key in hours:
        return hours[key]
    later = [h for h in hours.values() if _parse(h["time"]) >= _parse(start_iso)]
    return min(later, key=lambda h: abs(_parse(h["time"]) - target)) if later else None


def window_safety(hours, start_iso, hrs):
    """Worst-case GO/CAUTION/NO-GO across the estimated passage window."""
    end = _parse(start_iso) + timedelta(hours=max(1, round(hrs)))
    sel = [h for h in hours.values()
           if _parse(start_iso) <= _parse(h["time"]) <= end]
    if not sel:
        sel = [h for h in hours.values()][:1]
    winds = [h["wind_kt"] for h in sel if h["wind_kt"] is not None]
    gusts = [h["gust_kt"] for h in sel if h["gust_kt"] is not None]
    waves = [h["wave_m"] for h in sel if h["wave_m"] is not None]
    return (max(winds) if winds else None,
            max(gusts) if gusts else None,
            max(waves) if waves else None)


# --- build + format ---------------------------------------------------------

def build_passage(from_name, flat, flon, to_name, tlat, tlon, when):
    """Single-leg passage plan (fetches fresh weather)."""
    bearing = initial_bearing(flat, flon, tlat, tlon)
    distance = haversine_nm(flat, flon, tlat, tlon)
    mlat, mlon = (flat + tlat) / 2, (flon + tlon) / 2   # representative point

    hours, _daily = fetch_conditions(mlat, mlon)
    start = start_record(hours, when)
    twd0 = start["wind_dir"]
    tws0 = start["wind_kt"] or 0
    return _build_passage_core(from_name, flat, flon, to_name, tlat, tlon, bearing, distance, hours, start, twd0, tws0)


def build_passage_cached(from_name, flat, flon, to_name, tlat, tlon, when, cached_hours):
    """Single-leg passage plan (uses cached weather to avoid rate-limiting)."""
    bearing = initial_bearing(flat, flon, tlat, tlon)
    distance = haversine_nm(flat, flon, tlat, tlon)
    
    if cached_hours is None:
        # Fallback: fetch if cache is empty
        hours, _daily = fetch_conditions((flat + tlat) / 2, (flon + tlon) / 2)
    else:
        hours = cached_hours
    
    start = start_record(hours, when)
    twd0 = start["wind_dir"]
    tws0 = start["wind_kt"] or 0
    return _build_passage_core(from_name, flat, flon, to_name, tlat, tlon, bearing, distance, hours, start, twd0, tws0)


def _build_passage_core(from_name, flat, flon, to_name, tlat, tlon, bearing, distance, hours, start, twd0, tws0):
    """Core passage calculation (shared by build_passage and build_passage_cached)."""

    plan = plan_leg(bearing, twd0, tws0)
    plan["bearing"] = bearing

    vmg = plan["vmg"] or 0.0001
    hours_est = distance / vmg if vmg > 0 else None
    through_water = (plan["boat_speed"] * hours_est) if hours_est else None

    later = record_after(hours, start["time"], hours_est or 6)
    twd1 = later["wind_dir"] if later else twd0
    shift = shift_note(plan, twd0, twd1)

    w_max, g_max, wave_max = window_safety(hours, start["time"], hours_est or 6)
    emoji, status, reason = assess(w_max, g_max, wave_max)

    return {
        "from": from_name, "to": to_name,
        "from_lat": flat, "from_lon": flon, "to_lat": tlat, "to_lon": tlon,
        "when": when, "generated_pht": datetime.now(PH_TZ).strftime("%Y-%m-%d %H:%M"),
        "depart_pht": fmt_time(start["time"]),
        "bearing_deg": round(bearing), "bearing_compass": deg_to_compass(bearing),
        "distance_nm": round(distance, 1),
        "wind": {"dir_deg": round(twd0) if twd0 is not None else None,
                 "dir_compass": deg_to_compass(twd0),
                 "speed_kt": round(tws0)},
        "plan": plan,
        "estimate": {"boat_speed_kt": round(plan["boat_speed"], 1),
                     "vmg_kt": round(vmg, 1),
                     "time_hours": round(hours_est, 1) if hours_est else None,
                     "through_water_nm": round(through_water) if through_water else None},
        "shift": shift,
        "conditions": {"emoji": emoji, "status": status, "reason": reason,
                       "wind_max_kt": round(w_max) if w_max else None,
                       "gust_max_kt": round(g_max) if g_max else None,
                       "wave_max_m": round(wave_max, 1) if wave_max else None},
        "disclaimer": DISCLAIMER,
        "nav_warning": ("STRATEGY AID ONLY - plans wind angles, not a safe route. "
                        "No knowledge of land, reefs, shoals, traffic or tides. "
                        "Verify every leg against your charts and pilotage."),
    }


def _hdg(deg):
    return f"{round(deg):03d} ({deg_to_compass(deg)})"


def format_human(r):
    p, est = r["plan"], r["estimate"]
    L = []
    L.append(f"PASSAGE PLAN - {r['from']} -> {r['to']}")
    L.append(f"Rhumb line: {_hdg(r['bearing_deg'])} for {r['distance_nm']} nm")
    L.append(f"Wind (depart {r['depart_pht']} PHT, midpoint): "
             f"{r['wind']['dir_compass']} {r['wind']['speed_kt']} kt "
             f"({r['wind']['dir_deg']}deg)")
    L.append("")

    if p["mode"] == "beat":
        L.append(f"Point of sail: UPWIND BEAT - {r['to']} lies only ~{round(p['twa_direct'])}deg "
                 f"from straight upwind, inside the no-go zone, so you can't sail directly to it.")
        L.append(f"You'll TACK. Close-hauled angle ~{p['beat_twa']}deg off the true wind:")
        fav = p["favored"]
        for tack in ("starboard", "port"):
            tag = "  <- favored / long tack, start here" if tack == fav else ""
            L.append(f"  - {tack.capitalize()} tack: heading {_hdg(p['headings'][tack])}{tag}")
        L.append(f"Laylines: you can lay {r['to']} once it bears ~{p['beat_twa']}deg off the bow on either tack.")
    elif p["mode"] == "reach":
        L.append(f"Point of sail: {p['reach'].upper()} - mark is ~{round(p['twa_direct'])}deg "
                 f"off the wind. Sail (roughly) straight: heading {_hdg(p['heading'])}.")
        L.append("No tacks or jibes needed for the wind - just hold the course.")
    else:
        L.append(f"Point of sail: DEEP DOWNWIND / RUN - {r['to']} is only ~{round(180 - p['twa_direct'])}deg "
                 f"from dead downwind.")
        L.append(f"Best VMG is to JIBE downwind at ~{p['run_twa']}deg true wind angle:")
        fav = p["favored"]
        for tack in ("starboard", "port"):
            tag = "  <- favored gybe, start here" if tack == fav else ""
            L.append(f"  - {tack.capitalize()} gybe: heading {_hdg(p['headings'][tack])}{tag}")
        L.append(f"Or run dead downwind: heading {_hdg(p['ddw_heading'])} "
                 f"(~{round(p['ddw_speed'],1)} kt, simpler but slower - rig a preventer).")

    L.append("")
    if est["time_hours"]:
        L.append(f"Estimate: ~{est['boat_speed_kt']} kt boatspeed, "
                 f"VMG to mark ~{est['vmg_kt']} kt -> ~{est['time_hours']} h"
                 + (f", ~{est['through_water_nm']} nm through the water"
                    if est["through_water_nm"] else ""))

    s = r["shift"]
    if s and s.get("favored_tack_effect"):
        L.append(f"Wind trend: {s['direction']} {s['from']}deg -> {s['to']}deg "
                 f"({abs(s['delta'])}deg) over the leg - your favored {p['favored']} "
                 f"tack gets progressively {s['favored_tack_effect']}.")
    elif s:
        L.append(f"Wind trend: {s['direction']} {s['from']}deg -> {s['to']}deg over the leg.")

    c = r["conditions"]
    bits = []
    if c["wind_max_kt"] is not None:
        bits.append(f"wind to {c['wind_max_kt']} kt")
    if c["gust_max_kt"] is not None:
        bits.append(f"gusts {c['gust_max_kt']} kt")
    if c["wave_max_m"] is not None:
        bits.append(f"waves to {c['wave_max_m']} m")
    L.append("")
    L.append(f"Conditions during the window: {c['emoji']} {c['status']}"
             + (f" - {', '.join(bits)}" if bits else ""))
    L.append("")
    L.append("WARNING: " + r["nav_warning"])
    L.append(r["disclaimer"])
    return "\n".join(L)


# --- resolving endpoints ----------------------------------------------------

def resolve_point(text):
    """Return (lat, lon, display) for a known spot name or a 'lat,lon' string."""
    if not text:
        return None
    hit = resolve_spot(text)
    if hit:
        return hit
    if "," in text:
        try:
            a, b = text.split(",", 1)
            lat, lon = float(a.strip()), float(b.strip())
            return (lat, lon, f"{lat:.3f},{lon:.3f}")
        except ValueError:
            return None
    return None


# --- Navionics/Garmin route parsing -----------------------------------------

def parse_navionics_xml(filepath):
    """Parse Navionics GPX export and extract waypoints.
    Returns: (route_name, [(lat, lon, name), ...])
    """
    tree = ET.parse(filepath)
    root = tree.getroot()
    
    # Handle GPX namespace (remove it for simpler parsing)
    for elem in root.iter():
        if '}' in elem.tag:
            elem.tag = elem.tag.split('}', 1)[1]
    
    # Find route element
    route = root.find('.//rte')
    if route is None:
        raise ValueError("No <rte> (route) found in GPX file")
    
    route_name = route.findtext('name') or "unnamed_route"
    
    # Extract waypoints in order
    waypoints = []
    for rtept in route.findall('rtept'):
        lat = float(rtept.get('lat'))
        lon = float(rtept.get('lon'))
        name = rtept.findtext('name') or f"WP{len(waypoints)+1}"
        waypoints.append((lat, lon, name))
    
    if len(waypoints) < 2:
        raise ValueError(f"Need at least 2 waypoints, found {len(waypoints)}")
    
    return route_name, waypoints


def build_route_plan(route_name, waypoints, when="now"):
    """Analyze a multi-leg route. Returns dict with leg-by-leg analysis.
    
    Caches weather fetch at route midpoint to avoid rate-limiting on multi-leg routes.
    """
    legs = []
    total_distance = 0.0
    total_time = 0.0
    depart_time = None
    
    # Calculate route midpoint for single weather fetch
    mid_lat = sum(wp[0] for wp in waypoints) / len(waypoints)
    mid_lon = sum(wp[1] for wp in waypoints) / len(waypoints)
    
    # Fetch weather ONCE for the entire route (not per-leg)
    try:
        hours, _daily = fetch_conditions(mid_lat, mid_lon)
        cached_hours = hours
    except requests.RequestException as e:
        print(f"Warning: Could not fetch weather: {e}", file=sys.stderr)
        cached_hours = None
    
    for i in range(len(waypoints) - 1):
        from_lat, from_lon, from_name = waypoints[i]
        to_lat, to_lon, to_name = waypoints[i + 1]
        
        # Build single-leg passage plan (with cached weather)
        leg_plan = build_passage_cached(
            from_name, from_lat, from_lon,
            to_name, to_lat, to_lon,
            when if i == 0 else "now",
            cached_hours  # Pass cached weather
        )
        
        if i == 0:
            depart_time = leg_plan["depart_pht"]
        
        # Extract key data for leg summary
        leg_summary = {
            "leg": i + 1,
            "from_wp": from_name,
            "to_wp": to_name,
            "from_lat": round(from_lat, 6),
            "from_lon": round(from_lon, 6),
            "to_lat": round(to_lat, 6),
            "to_lon": round(to_lon, 6),
            "distance_nm": leg_plan["distance_nm"],
            "bearing_deg": leg_plan["bearing_deg"],
            "bearing_compass": leg_plan["bearing_compass"],
            "wind_dir": leg_plan["wind"]["dir_deg"],
            "wind_speed_kt": leg_plan["wind"]["speed_kt"],
            "mode": leg_plan["plan"]["mode"],
            "boat_speed_kt": leg_plan["estimate"]["boat_speed_kt"],
            "vmg_kt": leg_plan["estimate"]["vmg_kt"],
            "time_hours": leg_plan["estimate"]["time_hours"],
            "maneuver": leg_plan["plan"].get("maneuver", "none"),
        }
        
        # Add tack/jibe details if applicable
        if leg_plan["plan"]["mode"] == "beat":
            leg_summary["tacks_needed"] = True
            leg_summary["starboard_heading"] = leg_plan["plan"]["headings"]["starboard"]
            leg_summary["port_heading"] = leg_plan["plan"]["headings"]["port"]
            leg_summary["favored_tack"] = leg_plan["plan"]["favored"]
        elif leg_plan["plan"]["mode"] == "run":
            leg_summary["jibes_needed"] = True
            leg_summary["starboard_heading"] = leg_plan["plan"]["headings"]["starboard"]
            leg_summary["port_heading"] = leg_plan["plan"]["headings"]["port"]
            leg_summary["dead_downwind_heading"] = leg_plan["plan"]["ddw_heading"]
            leg_summary["favored_jibe"] = leg_plan["plan"]["favored"]
        else:  # reach
            leg_summary["tacks_needed"] = False
            leg_summary["jibes_needed"] = False
            leg_summary["heading"] = leg_plan["plan"]["heading"]
            leg_summary["reach_type"] = leg_plan["plan"]["reach"]
        
        legs.append(leg_summary)
        total_distance += leg_plan["distance_nm"]
        total_time += leg_plan["estimate"]["time_hours"] or 0
    
    # Calculate overall ETA
    if depart_time and total_time > 0:
        start_dt = datetime.strptime(depart_time, "%H:%M").replace(tzinfo=PH_TZ)
        overall_eta = start_dt + timedelta(hours=total_time)
        eta_str = overall_eta.strftime("%H:%M PHT")
    else:
        eta_str = None
    
    return {
        "route_name": route_name,
        "waypoint_count": len(waypoints),
        "leg_count": len(legs),
        "depart_pht": depart_time,
        "legs": legs,
        "total_distance_nm": round(total_distance, 1),
        "total_time_hours": round(total_time, 1),
        "overall_eta": eta_str,
        "generated_pht": datetime.now(PH_TZ).strftime("%Y-%m-%d %H:%M"),
        "disclaimer": DISCLAIMER,
    }


# --- CLI --------------------------------------------------------------------

def main(argv=None):
    p = argparse.ArgumentParser(
        description="Passage strategy planner for Philippine waters (wind angles only).")
    p.add_argument("--from", dest="frm", metavar="POINT",
                   help="start: known spot name or 'lat,lon'")
    p.add_argument("--to", dest="to", metavar="POINT",
                   help="destination: known spot name or 'lat,lon'")
    p.add_argument("--route", metavar="FILE",
                   help="Navionics/Garmin GPX route file (multi-leg analysis)")
    p.add_argument("--when", choices=["now", "today", "tomorrow"], default="now",
                   help="departure window (default: now; today/tomorrow assume 08:00)")
    p.add_argument("--json", action="store_true", help="output JSON (for the agent)")
    p.add_argument("--list", action="store_true", help="list known spots and exit")
    args = p.parse_args(argv)

    if args.list:
        print("Known spots: " + ", ".join(list_spots()))
        return 0
    
    # Multi-leg route analysis
    if args.route:
        try:
            route_name, waypoints = parse_navionics_xml(args.route)
            r = build_route_plan(route_name, waypoints, args.when)
            print(json.dumps(r, indent=2, ensure_ascii=False))
            return 0
        except FileNotFoundError:
            print(f"Route file not found: {args.route}", file=sys.stderr)
            return 1
        except Exception as e:
            print(f"Error parsing route: {e}", file=sys.stderr)
            return 1
    
    # Single-leg analysis (original behavior)
    if not args.frm or not args.to:
        p.error("give both --from POINT and --to POINT (or use --route FILE for multi-leg)")

    a = resolve_point(args.frm)
    b = resolve_point(args.to)
    if not a:
        print(f"Unknown start '{args.frm}'. Try --list or use 'lat,lon'.", file=sys.stderr)
        return 2
    if not b:
        print(f"Unknown destination '{args.to}'. Try --list or use 'lat,lon'.", file=sys.stderr)
        return 2

    try:
        r = build_passage(a[2], a[0], a[1], b[2], b[0], b[1], args.when)
    except requests.RequestException as e:
        print(f"Could not reach weather service: {e}", file=sys.stderr)
        return 1

    print(json.dumps(r, indent=2, ensure_ascii=False) if args.json else format_human(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
