"""
bda_core.py — Battle Damage Assessment Core Engine
Priority-based fusion  |  150m × 150m grid system
Sources: HUMINT (P1) > IMINT (P2) > SITREP (P3)

DB Structure:  area_name → grid_id → targets → { source data, fused result }
"""

import json
import math
import os
import re
import tempfile
from datetime import datetime, timedelta
from functools import lru_cache

# ── Optional imports ─────────────────────────────────────────────────────
try:
    import pdfplumber
except ImportError:
    pdfplumber = None

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

try:
    from geopy.geocoders import Nominatim
    from geopy.exc import GeocoderTimedOut, GeocoderUnavailable
    _GEOCODER = Nominatim(user_agent="bda_intel_system_v2", timeout=5)
except ImportError:
    _GEOCODER = None

try:
    from rapidfuzz import fuzz as _rfuzz, process as _rprocess
except ImportError:
    _rfuzz = _rprocess = None

try:
    import requests as _requests
except ImportError:
    _requests = None


# ═══════════════════════════════════════════════════════════════════════════
# LLM SUMMARY (Ollama)
# ═══════════════════════════════════════════════════════════════════════════
OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "llama3.2:latest"


def generate_llm_summary(target_name: str, fused_damage: int, damage_label_str: str,
                         fused_source: str, strength: int, per_unit: list | None = None) -> str:
    """
    Generate a concise (<20 word) BDA summary using Ollama LLM.
    Falls back to template if Ollama is unavailable.
    """
    fallback = (
        f"{target_name} at {fused_damage}% ({damage_label_str}) "
        f"via {fused_source}. Str: {strength}"
    )
    if _requests is None:
        return fallback

    # Build per-unit context
    pu_info = ""
    if per_unit and len(per_unit) > 1:
        pu_parts = [f"U{i+1}:{u.get('damage_value',0)}%({u.get('source','?')})" for i, u in enumerate(per_unit)]
        pu_info = f" Per-unit: {', '.join(pu_parts)}."

    prompt = (
        f"You are a military intelligence analyst. Write a BDA (Battle Damage Assessment) summary "
        f"in UNDER 20 words. Be direct, use military tone.\n\n"
        f"Target: {target_name}\n"
        f"Strength: {strength} unit(s)\n"
        f"Fused Damage: {fused_damage}% ({damage_label_str})\n"
        f"Source: {fused_source}\n"
        f"{pu_info}\n\n"
        f"Write ONLY the summary, nothing else. Under 20 words."
    )

    try:
        resp = _requests.post(
            OLLAMA_URL,
            json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False,
                  "options": {"temperature": 0.3, "num_predict": 60}},
            timeout=10,
        )
        if resp.status_code == 200:
            text = resp.json().get("response", "").strip()
            # Clean and truncate
            text = text.replace("\n", " ").strip().strip('"').strip()
            # Enforce word limit
            words = text.split()
            if len(words) > 25:
                text = " ".join(words[:20]) + "…"
            if text:
                return text
    except Exception:
        pass
    return fallback


# ═══════════════════════════════════════════════════════════════════════════
# CONSTANTS
# ═══════════════════════════════════════════════════════════════════════════
DB_FILE = "bda_db.json"

SOURCES = ("IMINT", "HUMINT", "SITREP")
PRIORITY = {"HUMINT": 1, "IMINT": 2, "SITREP": 3}

# Grid: 150 m × 150 m
GRID_SIZE_M = 150
LAT_STEP = GRID_SIZE_M / 111320        # ≈ 0.001348°
LON_STEP = GRID_SIZE_M / 98000         # ≈ 0.001531° (≈ 150 m at ~28 °N)

TARGET_FUZZY_THRESHOLD = 78

TARGET_LIST = [
    "m1a2 abrams","leopard 2a6","leopard 2a7","t-72m1","t-80u","t-90s",
    "t-90m proryv","challenger 2","merkava mk4","type 99a","type 96b",
    "arjun mk1a","k2 black panther","leclerc mbt","pt-91 twardy",
    "bmp-1","bmp-2","bmp-3","btr-80","btr-82a","m2 bradley","stryker icv",
    "warrior ifv","cv90 ifv","pandur ii","lav-25","k21 ifv","boxer apc",
    "m777 155mm howitzer","d-30 122mm howitzer","fh-70 howitzer","m198 howitzer",
    "k9 vajra-t","pzh 2000","2s19 msta-s","as90","caesar 155mm sph",
    "bm-21 grad","bm-30 smerch","tos-1a thermobaric system",
    "pinaka mbrl","m270 mlrs","himars",
    "fn minimi","m249 saw","pkm lmg","rpk-74","negev ng7","m240b",
    "pkp pecheneg","browning m2 .50","dshk heavy mg","ak-47","ak-74","ak-12",
    "insas rifle","m4 carbine","hk416","tavor tar-21",
    "s-300","s-300 sam","s-400","patriot pac-3","nasams","iron dome","spyder sam",
    "akash sam","buk-m2","tor-m2","pantsir-s1",
    "an/mpq-65 radar","green pine radar","nebo-m radar",
    "96l6e surveillance radar","arudhra radar","rohini radar",
    "el/m-2084 radar","giraffe amb radar",
    "f-16 fighting falcon","f-15 eagle","f-22 raptor","f-35 lightning ii",
    "su-30mki","su-35s","mig-29","rafale","eurofighter typhoon",
    "j-20 mighty dragon","mirage 2000",
    "c-130j super hercules","c-17 globemaster iii","il-76 transport aircraft",
    "an-124 ruslan","airbus a400m atlas",
    "ah-64 apache","mi-28 havoc","ka-52 alligator","ah-1z viper","hal rudra",
    "oshkosh hemtt","ural-4320 military truck","kamaz-5350","tata lpta 2038",
    "man hx77","tatra t815",
    "alpha river bridge","bravo steel bridge","delta highway bridge",
    "kaveri river crossing","yamuna strategic bridge",
    "redstone tactical bridge","sector-12 bailey bridge","falcon river bridge",
    "nh-44 strategic highway","eastern supply route","sector-7 military road",
    "ridge line supply route","alpha logistics corridor",
    "desert patrol route","border patrol highway",
    "falcon forward operating base","red hawk airbase",
    "iron shield radar station","eagle observation post",
    "delta armored depot","north ridge artillery base",
]

DAMAGE_KEYWORDS = [
    (("destroyed", "total loss", "wiped out"), 100),
    (("no operational", "non-operational"), 90),
    (("immobilized", "inoperable"), 85),
    (("severe", "critical"), 75),
    (("heavy", "major"), 55),
    (("moderate",), 40),
    (("minor", "light"), 20),
]

DAMAGE_KEYWORD_OPTIONS = [
    "DESTROYED", "NON-OPERATIONAL", "IMMOBILIZED",
    "CRITICAL", "SEVERE", "MAJOR", "HEAVY",
    "MODERATE", "MINOR", "LIGHT", "NO DAMAGE",
]

MONTH_MAP = {
    "JAN": "01", "FEB": "02", "MAR": "03", "APR": "04",
    "MAY": "05", "JUN": "06", "JUL": "07", "AUG": "08",
    "SEP": "09", "OCT": "10", "NOV": "11", "DEC": "12",
}

MONTH_REV = {v: k for k, v in MONTH_MAP.items()}

# ── pre-compiled regexes ────────────────────────────────────────────────
_NORM_RE          = re.compile(r'[\s\-_./]+')
_RE_REPORT_TYPE   = re.compile(r'REPORT\s+TYPE\s*:\s*(.+)', re.I)
_RE_DTG           = re.compile(r'DTG\s*:\s*(.+)', re.I)
_RE_LOCATION      = re.compile(r'LOCATION\s*:\s*(.+)', re.I)
_RE_TARGET        = re.compile(r'TARGET\s*:\s*(.+)', re.I)
_RE_STATUS        = re.compile(r'(?:STATUS|RESULT)\s*:\s*(.+)', re.I)
# Lat/lon with optional degree symbol and N/S/E/W suffixes
_RE_LATLON        = re.compile(
    r'(-?\d+\.?\d*)\s*°?\s*([NSns])?\s*[,\s]+\s*(-?\d+\.?\d*)\s*°?\s*([EWew])?'
)
_RE_DTG_MIL       = re.compile(r'(\d{2})(\d{4})Z?(\w{3})(\d{4})', re.I)
_RE_DTG_ISO       = re.compile(r'(\d{4})-(\d{1,2})-(\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?')
_RE_DTG_DDMMYYYY  = re.compile(r'(\d{1,2})-(\d{1,2})-(\d{4})')
_RE_STRENGTH      = re.compile(r'(\d+)\s*[×xX]\s*|(\d+)\s*(?:unit|system|launcher|truck|vehicle)', re.I)
_RE_QTY_SEEN      = re.compile(r'QTY\s*(?:SEEN|OBSERVED|COUNT)\s*:\s*(\d+)', re.I)
_RE_NX_OBSERVED   = re.compile(r'(\d+)\s*[×xX]\s*OBSERVED', re.I)
_RE_DAMAGE_KW     = re.compile(
    r'\b(destroyed|total.loss|wiped.out|non-operational|no.operational|'
    r'immobilized|inoperable|critical|severe|major|heavy|moderate|minor|light)\b', re.I,
)

_TARGET_NORM_MAP = {_NORM_RE.sub("", t.lower()): t for t in TARGET_LIST}


# ═══════════════════════════════════════════════════════════════════════════
# GRID SYSTEM
# ═══════════════════════════════════════════════════════════════════════════
def lat_lon_to_grid(lat: float, lon: float):
    """Return (grid_id, center_lat, center_lon)."""
    lat_idx = int(math.floor(lat / LAT_STEP))
    lon_idx = int(math.floor(lon / LON_STEP))
    grid_id = f"G_{lat_idx}_{lon_idx}"
    clat = round((lat_idx + 0.5) * LAT_STEP, 6)
    clon = round((lon_idx + 0.5) * LON_STEP, 6)
    return grid_id, clat, clon


def grid_to_center(grid_id: str):
    """Return (center_lat, center_lon) for a grid id."""
    _, lat_s, lon_s = grid_id.split("_")
    clat = round((int(lat_s) + 0.5) * LAT_STEP, 6)
    clon = round((int(lon_s) + 0.5) * LON_STEP, 6)
    return clat, clon


# ═══════════════════════════════════════════════════════════════════════════
# REVERSE GEOCODING
# ═══════════════════════════════════════════════════════════════════════════
_area_cache: dict[str, str] = {}


def get_area_name(lat: float, lon: float) -> str:
    """Resolve coordinates to a human-readable area name via reverse geocoding."""
    key = f"{round(lat, 2)},{round(lon, 2)}"
    if key in _area_cache:
        return _area_cache[key]
    if _GEOCODER is None:
        fb = f"Area ({lat:.3f}, {lon:.3f})"
        _area_cache[key] = fb
        return fb
    try:
        loc = _GEOCODER.reverse(f"{lat}, {lon}", language="en", zoom=10)
        if loc:
            addr = loc.raw.get("address", {})
            city = (addr.get("city") or addr.get("town") or
                    addr.get("village") or addr.get("county") or
                    addr.get("state_district") or addr.get("state") or "")
            country = addr.get("country", "")
            name = f"{city}, {country}".strip(", ") if city else loc.address.split(",")[0].strip()
            # Normalize to lowercase for consistent DB keys
            name = name.strip()
            _area_cache[key] = name
            return name
    except Exception:
        pass
    fb = f"Area ({lat:.3f}, {lon:.3f})"
    _area_cache[key] = fb
    return fb


def _normalize_area_key(area_name: str) -> str:
    """Normalize area name to a consistent lowercase key for DB storage."""
    return area_name.strip().lower()


# ═══════════════════════════════════════════════════════════════════════════
# DAMAGE ASSESSMENT
# ═══════════════════════════════════════════════════════════════════════════
@lru_cache(maxsize=512)
def extract_damage_value(text: str) -> int:
    if not text:
        return 0
    t = text.lower()
    # "NO DAMAGE" is a special case
    if "no damage" in t:
        return 0
    for keywords, value in DAMAGE_KEYWORDS:
        if any(kw in t for kw in keywords):
            return value
    return 0


def damage_label(pct: int) -> str:
    if pct >= 90: return "DESTROYED"
    if pct >= 75: return "CRITICAL"
    if pct >= 55: return "MAJOR"
    if pct >= 40: return "MODERATE"
    if pct >= 20: return "MINOR"
    if pct > 0:   return "LIGHT"
    return "NO DAMAGE"


def damage_color(pct: int) -> str:
    if pct >= 90: return "#FF2020"
    if pct >= 75: return "#FF6B35"
    if pct >= 55: return "#FFB347"
    if pct >= 40: return "#FFD700"
    if pct >= 20: return "#90EE90"
    return "#4CAF50"


# ═══════════════════════════════════════════════════════════════════════════
# TARGET MATCHING
# ═══════════════════════════════════════════════════════════════════════════
def fuzzy_match_target(raw: str):
    if not raw:
        return None
    raw_lower = raw.lower().strip()
    raw_norm = _NORM_RE.sub("", raw_lower)
    for t in TARGET_LIST:
        if t in raw_lower:
            return t
    for nk, canon in _TARGET_NORM_MAP.items():
        if nk in raw_norm:
            return canon
    import difflib
    matches = difflib.get_close_matches(
        raw_norm, list(_TARGET_NORM_MAP.keys()), n=1,
        cutoff=TARGET_FUZZY_THRESHOLD / 100,
    )
    return _TARGET_NORM_MAP[matches[0]] if matches else None


def detect_targets_in_text(text: str) -> list[str]:
    found = []
    tl = text.lower()
    for t in TARGET_LIST:
        if t in tl and t.upper() not in found:
            found.append(t.upper())
    return found


# ═══════════════════════════════════════════════════════════════════════════
# PRIORITY-BASED FUSION  (per-unit averaging)
# ═══════════════════════════════════════════════════════════════════════════
def compute_fused_damage(target_rec: dict):
    """
    Compute fused damage from per_unit array (average of all unit damages).
    Falls back to single-source priority logic if per_unit is absent.
    Returns (fused_value, source_label_string).
    """
    per_unit = target_rec.get("per_unit")
    if per_unit and isinstance(per_unit, list) and len(per_unit) > 0:
        total = sum(u.get("damage_value", 0) for u in per_unit)
        avg = round(total / len(per_unit))
        # Determine contributing sources
        sources_used = sorted(
            set(u.get("source", "") for u in per_unit if u.get("source")),
            key=lambda s: PRIORITY.get(s, 99),
        )
        label = "+".join(sources_used) if sources_used else None
        return avg, label
    # Fallback: old single-source priority
    for src in sorted(SOURCES, key=lambda s: PRIORITY[s]):
        sd = target_rec.get(src)
        if sd and isinstance(sd, dict) and sd.get("value") is not None:
            return sd["value"], src
    return 0, None


def _build_per_unit_from_sources(target_rec: dict, strength: int) -> list[dict]:
    """
    Build the per_unit array by merging all available source reports with priority.
    Higher-priority source values override lower-priority ones.
    If a higher-priority source reports fewer units than strength,
    remaining units fall back to the next available source.
    """
    # Collect per-source unit lists: [(priority, source_name, unit_list)]
    src_units = []
    for src in sorted(SOURCES, key=lambda s: PRIORITY[s]):
        sd = target_rec.get(src)
        if sd and isinstance(sd, dict) and sd.get("value") is not None:
            # If this source has per_unit_detail, use it; else replicate single value
            detail = sd.get("per_unit_detail")
            if detail and isinstance(detail, list):
                src_units.append((PRIORITY[src], src, detail))
            else:
                # Single value applies to all units this source reported
                src_strength = sd.get("reported_strength", strength)
                unit_list = [{
                    "damage_value": sd["value"],
                    "damage_text": sd.get("text", ""),
                    "timestamp": sd.get("timestamp", ""),
                }] * src_strength
                src_units.append((PRIORITY[src], src, unit_list))

    if not src_units:
        return [{"damage_value": 0, "damage_text": "", "source": "", "timestamp": ""}
                for _ in range(max(strength, 1))]

    # Build per_unit: for each unit index, pick highest-priority source that covers it
    per_unit = []
    for idx in range(strength):
        assigned = False
        for _prio, src_name, unit_list in src_units:
            if idx < len(unit_list):
                u = unit_list[idx]
                per_unit.append({
                    "damage_value": u.get("damage_value", 0),
                    "damage_text": u.get("damage_text", ""),
                    "source": src_name,
                    "timestamp": u.get("timestamp", ""),
                })
                assigned = True
                break
        if not assigned:
            per_unit.append({"damage_value": 0, "damage_text": "", "source": "", "timestamp": ""})

    return per_unit


# ═══════════════════════════════════════════════════════════════════════════
# DTG PARSING & DISPLAY
# ═══════════════════════════════════════════════════════════════════════════
def parse_dtg(text: str):
    """
    Parse various DTG formats to ISO string (YYYY-MM-DDTHH:MM:SS).
    Supported:
      - Military: 151630ZMAR2024  →  2024-03-15T16:30:00
      - ISO:      2024-03-15      →  2024-03-15T00:00:00
      - DD-MM-YYYY: 08-09-2025    →  2025-09-08T00:00:00
    """
    if not text:
        return None
    text = text.strip()

    # Try ISO first: 2024-03-15 or 2024-03-15 16:30
    m = _RE_DTG_ISO.search(text)
    if m:
        y, mo, d = m.group(1), m.group(2).zfill(2), m.group(3).zfill(2)
        h = m.group(4).zfill(2) if m.group(4) else "00"
        mi = m.group(5) if m.group(5) else "00"
        return f"{y}-{mo}-{d}T{h}:{mi}:00"

    # Military DTG: 151630ZMAR2024
    m = _RE_DTG_MIL.search(text)
    if m:
        d, tm, ms, y = m.group(1), m.group(2), m.group(3).upper(), m.group(4)
        mo = MONTH_MAP.get(ms, "01")
        return f"{y}-{mo}-{d}T{tm[:2]}:{tm[2:]}:00"

    # DD-MM-YYYY: 08-09-2025
    m = _RE_DTG_DDMMYYYY.search(text)
    if m:
        d, mo, y = m.group(1).zfill(2), m.group(2).zfill(2), m.group(3)
        return f"{y}-{mo}-{d}T00:00:00"

    return None


def format_dtg_display(iso_str: str) -> str:
    """
    Convert ISO timestamp to human-friendly display.
    '2024-03-15T16:30:00' → '15 MAR 2024, 16:30Z'
    '2025-09-08T00:00:00' → '08 SEP 2025'
    """
    if not iso_str or len(iso_str) < 10:
        return iso_str or "—"
    try:
        dt = datetime.fromisoformat(iso_str)
        mo_str = MONTH_REV.get(f"{dt.month:02d}", f"{dt.month:02d}")
        if dt.hour == 0 and dt.minute == 0:
            return f"{dt.day:02d} {mo_str} {dt.year}"
        return f"{dt.day:02d} {mo_str} {dt.year}, {dt.hour:02d}:{dt.minute:02d}Z"
    except Exception:
        return iso_str[:16]


# ═══════════════════════════════════════════════════════════════════════════
# PDF EXTRACTION
# ═══════════════════════════════════════════════════════════════════════════
def extract_text_from_pdf(pdf_bytes: bytes):
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_bytes)
        tmp_path = tmp.name
    try:
        # pdfplumber
        if pdfplumber is not None:
            try:
                with pdfplumber.open(tmp_path) as pdf:
                    text = "\n".join(p.extract_text() or "" for p in pdf.pages).strip()
                if text:
                    return text
            except Exception:
                pass
        # pypdf
        if PdfReader is not None:
            try:
                reader = PdfReader(tmp_path)
                text = "\n".join(p.extract_text() or "" for p in reader.pages).strip()
                if text:
                    return text
            except Exception:
                pass
        # pdftotext fallback
        import subprocess
        try:
            r = subprocess.run(["pdftotext", tmp_path, "-"],
                               capture_output=True, text=True, timeout=10)
            if r.stdout.strip():
                return r.stdout.strip()
        except Exception:
            pass
    finally:
        os.unlink(tmp_path)
    return None


# ═══════════════════════════════════════════════════════════════════════════
# COORDINATE PARSING
# ═══════════════════════════════════════════════════════════════════════════
def parse_coordinates(text: str):
    """
    Extract (lat, lon) from text with various formats:
      - 35.8585°N 71.7824°E
      - 35.8585, 71.7824
      - 35.8585°N, 71.7824°E (WGS-84)
    Returns (lat, lon) or None.
    """
    if not text:
        return None
    # Remove common suffixes
    cleaned = re.sub(r'\(WGS-?\d*\)', '', text, flags=re.I).strip()
    m = _RE_LATLON.search(cleaned)
    if m:
        lat = float(m.group(1))
        lon = float(m.group(3))
        # Handle N/S
        if m.group(2) and m.group(2).upper() == 'S':
            lat = -lat
        # Handle E/W
        if m.group(4) and m.group(4).upper() == 'W':
            lon = -lon
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return (lat, lon)
    return None


# ═══════════════════════════════════════════════════════════════════════════
# REPORT PARSING
# ═══════════════════════════════════════════════════════════════════════════
def detect_source_type(text: str):
    tu = text.upper()
    if any(k in tu for k in ("IMINT", "IER", "ISR", "IMAGERY")):
        return "IMINT"
    if any(k in tu for k in ("HUMINT", "HSR", "SOURCE REPORT")):
        return "HUMINT"
    if any(k in tu for k in ("SITREP", "SITUATION REPORT")):
        return "SITREP"
    return None


def parse_report_sections(full_text: str) -> list[dict]:
    """
    Split multi-section text into individual reports.
    Returns list of dicts with keys: source, timestamp, coords, location_name, targets.
    """
    sections = re.split(r'(?=REPORT\s+TYPE\s*:)', full_text, flags=re.I)
    sections = [s.strip() for s in sections if s.strip()]
    parsed = []

    for section in sections:
        source = None
        for line in section.split("\n")[:8]:
            source = detect_source_type(line)
            if source:
                break
        if not source:
            continue

        dtg_m = _RE_DTG.search(section)
        timestamp = parse_dtg(dtg_m.group(1).strip()) if dtg_m else None

        coords = None
        loc_m = _RE_LOCATION.search(section)
        if loc_m:
            coords = parse_coordinates(loc_m.group(1))

        # Also check for "LINE 3 — LOCATION" pattern in SITREP
        if not coords:
            loc_m2 = re.search(r'LINE\s+\d+\s*[—\-]+\s*LOCATION\s*:\s*(.+)', section, re.I)
            if loc_m2:
                coords = parse_coordinates(loc_m2.group(1))

        location_name = None
        if loc_m:
            raw = loc_m.group(1).strip().split("\n")[0]
            raw = _RE_LATLON.sub("", raw).strip().rstrip(",;: ")
            raw = re.sub(r'\(WGS-?\d*\)', '', raw, flags=re.I).strip()
            if raw and len(raw) > 2:
                location_name = raw.title()

        # Extract targets
        targets_found = []
        cur_target, cur_damage, cur_strength = None, None, None

        lines = section.split("\n")
        for i, line in enumerate(lines):
            ls = line.strip()
            if not ls:
                continue

            # Check for "TARGET : xxx" pattern (IENT format)
            tm = _RE_TARGET.search(ls)
            if tm:
                if cur_target:
                    targets_found.append({"name": cur_target, "damage": cur_damage or "", "strength": cur_strength})
                raw_t = re.split(r'\s*[—\-]+\s*(?:STATUS|DAMAGE|LAUNCHER)', tm.group(1).strip(), flags=re.I)[0].strip()
                canon = fuzzy_match_target(raw_t)
                cur_target = canon.upper() if canon else raw_t.upper()[:40]
                cur_damage, cur_strength = None, None
                continue

            # Check for "(1) Target — NX DAMAGE" pattern (SITREP/HUMINT)
            nm = re.match(r'\s*\(\d+\)\s*(.+)', ls)
            if nm:
                if cur_target:
                    targets_found.append({"name": cur_target, "damage": cur_damage or "", "strength": cur_strength})
                item = nm.group(1).strip()
                canon = fuzzy_match_target(item)
                if not canon:
                    parts = re.split(r'\s*[—\-]+\s*', item, maxsplit=1)
                    canon = fuzzy_match_target(parts[0])
                cur_target = canon.upper() if canon else item.split("—")[0].strip().upper()[:40]
                # Extract damage from the same line
                cur_damage = item if extract_damage_value(item) > 0 else None
                # Extract strength from same line (e.g., "1× CRITICAL DAMAGE", "5X OBSERVED")
                sm = _RE_STRENGTH.search(item)
                if sm:
                    cur_strength = int(sm.group(1) or sm.group(2))
                else:
                    nm_observed = _RE_NX_OBSERVED.search(item)
                    if nm_observed:
                        cur_strength = int(nm_observed.group(1))
                    else:
                        cur_strength = 1
                continue

            # Check for "QTY SEEN : N" (IENT format)
            qty_m = _RE_QTY_SEEN.search(ls)
            if qty_m and cur_target:
                cur_strength = int(qty_m.group(1))
                continue

            # Check for "NX OBSERVED" on standalone line
            obs_m = _RE_NX_OBSERVED.search(ls)
            if obs_m and cur_target:
                cur_strength = int(obs_m.group(1))
                continue

            # Check for STATUS/RESULT line
            sm = _RE_STATUS.search(ls)
            if sm and cur_target:
                cur_damage = sm.group(1).strip()
                continue

            # Check if line itself contains damage keyword
            if cur_target and extract_damage_value(ls) > 0 and not cur_damage:
                cur_damage = ls

        if cur_target:
            targets_found.append({"name": cur_target, "damage": cur_damage or "", "strength": cur_strength})

        if targets_found:
            parsed.append({
                "source": source,
                "timestamp": timestamp,
                "coords": coords,
                "location_name": location_name,
                "targets": targets_found,
            })

    return parsed


# ═══════════════════════════════════════════════════════════════════════════
# DATABASE OPERATIONS  — Area-based hierarchy
# ═══════════════════════════════════════════════════════════════════════════
# DB Structure:
# {
#   "bajaur, pakistan": {              ← area key (lowercase)
#     "display_name": "Bajaur, Pakistan",
#     "grids": {
#       "G_26575_46870": {
#         "center_lat": 35.858,
#         "center_lon": 71.782,
#         "targets": {
#           "K9 VAJRA-T": { ... target record ... }
#         }
#       }
#     }
#   }
# }

def load_db(filepath: str | None = None) -> dict:
    fp = filepath or DB_FILE
    try:
        with open(fp, "r") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    # Auto-migrate old flat format if needed
    if data and _is_old_format(data):
        data = migrate_old_db(data)
        save_db(data, fp)
    return data


def _is_old_format(db: dict) -> bool:
    """Check if DB is in old flat grid-based format (keys start with 'G_' and have 'targets' directly)."""
    for key, val in db.items():
        if key.startswith("G_") and isinstance(val, dict) and "targets" in val:
            return True
        # New format has 'grids' key under each area
        if isinstance(val, dict) and "grids" in val:
            return False
    return False


def migrate_old_db(old_db: dict) -> dict:
    """Convert old flat {grid_id: {...}} to new {area: {grids: {grid_id: {...}}}} format."""
    new_db = {}
    for grid_id, gdata in old_db.items():
        area_name = gdata.get("area_name", f"Unknown Area")
        area_key = _normalize_area_key(area_name)

        if area_key not in new_db:
            new_db[area_key] = {
                "display_name": area_name,
                "grids": {},
            }

        new_db[area_key]["grids"][grid_id] = {
            "center_lat": gdata.get("center_lat", 0),
            "center_lon": gdata.get("center_lon", 0),
            "targets": gdata.get("targets", {}),
        }
    return new_db


def save_db(db: dict, filepath: str | None = None):
    fp = filepath or DB_FILE
    with open(fp, "w") as f:
        json.dump(db, f, indent=2, default=str)


def update_target_report(
    db: dict,
    grid_id: str,
    area_name: str,
    center_lat: float,
    center_lon: float,
    target_name: str,
    source_type: str,
    damage_text: str,
    strength: int | None,
    timestamp: str,
    per_unit_details: list | None = None,
) -> dict:
    """
    Update single source report for a target in a grid under an area.
    per_unit_details: optional list of {"damage_text": str, "damage_value": int}
                      for individual unit-level damage (Engineering Mode).
    Returns updated target record.
    """
    area_key = _normalize_area_key(area_name)

    # Ensure area exists
    if area_key not in db:
        db[area_key] = {
            "display_name": area_name,
            "grids": {},
        }

    area_data = db[area_key]

    # Ensure grid exists under area
    if grid_id not in area_data["grids"]:
        area_data["grids"][grid_id] = {
            "center_lat": center_lat,
            "center_lon": center_lon,
            "targets": {},
        }

    grid_data = area_data["grids"][grid_id]
    targets = grid_data["targets"]

    if target_name not in targets:
        targets[target_name] = {
            "strength": strength or 0,
            "last_updated": timestamp,
            "IMINT": None, "HUMINT": None, "SITREP": None,
            "per_unit": [],
            "fused_damage": 0, "fused_source": None, "summary": "",
        }

    rec = targets[target_name]
    dmg_val = extract_damage_value(damage_text)
    effective_strength = strength if (strength is not None and strength > 0) else rec.get("strength", 1) or 1

    # Build per_unit_detail for this source
    if per_unit_details and isinstance(per_unit_details, list):
        # Engineering Mode: explicit per-unit values provided
        src_per_unit = []
        for detail in per_unit_details:
            src_per_unit.append({
                "damage_value": detail.get("damage_value", 0),
                "damage_text": detail.get("damage_text", ""),
                "timestamp": timestamp,
            })
        reported_strength = len(src_per_unit)
    else:
        # PDF or single-value manual: replicate damage to all reported units
        reported_strength = effective_strength
        src_per_unit = [{
            "damage_value": dmg_val,
            "damage_text": damage_text.strip()[:200],
            "timestamp": timestamp,
        }] * reported_strength

    rec[source_type] = {
        "text": damage_text.strip()[:200],
        "value": dmg_val,
        "timestamp": timestamp,
        "reported_strength": reported_strength,
        "per_unit_detail": src_per_unit,
    }
    if strength is not None and strength > 0:
        # Update strength to max of current and reported
        rec["strength"] = max(rec.get("strength", 0), strength)
    rec["last_updated"] = timestamp

    # Rebuild per_unit from all sources using priority
    final_strength = rec.get("strength", 1) or 1
    rec["per_unit"] = _build_per_unit_from_sources(rec, final_strength)

    fv, fs = compute_fused_damage(rec)
    rec["fused_damage"] = fv
    rec["fused_source"] = fs
    # Build priority tag
    if fs:
        src_parts = fs.split("+")
        ptags = [f"P{PRIORITY.get(s, '?')}" for s in src_parts]
        ptag = "+".join(ptags)
    else:
        ptag = "?"
    rec["summary"] = generate_llm_summary(
        target_name, fv, damage_label(fv), fs or "?",
        rec.get("strength", 0), rec.get("per_unit"),
    )
    return rec


# ═══════════════════════════════════════════════════════════════════════════
# MULTI-PDF PROCESSING
# ═══════════════════════════════════════════════════════════════════════════
def process_pdf_report(pdf_bytes: bytes, db: dict):
    """Process single PDF → parse → update DB.  Returns (messages, updated_list)."""
    msgs, updated = [], []
    text = extract_text_from_pdf(pdf_bytes)
    if not text:
        return ["❌ Failed to extract text from PDF."], []
    msgs.append(f"📄 Extracted {len(text):,} chars from PDF")

    reports = parse_report_sections(text)
    if not reports:
        return msgs + ["⚠️ No recognizable report sections found in PDF."], []

    now_ts = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    for rpt in reports:
        source = rpt["source"]
        ts = rpt["timestamp"] or now_ts
        coords = rpt["coords"]
        if not coords:
            msgs.append(f"⚠️ No coordinates in {source} section — skipped.")
            continue
        lat, lon = coords
        grid_id, clat, clon = lat_lon_to_grid(lat, lon)
        area = get_area_name(lat, lon)
        for tgt in rpt["targets"]:
            rec = update_target_report(
                db, grid_id, area, clat, clon,
                tgt["name"], source, tgt["damage"],
                tgt.get("strength"), ts,
            )
            fv = rec["fused_damage"]
            msgs.append(
                f"✅ {tgt['name']} [{source}] → {grid_id} ({area}) "
                f"| Fused: {fv}% ({damage_label(fv)}) via {rec['fused_source']}"
            )
            updated.append({"grid_id": grid_id, "area_name": area,
                            "target": tgt["name"], "source": source, "record": rec})
    return msgs, updated


def process_multiple_pdfs(pdf_list: list, db: dict):
    """
    Process up to 3 PDFs at once.
    pdf_list: list of (filename, pdf_bytes) tuples.
    Returns (all_messages, all_updated).
    """
    all_msgs = []
    all_updated = []

    if len(pdf_list) > 3:
        all_msgs.append("⚠️ Maximum 3 PDFs allowed. Processing first 3 only.")
        pdf_list = pdf_list[:3]

    for i, (filename, pdf_bytes) in enumerate(pdf_list, 1):
        all_msgs.append(f"\n📋 ── PROCESSING REPORT {i}/{len(pdf_list)}: {filename} ──")
        msgs, updated = process_pdf_report(pdf_bytes, db)
        all_msgs.extend(msgs)
        all_updated.extend(updated)

    return all_msgs, all_updated


# ═══════════════════════════════════════════════════════════════════════════
# AREA QUERY HELPERS
# ═══════════════════════════════════════════════════════════════════════════
def get_all_areas(db: dict) -> list[str]:
    """Return sorted list of area display names in the DB."""
    areas = []
    for area_key, area_data in db.items():
        display = area_data.get("display_name", area_key)
        areas.append(display)
    return sorted(areas)


def query_by_area(db: dict, search: str, days: int | None = None) -> list[dict]:
    """
    Search DB by area name, grid ID, or target name.
    Optionally filter by date range (last N days).
    Returns list of:
      {"area_key", "area_name", "grid_id", "grid_data", "filtered_targets"}
    """
    results = []
    query_lower = search.strip().lower()

    if days:
        cutoff = (datetime.today() - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00")
    else:
        cutoff = None

    for area_key, area_data in db.items():
        area_display = area_data.get("display_name", area_key)
        area_lower = area_key.lower()
        grids = area_data.get("grids", {})

        area_match = query_lower in area_lower or query_lower in area_display.lower()

        for grid_id, grid_data in grids.items():
            grid_match = query_lower in grid_id.lower()
            target_match = any(query_lower in t.lower() for t in grid_data.get("targets", {}))

            if area_match or grid_match or target_match:
                # Filter targets by date & search
                filtered = {}
                for tname, trec in grid_data.get("targets", {}).items():
                    lu = trec.get("last_updated", "")
                    # Date filter
                    if cutoff and lu < cutoff:
                        continue
                    # If match was by target name (not area/grid), only show matching targets
                    if target_match and not area_match and not grid_match:
                        if query_lower not in tname.lower():
                            continue
                    filtered[tname] = trec

                if filtered:
                    results.append({
                        "area_key": area_key,
                        "area_name": area_display,
                        "grid_id": grid_id,
                        "grid_data": grid_data,
                        "filtered_targets": filtered,
                    })

    return results


def get_area_summary(db: dict) -> list[dict]:
    """
    Return summary of each area for database display.
    Returns list of {area_key, area_name, total_grids, total_targets, last_updated, grids: {...}}.
    """
    summaries = []
    for area_key, area_data in db.items():
        grids = area_data.get("grids", {})
        total_targets = sum(len(g.get("targets", {})) for g in grids.values())
        all_dates = []
        for g in grids.values():
            for t in g.get("targets", {}).values():
                lu = t.get("last_updated", "")
                if lu:
                    all_dates.append(lu)
        last_updated = max(all_dates) if all_dates else "—"

        summaries.append({
            "area_key": area_key,
            "area_name": area_data.get("display_name", area_key),
            "total_grids": len(grids),
            "total_targets": total_targets,
            "last_updated": last_updated,
            "grids": grids,
        })

    # Sort by most recent update
    summaries.sort(key=lambda x: x["last_updated"], reverse=True)
    return summaries
