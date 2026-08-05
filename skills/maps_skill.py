"""
J.A.R.V.I.S. MAPS SKILL
=======================

Location search, nearby-POI discovery, place details and routing — built
entirely on free, key-less OpenStreetMap infrastructure.

Providers
---------
* Geocoding / search : Nominatim (openstreetmap.org)   — no key, 1 req/s
* Fuzzy fallback     : Photon (komoot.io)              — no key, typo tolerant
* Nearby POIs        : Overpass API                    — no key
* Routing            : OSRM demo server                — no key

Nominatim's usage policy requires an identifying User-Agent and a hard
limit of one request per second; `_rate_limit()` enforces that globally
for every Nominatim call made by this process.

The returned `metadata` stays backwards compatible with the old Google
implementation (top-level name/lat/lng/zoom) and adds `places`, `bbox`
and `route` for the animated HUD.
"""

import asyncio
import math
import time

import httpx

from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Endpoints (all free, no API key)
# ---------------------------------------------------------------------------
NOMINATIM_BASE = "https://nominatim.openstreetmap.org"
PHOTON_BASE    = "https://photon.komoot.io/api"
OVERPASS_URLS  = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
OSRM_BASE      = "https://router.project-osrm.org/route/v1"

# Required by the Nominatim usage policy.
USER_AGENT = "JARVIS-Desktop-Assistant/2.0 (personal assistant; contact: local-app)"
HEADERS    = {"User-Agent": USER_AGENT, "Accept-Language": "en"}

HTTP_TIMEOUT = 20.0

# OSRM profile names for the modes we expose.
_OSRM_PROFILES = {
    "driving": "driving",
    "drive":   "driving",
    "car":     "driving",
    "walking": "foot",
    "walk":    "foot",
    "foot":    "foot",
    "cycling": "bike",
    "bike":    "bike",
    "transit": "driving",   # OSRM has no transit — fall back to driving
}

# Natural-language keyword -> OpenStreetMap tag, for Overpass nearby search.
_POI_TAGS = {
    "cafe": ("amenity", "cafe"), "coffee": ("amenity", "cafe"),
    "coffee shop": ("amenity", "cafe"), "restaurant": ("amenity", "restaurant"),
    "food": ("amenity", "restaurant"), "eat": ("amenity", "restaurant"),
    "fast food": ("amenity", "fast_food"), "bar": ("amenity", "bar"),
    "pub": ("amenity", "pub"), "hospital": ("amenity", "hospital"),
    "clinic": ("amenity", "clinic"), "doctor": ("amenity", "doctors"),
    "pharmacy": ("amenity", "pharmacy"), "chemist": ("amenity", "pharmacy"),
    "bank": ("amenity", "bank"), "atm": ("amenity", "atm"),
    "fuel": ("amenity", "fuel"), "petrol": ("amenity", "fuel"),
    "gas station": ("amenity", "fuel"), "charging": ("amenity", "charging_station"),
    "ev charger": ("amenity", "charging_station"),
    "parking": ("amenity", "parking"), "police": ("amenity", "police"),
    "fire station": ("amenity", "fire_station"), "post office": ("amenity", "post_office"),
    "school": ("amenity", "school"), "college": ("amenity", "college"),
    "university": ("amenity", "university"), "library": ("amenity", "library"),
    "cinema": ("amenity", "cinema"), "movie theatre": ("amenity", "cinema"),
    "theatre": ("amenity", "theatre"), "nightclub": ("amenity", "nightclub"),
    "hotel": ("tourism", "hotel"), "hostel": ("tourism", "hostel"),
    "museum": ("tourism", "museum"), "attraction": ("tourism", "attraction"),
    "viewpoint": ("tourism", "viewpoint"), "zoo": ("tourism", "zoo"),
    "supermarket": ("shop", "supermarket"), "grocery": ("shop", "supermarket"),
    "mall": ("shop", "mall"), "bakery": ("shop", "bakery"),
    "clothes": ("shop", "clothes"), "electronics": ("shop", "electronics"),
    "hardware": ("shop", "hardware"), "book": ("shop", "books"),
    "bookstore": ("shop", "books"), "salon": ("shop", "hairdresser"),
    "barber": ("shop", "hairdresser"),
    "gym": ("leisure", "fitness_centre"), "fitness": ("leisure", "fitness_centre"),
    "park": ("leisure", "park"), "playground": ("leisure", "playground"),
    "swimming": ("leisure", "swimming_pool"), "stadium": ("leisure", "stadium"),
    "airport": ("aeroway", "aerodrome"),
    "station": ("railway", "station"), "train station": ("railway", "station"),
    "bus stop": ("highway", "bus_stop"),
}

# ---------------------------------------------------------------------------
# Global Nominatim rate limiter (policy: max 1 request/second)
# ---------------------------------------------------------------------------
_nominatim_lock = asyncio.Lock()
_nominatim_last = 0.0


async def _rate_limit():
    global _nominatim_last
    async with _nominatim_lock:
        wait = 1.05 - (time.monotonic() - _nominatim_last)
        if wait > 0:
            await asyncio.sleep(wait)
        _nominatim_last = time.monotonic()


def _zoom_for_bbox(bbox) -> float:
    """Pick a sensible zoom level from a [south, north, west, east] bbox."""
    if not bbox:
        return 14.0
    try:
        south, north, west, east = (float(v) for v in bbox)
    except (TypeError, ValueError):
        return 14.0
    span = max(abs(north - south), abs(east - west) * 0.7)
    if span <= 0:
        return 16.0
    # 360 degrees across the viewport == zoom 0; each zoom halves the span.
    zoom = math.log2(360.0 / span) + 0.4
    return round(max(3.0, min(17.0, zoom)), 2)


def _short_name(display_name: str) -> str:
    return (display_name or "").split(",")[0].strip()


def _pretty_category(hit: dict) -> str:
    """Human label like 'Cafe' or 'Railway Station' from OSM class/type."""
    cat = hit.get("type") or hit.get("class") or ""
    return cat.replace("_", " ").title()


class MapsSkill(BaseSkill):
    """Search locations, find nearby places, get details and routes — key-free."""

    @property
    def name(self) -> str:
        return "maps"

    @property
    def description(self) -> str:
        return (
            "Search for any place, address or landmark on the map; find nearby "
            "points of interest (cafes, hospitals, fuel, hotels...); get details "
            "about a place; or calculate a driving/walking/cycling route between "
            "two locations. Opens the animated JARVIS map HUD with the results "
            "marked. Uses free OpenStreetMap services — no API key needed."
        )

    def __init__(self):
        # No API key. Nothing to configure.
        pass

    # ================================================== tool definition
    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["search", "nearby", "details", "directions"],
                            "description": (
                                "search = find a place/address/landmark. "
                                "nearby = find POIs of a category around a location. "
                                "details = full info for a place id from a previous result. "
                                "directions = route between two places."
                            ),
                        },
                        "query": {
                            "type": "string",
                            "description": (
                                "For 'search': the place to find (e.g. 'Eiffel Tower', "
                                "'Kochi, Kerala'). For 'nearby': the category to look "
                                "for (e.g. 'coffee', 'pharmacy', 'petrol')."
                            ),
                        },
                        "near": {
                            "type": "string",
                            "description": (
                                "For 'nearby': the location to search around "
                                "(e.g. 'Times Square'). Omit to use the last searched place."
                            ),
                        },
                        "radius": {
                            "type": "integer",
                            "description": "For 'nearby': search radius in metres (default 2000).",
                        },
                        "origin": {
                            "type": "string",
                            "description": "For 'directions': starting location.",
                        },
                        "destination": {
                            "type": "string",
                            "description": "For 'directions': destination location.",
                        },
                        "mode": {
                            "type": "string",
                            "enum": ["driving", "walking", "cycling"],
                            "description": "For 'directions': travel mode (default driving).",
                        },
                        "place_id": {
                            "type": "string",
                            "description": (
                                "For 'details': the id returned by a previous search "
                                "(format like 'N240109189')."
                            ),
                        },
                        "limit": {
                            "type": "integer",
                            "description": "Maximum number of results to mark on the map (default 6).",
                        },
                    },
                    "required": ["action"],
                },
            },
        }

    # ========================================================== execute
    async def execute(self, progress_callback=None, **kwargs) -> SkillResult:
        # The orchestrator may pass args directly, or nested under "params".
        params = kwargs.get("params") or {}
        get = lambda k, d=None: params.get(k, kwargs.get(k, d))  # noqa: E731

        action      = (get("action") or "search").lower()
        query       = (get("query") or "").strip()
        near        = (get("near") or "").strip()
        origin      = (get("origin") or "").strip()
        destination = (get("destination") or "").strip()
        mode        = (get("mode") or "driving").lower()
        place_id    = (get("place_id") or "").strip()

        try:
            radius = int(get("radius") or 2000)
        except (TypeError, ValueError):
            radius = 2000
        try:
            limit = int(get("limit") or 6)
        except (TypeError, ValueError):
            limit = 6
        limit = max(1, min(limit, 25))

        try:
            if action == "search":
                if progress_callback:
                    await progress_callback(f"Scanning global map index for '{query}'...")
                return await self._search(query, limit)

            if action == "nearby":
                if progress_callback:
                    await progress_callback(f"Sweeping for '{query}' within {radius} m...")
                return await self._nearby(query, near, radius, limit)

            if action == "details":
                if progress_callback:
                    await progress_callback("Pulling place record...")
                return await self._details(place_id)

            if action == "directions":
                if progress_callback:
                    await progress_callback(f"Plotting {mode} route...")
                return await self._directions(origin, destination, mode)

            return SkillResult(success=False, data=f"Unknown map action: {action}",
                               error="BAD_ACTION")
        except httpx.HTTPError as e:
            log.error(f"Maps network error ({action}): {e}")
            return SkillResult(
                success=False,
                data="The map service is unreachable right now, Sir. Check the network link.",
                error="NETWORK_ERROR",
            )
        except Exception as e:
            log.error(f"Maps skill failed ({action}): {e}", exc_info=True)
            return SkillResult(success=False, data=f"Map operation failed: {e}",
                               error="MAPS_ERROR")

    # ============================================================ search
    async def _search(self, query: str, limit: int) -> SkillResult:
        if not query:
            return SkillResult(success=False, data="Please tell me what to look for on the map.",
                               error="NO_QUERY")

        hits = await self._nominatim_search(query, limit)
        provider = "nominatim"
        if not hits:
            hits = await self._photon_search(query, limit)
            provider = "photon"

        if not hits:
            return SkillResult(
                success=False,
                data=f"I could not find '{query}' on the map, Sir.",
                error="NOT_FOUND",
            )

        top = hits[0]
        places = [self._place_payload(h) for h in hits]
        bbox = top.get("boundingbox")
        zoom = _zoom_for_bbox(bbox)

        lines = [f"{i + 1}. {p['name']} — {p['address']}" for i, p in enumerate(places[:limit])]
        summary = (
            f"Found {places[0]['name']} at {places[0]['address']}."
            + (f"\nOther matches:\n" + "\n".join(lines[1:]) if len(lines) > 1 else "")
        )

        return SkillResult(
            success=True,
            data=summary,
            metadata={
                "action": "search",
                "query": query,
                "provider": provider,
                # backwards-compatible top-level fields (tkinter HUD reads these)
                "name": places[0]["name"],
                "address": places[0]["address"],
                "lat": places[0]["lat"],
                "lng": places[0]["lng"],
                "zoom": zoom,
                "place_id": places[0]["place_id"],
                "bbox": self._bbox_payload(bbox),
                "places": places,
            },
        )

    # ============================================================ nearby
    async def _nearby(self, category: str, near: str, radius: int, limit: int) -> SkillResult:
        if not category:
            return SkillResult(success=False, data="What kind of place should I look for?",
                               error="NO_QUERY")
        if not near:
            return SkillResult(
                success=False,
                data="Tell me where to search around, Sir (e.g. 'cafes near Brigade Road').",
                error="NO_ANCHOR",
            )

        anchor_hits = await self._nominatim_search(near, 1)
        if not anchor_hits:
            return SkillResult(success=False, data=f"I could not locate '{near}'.",
                               error="ANCHOR_NOT_FOUND")

        anchor = self._place_payload(anchor_hits[0])
        elements = await self._overpass_around(category, anchor["lat"], anchor["lng"],
                                               radius, limit)

        if not elements:
            return SkillResult(
                success=False,
                data=f"No {category} found within {radius} m of {anchor['name']}.",
                error="NO_RESULTS",
            )

        places = []
        for el in elements:
            tags = el.get("tags", {})
            lat = el.get("lat") or (el.get("center") or {}).get("lat")
            lon = el.get("lon") or (el.get("center") or {}).get("lon")
            if lat is None or lon is None:
                continue
            dist = self._haversine(anchor["lat"], anchor["lng"], float(lat), float(lon))
            places.append({
                "name": tags.get("name") or category.title(),
                "address": self._tag_address(tags) or f"{int(dist)} m from {anchor['name']}",
                "lat": float(lat),
                "lng": float(lon),
                "category": category.title(),
                "distance_m": int(dist),
                "place_id": f"{el.get('type', 'N')[:1].upper()}{el.get('id', '')}",
                "website": tags.get("website", ""),
                "phone": tags.get("phone") or tags.get("contact:phone", ""),
                "opening_hours": tags.get("opening_hours", ""),
            })

        places.sort(key=lambda p: p["distance_m"])
        places = places[:limit]

        listing = "\n".join(
            f"{i + 1}. {p['name']} — {p['distance_m']} m" for i, p in enumerate(places)
        )
        return SkillResult(
            success=True,
            data=f"Found {len(places)} {category} near {anchor['name']}:\n{listing}",
            metadata={
                "action": "nearby",
                "query": category,
                "provider": "overpass",
                "name": f"{category.title()} near {anchor['name']}",
                "address": anchor["address"],
                "lat": anchor["lat"],
                "lng": anchor["lng"],
                "zoom": 15.0 if radius <= 2000 else 13.5,
                "radius": radius,
                "anchor": anchor,
                "places": places,
            },
        )

    # =========================================================== details
    async def _details(self, place_id: str) -> SkillResult:
        if not place_id:
            return SkillResult(success=False, data="Missing place id.", error="NO_PLACE_ID")

        osm_id = place_id.upper()
        if osm_id[0] not in "NWR":
            osm_id = "N" + osm_id

        await _rate_limit()
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers=HEADERS) as client:
            resp = await client.get(
                f"{NOMINATIM_BASE}/lookup",
                params={"osm_ids": osm_id, "format": "jsonv2",
                        "addressdetails": 1, "extratags": 1},
            )
            payload = resp.json()

        if not payload:
            return SkillResult(success=False, data="No record for that place.",
                               error="NOT_FOUND")

        hit = payload[0]
        place = self._place_payload(hit)
        extra = hit.get("extratags") or {}
        place.update({
            "website": extra.get("website", ""),
            "phone": extra.get("phone", ""),
            "opening_hours": extra.get("opening_hours", ""),
            "wikipedia": extra.get("wikipedia", ""),
        })

        detail_lines = [f"{place['name']} ({place['category']})", place["address"]]
        for label, key in (("Phone", "phone"), ("Website", "website"),
                           ("Hours", "opening_hours")):
            if place.get(key):
                detail_lines.append(f"{label}: {place[key]}")

        return SkillResult(
            success=True,
            data="\n".join(detail_lines),
            metadata={
                "action": "details", "provider": "nominatim",
                "name": place["name"], "address": place["address"],
                "lat": place["lat"], "lng": place["lng"],
                "zoom": _zoom_for_bbox(hit.get("boundingbox")),
                "place_id": place["place_id"],
                "places": [place],
            },
        )

    # ======================================================== directions
    async def _directions(self, origin: str, destination: str, mode: str) -> SkillResult:
        if not origin or not destination:
            return SkillResult(
                success=False,
                data="I need both a starting point and a destination, Sir.",
                error="MISSING_ENDPOINT",
            )

        start_hits = await self._nominatim_search(origin, 1)
        if not start_hits:
            return SkillResult(success=False, data=f"Could not locate '{origin}'.",
                               error="ORIGIN_NOT_FOUND")
        end_hits = await self._nominatim_search(destination, 1)
        if not end_hits:
            return SkillResult(success=False, data=f"Could not locate '{destination}'.",
                               error="DEST_NOT_FOUND")

        a = self._place_payload(start_hits[0])
        b = self._place_payload(end_hits[0])
        profile = _OSRM_PROFILES.get(mode, "driving")

        url = (f"{OSRM_BASE}/{profile}/"
               f"{a['lng']},{a['lat']};{b['lng']},{b['lat']}")
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers=HEADERS) as client:
            resp = await client.get(url, params={"overview": "full",
                                                 "geometries": "geojson",
                                                 "steps": "false"})
            data = resp.json()

        routes = data.get("routes") or []
        if not routes:
            return SkillResult(
                success=False,
                data=f"No {mode} route found between {a['name']} and {b['name']}.",
                error="NO_ROUTE",
            )

        route = routes[0]
        km = route["distance"] / 1000.0
        mins = route["duration"] / 60.0
        eta = (f"{mins:.0f} min" if mins < 90
               else f"{mins / 60:.1f} h")

        a_marked = dict(a, label="ORIGIN")
        b_marked = dict(b, label="DESTINATION")

        return SkillResult(
            success=True,
            data=(f"{mode.title()} route from {a['name']} to {b['name']}: "
                  f"{km:.1f} km, about {eta}."),
            metadata={
                "action": "directions", "provider": "osrm", "mode": mode,
                "name": f"{a['name']} → {b['name']}",
                "address": b["address"],
                # centre the camera between the two endpoints
                "lat": (a["lat"] + b["lat"]) / 2,
                "lng": (a["lng"] + b["lng"]) / 2,
                "zoom": _zoom_for_bbox([
                    min(a["lat"], b["lat"]), max(a["lat"], b["lat"]),
                    min(a["lng"], b["lng"]), max(a["lng"], b["lng"]),
                ]),
                "places": [a_marked, b_marked],
                "route": {
                    "distance_km": round(km, 2),
                    "duration_min": round(mins, 1),
                    "eta": eta,
                    "mode": mode,
                    "coordinates": route["geometry"]["coordinates"],  # [lng, lat] pairs
                },
            },
        )

    # ================================================= provider helpers
    async def _nominatim_search(self, query: str, limit: int) -> list:
        await _rate_limit()
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers=HEADERS) as client:
                resp = await client.get(
                    f"{NOMINATIM_BASE}/search",
                    params={"q": query, "format": "jsonv2", "limit": max(1, limit),
                            "addressdetails": 1, "extratags": 1},
                )
                data = resp.json()
            return data if isinstance(data, list) else []
        except Exception as e:
            log.warning(f"Nominatim search failed for {query!r}: {e}")
            return []

    async def _photon_search(self, query: str, limit: int) -> list:
        """Typo-tolerant fallback. Normalised into Nominatim's shape."""
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers=HEADERS) as client:
                resp = await client.get(PHOTON_BASE, params={"q": query, "limit": max(1, limit)})
                data = resp.json()
        except Exception as e:
            log.warning(f"Photon search failed for {query!r}: {e}")
            return []

        out = []
        for feat in data.get("features", []):
            props = feat.get("properties", {})
            coords = (feat.get("geometry") or {}).get("coordinates") or []
            if len(coords) < 2:
                continue
            parts = [props.get(k) for k in
                     ("street", "city", "state", "country") if props.get(k)]
            out.append({
                "lat": coords[1], "lon": coords[0],
                "display_name": ", ".join([props.get("name", query)] + parts),
                "name": props.get("name", query),
                "class": props.get("osm_key", ""), "type": props.get("osm_value", ""),
                "osm_type": props.get("osm_type", "N"), "osm_id": props.get("osm_id", ""),
                "boundingbox": None,
            })
        return out

    async def _overpass_around(self, category: str, lat: float, lng: float,
                               radius: int, limit: int) -> list:
        """Query Overpass for POIs of `category` around a point."""
        key_val = None
        cat_l = category.lower().strip()
        for kw, tag in _POI_TAGS.items():
            if kw in cat_l:
                key_val = tag
                break

        if key_val:
            key, value = key_val
            selector = f'nwr["{key}"="{value}"](around:{radius},{lat},{lng});'
        else:
            # Unknown category — fall back to a name match on any POI.
            safe = cat_l.replace('"', "")
            selector = (f'nwr["name"~"{safe}",i]'
                        f'["amenity"](around:{radius},{lat},{lng});')

        q = f"[out:json][timeout:25];({selector});out center {limit * 3};"

        for url in OVERPASS_URLS:
            try:
                async with httpx.AsyncClient(timeout=40.0, headers=HEADERS) as client:
                    resp = await client.post(url, content=q.encode("utf-8"))
                    data = resp.json()
                elements = data.get("elements", [])
                # Prefer named results — unnamed nodes are noise on a HUD.
                named = [e for e in elements if (e.get("tags") or {}).get("name")]
                return named or elements
            except Exception as e:
                log.warning(f"Overpass mirror failed ({url}): {e}")
                continue
        return []

    # ==================================================== small helpers
    def _place_payload(self, hit: dict) -> dict:
        """Normalise a Nominatim/Photon hit into the HUD marker shape."""
        display = hit.get("display_name", "")
        osm_type = (hit.get("osm_type") or "node")[:1].upper()
        return {
            "name": hit.get("name") or _short_name(display) or "Unknown",
            "address": display or "",
            "lat": float(hit.get("lat", 0.0)),
            "lng": float(hit.get("lon", 0.0)),
            "category": _pretty_category(hit),
            "place_id": f"{osm_type}{hit.get('osm_id', '')}",
        }

    def _bbox_payload(self, bbox):
        """Nominatim gives [south, north, west, east] as strings."""
        if not bbox:
            return None
        try:
            s, n, w, e = (float(v) for v in bbox)
            return {"south": s, "north": n, "west": w, "east": e}
        except (TypeError, ValueError):
            return None

    def _tag_address(self, tags: dict) -> str:
        parts = [tags.get("addr:housenumber"), tags.get("addr:street"),
                 tags.get("addr:suburb"), tags.get("addr:city")]
        return " ".join(p for p in parts if p).strip()

    @staticmethod
    def _haversine(lat1, lon1, lat2, lon2) -> float:
        """Great-circle distance in metres."""
        r = 6371000.0
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dp = math.radians(lat2 - lat1)
        dl = math.radians(lon2 - lon1)
        a = (math.sin(dp / 2) ** 2
             + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2)
        return 2 * r * math.asin(math.sqrt(a))
