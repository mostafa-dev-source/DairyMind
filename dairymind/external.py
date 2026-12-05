
"""Bounded, optional, read-only public data integrations."""
import json
import math
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from .domain import LOCATIONS, SUPPLIERS, timestamp

MAX_BYTES = 750_000
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
NEWS_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
RSS_URL = "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml"
CATEGORIES = {
    "conflict": ("conflict", "war", "ceasefire", "missile"),
    "border restriction": ("border closure", "border restriction", "import ban", "customs", "import restrictions"),
    "shipping delay": ("shipping", "port closure", "freight", "strait"),
    "supplier disruption": ("supplier", "milk shortage", "food import", "dairy supply"),
    "extreme weather": ("flood", "heatwave", "cyclone", "storm"),
    "commodity pressure": ("commodity prices", "milk prices", "food prices", "oil prices"),
    "infrastructure": ("power outage", "infrastructure", "grid failure"),
}
PLACES = ("Qatar", "Doha", "Saudi Arabia", "Riyadh", "Oman", "Kuwait", "Bahrain", "UAE", "Dubai", "Hormuz", "Gulf", "Red Sea", "Abu Samra")

def now():
    return datetime.now(timezone.utc)

def fetch(url, query=None, data=None):
    uri = url + ("?" + urlencode(query) if query else "")
    headers = {"User-Agent": "DairyMind-local-research/1.0"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = Request(uri, data=json.dumps(data).encode() if data is not None else None, headers=headers)
    with urlopen(request, timeout=5) as response:
        content = response.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError("Provider response exceeds limit")
    return content

def weather(location):
    lat, lon = LOCATIONS[location]
    body = json.loads(fetch(FORECAST_URL, {
        "latitude": lat, "longitude": lon, "hourly": "temperature_2m", "current": "temperature_2m",
        "forecast_days": 7, "timezone": "GMT",
    }))
    temps = body["hourly"]["temperature_2m"]
    times = body["hourly"]["time"]
    series = [
        {"time": t + "+00:00", "c": float(v)}
        for t, v in zip(times, temps, strict=True)
        if v is not None and math.isfinite(float(v)) and -20 < float(v) < 70 and datetime.fromisoformat(t).replace(tzinfo=timezone.utc) >= now().replace(minute=0, second=0, microsecond=0)
    ]
    current = float(body["current"]["temperature_2m"])
    if len(series) < 24 or not -20 < current < 70:
        raise ValueError("Incomplete or invalid external weather")
    return {"location": location, "series": series, "current": current, "retrieved": now().isoformat(), "source": "Open-Meteo", "archive": None}

def archive(location):
    lat, lon = LOCATIONS[location]
    payload = json.loads(fetch(ARCHIVE_URL, {
        "latitude": lat, "longitude": lon, "start_date": "2025-01-01", "end_date": "2026-06-30",
        "daily": "temperature_2m_max", "timezone": "GMT",
    }))["daily"]
    points = [{"date": day, "max_c": float(v)} for day, v in zip(payload["time"], payload["temperature_2m_max"], strict=True) if v is not None and -20 < float(v) < 70]
    return {"source": "Open-Meteo Historical Weather (reanalysis)", "days": len(points), "peak_c": max(p["max_c"] for p in points), "hot_days": sum(p["max_c"] >= 42 for p in points), "series": points}

def classify_articles(articles):
    events, seen = [], set()
    for article in articles[:80]:
        if not isinstance(article, dict):
            continue
        title = re.sub(r"\s+", " ", str(article.get("title", "")))[:240].strip()
        url = str(article.get("url", ""))[:500]
        try:
            parsed = urlparse(url)
            valid = parsed.scheme in {"https", "http"} and parsed.hostname and parsed.username is None
        except ValueError:
            valid = False
        if not valid:
            continue
        words = title.casefold()
        place = next((p for p in PLACES if re.search(r"\b" + re.escape(p.casefold()) + r"\b", words)), None)
        category = next((c for c, triggers in CATEGORIES.items() if any(re.search(r"\b" + re.escape(term) + r"\b", words) for term in triggers)), None)
        fingerprint = re.sub(r"[^a-z0-9]+", " ", words).strip()
        if not place or not category or any(len(set(fingerprint.split()) & set(item.split())) / max(1, len(set(fingerprint.split()) | set(item.split()))) >= .82 for item in seen):
            continue
        try:
            publication = article.get("published")
            indexed = article.get("seendate")
            published_at = parsedate_to_datetime(publication).isoformat() if publication else None
            indexed_at = datetime.strptime(indexed, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).isoformat() if indexed else None
        except (TypeError, ValueError):
            published_at, indexed_at = None, None
        seen.add(fingerprint)
        route = SUPPLIERS[2 if category == "shipping delay" else 1]
        trusted_origin = parsed.hostname in {"www.bbc.com", "www.bbc.co.uk", "www.reuters.com", "www.aljazeera.com", "apnews.com"}
        events.append({
            "description": title, "location": place, "source": parsed.hostname, "url": url,
            "published": published_at, "indexed": indexed_at, "origin": article.get("origin", "GDELT DOC 2.0"),
            "category": category, "supplier": route["name"], "route": route["route"],
            "consequence": "Potential lead-time variation on the modeled route.",
            "risk": "moderate", "uncertainty": "High • headline screening; verify route exposure with the supplier.",
            "credibility": "Recognized publisher domain" if trusted_origin else "Publisher domain needs review",
            "response": "Verify service availability and review alternate suppliers before committing inventory.",
        })
    return events

def news():
    records = []
    errors = []
    try:
        articles = json.loads(fetch(NEWS_URL, {
            "query": '(Qatar OR "Saudi Arabia" OR Gulf OR Hormuz) (shipping OR disruption OR border OR heatwave OR freight)',
            "mode": "ArtList", "format": "json", "maxrecords": 40, "timespan": "7d",
        })).get("articles", [])
        if isinstance(articles, list):
            records.extend(articles)
        else:
            raise ValueError("Invalid GDELT article list")
    except (OSError, ValueError, AttributeError, TypeError) as error:
        errors.append(type(error).__name__)
    try:
        raw = fetch(RSS_URL)
        if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
            raise ValueError("Unsafe RSS document type")
        rss = ElementTree.fromstring(raw)
        records = [
            {"title": row.findtext("title"), "url": row.findtext("link"), "published": row.findtext("pubDate"), "origin": "BBC Middle East RSS"}
            for row in rss.findall(".//item")[:40]
        ] + records
    except (OSError, ValueError, ElementTree.ParseError) as error:
        errors.append(type(error).__name__)
    status = ("available", "partial", "unavailable")[len(errors)]
    return {"events": classify_articles(records), "retrieved": now().isoformat(),
            "status": status, "failed_sources": len(errors)}

def simulated_weather(scenario, hour, length=168):
    # Heatwave magnitude ramps toward the 14:00 peak and recedes after two days.
    def temperature(step):
        local_hour = timestamp(step).hour
        amplitude = max(0, math.cos((local_hour - 14) * math.tau / 24))
        wave = scenario.heatwave * max(.25, 1 - max(0, step - 48) / 144)
        return round(scenario.ambient - 8 + (8 + wave) * amplitude, 2)
    return [{"time": timestamp(t).isoformat(), "c": temperature(t)} for t in range(hour, hour + length)]

def weather_input(scenario, state):
    cached = state.get("weather")
    if state.get("use_weather") and cached and cached["location"] == scenario.location:
        age = (now() - datetime.fromisoformat(cached["retrieved"])).total_seconds()
        offset = state["hour"] - cached["simulation_hour"]
        points = cached["series"][offset:]
        if 0 <= age <= 21600 and len(points) >= 12:
            return (points, "Open-Meteo • cached" if age > 1800 or cached.get("refresh_failed") else "Open-Meteo • public forecast",
                    cached["current"] if offset == 0 else points[0]["c"])
    points = simulated_weather(scenario, state["hour"])
    return points, "Synthetic scenario • public fallback" if state.get("use_weather") else "Synthetic scenario", points[0]["c"]
