"""Lightweight Home Assistant wall panel for tablets with outdated browsers.

Usage:
    python app.py --demo       Run with fake devices (no Home Assistant needed)
    python app.py --discover   Generate panel.yaml from your Home Assistant
    python app.py              Run the panel (creates panel.yaml on first start)

Connection settings, in order of precedence:
    HA_URL / HA_TOKEN          Environment variables or a .env file next to app.py
    SUPERVISOR_TOKEN           Provided automatically when running as a Home
                               Assistant app with homeassistant_api: true;
                               the Core API is then reached at http://supervisor/core
"""

import argparse
import math
import os
import sys
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
import yaml
from flask import Flask, jsonify, render_template, request
from waitress import serve

from quotes_de import quote_for

try:  # Optional: only needed when running outside Home Assistant
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = BASE_DIR / "panel.yaml"
SUPERVISOR_CORE_URL = "http://supervisor/core"
OPTIONS_PATH = Path("/data/options.json")  # App options, written by the Supervisor
CACHE_SECONDS = 1.0
# Changes on every start (update, new options): open tablets notice it and reload
BUILD_ID = str(int(time.time()))
FORECAST_SECONDS = 15 * 60
HEATER_OPEN_AT = 25  # thermostat setpoint at or above which the valve counts as open
FLIGHT_HOURS = 3  # how far back the flight tile lists aircraft
FLIGHT_SECONDS = 60  # logbook cache for the flight tile
FLIGHT_MAX = 4  # aircraft shown on the flight tile
FLIGHTRADAR_URL = "https://www.flightradar24.com/"
AIRING_HUMIDITY = 65  # % room humidity from which airing is suggested (as the Lüften automation)
AIRING_DRIER_BY = 1.0  # g/m³ the outside air must be drier than the room

WEATHER_ICONS = {
    "clear-night": "🌙", "cloudy": "☁️", "exceptional": "⚠️", "fog": "🌫️",
    "hail": "🌨️", "lightning": "🌩️", "lightning-rainy": "⛈️", "partlycloudy": "⛅",
    "pouring": "🌧️", "rainy": "🌦️", "snowy": "❄️", "snowy-rainy": "🌨️",
    "sunny": "☀️", "windy": "💨", "windy-variant": "💨",
}

# Per domain: action name -> (service domain, service, extra service data)
TOGGLE = {"toggle": ("homeassistant", "toggle", {})}
ACTIONS = {
    "light": {
        **TOGGLE,
        "down": ("light", "turn_on", {"brightness_step_pct": -15}),
        "up": ("light", "turn_on", {"brightness_step_pct": 15}),
    },
    "switch": TOGGLE,
    "fan": TOGGLE,
    "input_boolean": TOGGLE,
    "scene": {"run": ("scene", "turn_on", {})},
    "script": {"run": ("script", "turn_on", {})},
    "button": {"run": ("button", "press", {})},
    "media_player": {"toggle": ("media_player", "media_play_pause", {})},
    "cover": {
        "open": ("cover", "open_cover", {}),
        "stop": ("cover", "stop_cover", {}),
        "close": ("cover", "close_cover", {}),
    },
    # Temperature is computed from the current target, see perform_action()
    "climate": {
        "down": ("climate", "set_temperature", {}),
        "up": ("climate", "set_temperature", {}),
    },
    "input_number": {
        "down": ("input_number", "decrement", {}),
        "up": ("input_number", "increment", {}),
    },
}
READ_ONLY = {"sensor", "binary_sensor", "weather"}
ACTIVE_STATES = {"on", "open", "opening", "playing", "heat", "cool", "heat_cool", "auto"}

LABELS = {
    "de": {
        "states": {
            "on": "An", "off": "Aus", "open": "Offen", "closed": "Geschlossen",
            "opening": "Öffnet", "closing": "Schließt", "playing": "Spielt",
            "paused": "Pausiert", "idle": "Bereit", "unavailable": "Nicht erreichbar",
            "unknown": "Unbekannt", "heat": "Heizen", "cool": "Kühlen", "auto": "Auto",
        },
        "not_found": "Nicht gefunden", "run": "Starten", "now": "jetzt",
        "offline": "Keine Verbindung zu Home Assistant",
        "room": "Raum", "heating": "heizt", "reached": "erreicht", "target": "Ziel",
        "humidity": "Feuchte", "wind": "Wind", "sunrise": "Aufgang", "sunset": "Untergang",
        "today": "Heute", "rain": "Regen",
        "flights_now": "Gerade in der Nähe: {n}", "flights_none": "Keine Flugzeuge in den letzten 3 h",
        "flights_map": "Karte öffnen",
        "airing": "Lüften", "airing_outside_drier": "draußen trockener",
        "weekdays": ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"],
        "months": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
                   "August", "September", "Oktober", "November", "Dezember"],
        "weekdays_long": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag",
                          "Samstag", "Sonntag"],
        "conditions": {
            "clear-night": "Klar", "cloudy": "Bewölkt", "exceptional": "Unwetter",
            "fog": "Nebel", "hail": "Hagel", "lightning": "Gewitter",
            "lightning-rainy": "Gewitter, Regen", "partlycloudy": "Teils bewölkt",
            "pouring": "Starkregen", "rainy": "Regen", "snowy": "Schnee",
            "snowy-rainy": "Schneeregen", "sunny": "Sonnig", "windy": "Windig",
            "windy-variant": "Windig, bewölkt",
        },
    },
    "es": {
        "states": {
            "on": "Encendido", "off": "Apagado", "open": "Abierto", "closed": "Cerrado",
            "opening": "Abriendo", "closing": "Cerrando", "playing": "Reproduciendo",
            "paused": "En pausa", "idle": "Inactivo", "unavailable": "No disponible",
            "unknown": "Desconocido", "heat": "Calor", "cool": "Frío", "auto": "Auto",
        },
        "not_found": "No encontrado", "run": "Activar", "now": "ahora",
        "offline": "Sin conexión con Home Assistant",
        "room": "Sala", "heating": "calentando", "reached": "alcanzada", "target": "Meta",
        "humidity": "Humedad", "wind": "Viento", "sunrise": "Salida", "sunset": "Puesta",
        "today": "Hoy", "rain": "Lluvia",
        "flights_now": "Ahora cerca: {n}", "flights_none": "Ningún avión en las últimas 3 h",
        "flights_map": "Abrir mapa",
        "airing": "Ventilar", "airing_outside_drier": "afuera más seco",
        "weekdays": ["Lu", "Ma", "Mi", "Ju", "Vi", "Sá", "Do"],
        "months": ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
                   "agosto", "septiembre", "octubre", "noviembre", "diciembre"],
        "weekdays_long": ["lunes", "martes", "miércoles", "jueves", "viernes",
                          "sábado", "domingo"],
        "conditions": {
            "clear-night": "Despejado", "cloudy": "Nublado", "exceptional": "Temporal",
            "fog": "Niebla", "hail": "Granizo", "lightning": "Tormenta",
            "lightning-rainy": "Tormenta, lluvia", "partlycloudy": "Parcialmente nublado",
            "pouring": "Lluvia intensa", "rainy": "Lluvia", "snowy": "Nieve",
            "snowy-rainy": "Aguanieve", "sunny": "Soleado", "windy": "Ventoso",
            "windy-variant": "Ventoso, nublado",
        },
    },
}


class HomeAssistant:
    def __init__(self, url, token):
        self.url = url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}"}
        self._lock = threading.Lock()
        self._cache = {}
        self._cached_at = 0.0

    def states(self):
        with self._lock:
            if not self._cached_at or time.monotonic() - self._cached_at > CACHE_SECONDS:
                response = requests.get(
                    f"{self.url}/api/states", headers=self.headers, timeout=8
                )
                response.raise_for_status()
                self._cache = {item["entity_id"]: item for item in response.json()}
                self._cached_at = time.monotonic()
            return self._cache

    def call(self, domain, service, data):
        response = requests.post(
            f"{self.url}/api/services/{domain}/{service}",
            headers=self.headers, json=data, timeout=10,
        )
        response.raise_for_status()
        with self._lock:
            self._cached_at = 0.0

    def forecast(self, entity_id):
        """Daily forecast; weather entities no longer carry it as an attribute."""
        cached = self._forecasts.get(entity_id) if hasattr(self, "_forecasts") else None
        if cached and time.monotonic() - cached[0] < FORECAST_SECONDS:
            return cached[1]
        response = requests.post(
            f"{self.url}/api/services/weather/get_forecasts?return_response",
            headers=self.headers, json={"entity_id": entity_id, "type": "daily"}, timeout=10,
        )
        response.raise_for_status()
        result = response.json().get("service_response", {}).get(entity_id, {})
        forecast = result.get("forecast") or []
        if not hasattr(self, "_forecasts"):
            self._forecasts = {}
        self._forecasts[entity_id] = (time.monotonic(), forecast)
        return forecast

    def flights(self, entity_id):
        """Aircraft the flight automation wrote to the logbook (OpenSky only keeps a count)."""
        cached = getattr(self, "_flights", None)
        if cached and cached[0] == entity_id and time.monotonic() - cached[1] < FLIGHT_SECONDS:
            return cached[2]
        start = (datetime.now(timezone.utc) - timedelta(hours=FLIGHT_HOURS)).isoformat()
        response = requests.get(f"{self.url}/api/logbook/{start}", headers=self.headers,
                                params={"entity": entity_id}, timeout=10)
        response.raise_for_status()
        entries = response.json()
        self._flights = (entity_id, time.monotonic(), entries)
        return entries

    def time_zone(self):
        if not getattr(self, "_time_zone", None):
            response = requests.get(f"{self.url}/api/config", headers=self.headers, timeout=8)
            response.raise_for_status()
            self._time_zone = response.json().get("time_zone") or "UTC"
        return self._time_zone


class DemoHomeAssistant:
    """In-memory stand-in, handy for checking that the tablet renders the panel."""

    def __init__(self):
        def item(entity_id, state, name, **attributes):
            return {"entity_id": entity_id, "state": state,
                    "attributes": {"friendly_name": name, **attributes}}

        items = [
            item("light.living", "on", "Wohnzimmer", brightness=180),
            item("light.kitchen", "off", "Küche"),
            item("switch.coffee", "off", "Kaffeemaschine"),
            item("cover.blinds", "open", "Rollläden"),
            item("climate.home", "heat", "Heizung", temperature=21.0,
                 current_temperature=19.8, target_temp_step=0.5),
            item("input_number.target", "22.5", "Wunschtemperatur", min=5, max=30,
                 step=0.5, unit_of_measurement="°C"),
            item("sensor.outside", "7.4", "Draußen", unit_of_measurement="°C"),
            item("scene.movie", "unknown", "Filmabend"),
            item("weather.home", "partlycloudy", "Wetter", temperature=7.4, humidity=81,
                 wind_speed=11.2, wind_speed_unit="km/h", temperature_unit="°C"),
            item("sensor.opensky", "1", "OpenSky", unit_of_measurement="flights"),
            item("zone.home", "0", "Zuhause", latitude=52.52, longitude=13.40),
            item("sun.sun", "above_horizon", "Sonne",
                 next_rising="2026-12-31T07:16:00+00:00", next_setting="2026-12-30T15:35:00+00:00"),
        ]
        self._states = {entry["entity_id"]: entry for entry in items}

    def states(self):
        return self._states

    def forecast(self, entity_id):
        days = [("sunny", 8.1, 1.2, 0), ("rainy", 9.4, 4.0, 80), ("cloudy", 7.0, 3.1, 20),
                ("snowy", 2.3, -1.5, 60), ("partlycloudy", 5.6, 0.4, 10)]
        today = datetime.now(timezone.utc).replace(hour=11, minute=0, second=0, microsecond=0)
        return [{"datetime": (today + timedelta(days=i)).isoformat(),
                 "condition": c, "temperature": hi, "templow": lo,
                 "precipitation_probability": p} for i, (c, hi, lo, p) in enumerate(days)]

    def time_zone(self):
        return "Europe/Berlin"

    def flights(self, entity_id):
        now = datetime.now(timezone.utc)
        return [{"when": (now - timedelta(minutes=m)).isoformat(), "name": f"✈️ {c}",
                 "message": f"überfliegt das Haus in {a} m Höhe", "entity_id": entity_id}
                for m, c, a in ((95, "DHMIH", 1200), (48, "EWG9TN", 3810), (5, "DLH4KL", 10668))]

    def call(self, domain, service, data):
        entry = self._states[data["entity_id"]]
        attributes = entry["attributes"]
        if service == "toggle":
            entry["state"] = "off" if entry["state"] == "on" else "on"
        elif service in ("open_cover", "close_cover"):
            entry["state"] = "open" if service == "open_cover" else "closed"
        elif service == "set_temperature":
            attributes["temperature"] = data["temperature"]
        elif service in ("increment", "decrement"):
            step = attributes.get("step", 1) * (1 if service == "increment" else -1)
            value = float(entry["state"]) + step
            value = max(attributes.get("min", 0), min(attributes.get("max", 100), value))
            entry["state"] = str(value)
        elif "brightness_step_pct" in data:
            level = attributes.get("brightness") or 0
            level += data["brightness_step_pct"] * 2.55
            attributes["brightness"] = max(0, min(255, level))
            entry["state"] = "on" if attributes["brightness"] else "off"


DEMO_CONFIG = {
    "title": "Zuhause (Demo)",
    "language": "de",
    "sections": [
        {"name": "Licht und Steckdosen",
         "entities": ["light.living", "light.kitchen", "switch.coffee"]},
        {"name": "Klima und mehr",
         "entities": ["input_number.target", "climate.home", "sensor.outside",
                      "cover.blinds", "scene.movie"]},
        {"name": "Szenen", "width": 25, "entities": ["switch.coffee"]},
        {"name": "Flugzeuge", "width": 75,
         "entities": [{"id": "sensor.opensky", "name": "OpenSky · 10 km", "type": "flights"}]},
    ],
}


def domain_of(entity_id):
    return entity_id.split(".", 1)[0]


def format_number(value):
    """Show 22.0 as 22 and 22.5 as 22,5 (German/Spanish decimal comma)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    text = f"{number:.1f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def normalize(config):
    """Accept entities as plain ids or as {id: ..., name: ...} mappings."""
    sections = []
    for section in config.get("sections") or []:
        entities = []
        for entry in section.get("entities") or []:
            entry = {"id": entry} if isinstance(entry, str) else entry
            domain = domain_of(entry["id"])
            if domain not in ACTIONS and domain not in READ_ONLY:
                sys.exit(f"Unsupported domain in panel.yaml: {entry['id']}")
            entities.append(
                {"id": entry["id"], "name": entry.get("name"), "domain": domain,
                 # Optional room thermometer and thermostat for a target-temperature tile
                 "sensor": entry.get("sensor"), "heater": entry.get("heater"),
                 # Optional humidity sensor: shown next to a temperature, used for airing
                 "humidity": entry.get("humidity"),
                 # type: flights -> aircraft list from the logbook, opens Flightradar24
                 "type": "flights" if entry.get("type") == "flights" else None}
            )
        width = section.get("width", 100)
        width = width if width in (25, 50, 75, 100) else 100
        airing = section.get("airing")
        airing = airing if isinstance(airing, dict) else None
        if airing:
            airing = {"threshold": float(airing.get("threshold", AIRING_HUMIDITY)),
                      "outside_temperature": airing.get("outside_temperature"),
                      "outside_humidity": airing.get("outside_humidity")}
        sections.append({"name": section.get("name", ""), "entities": entities,
                         # quote: true -> the daily quote instead of tiles
                         "quote": bool(section.get("quote")),
                         # airing: {...} -> a hint tile after the section's rooms
                         "airing": airing,
                         # Share of the page width; narrower sections sit side by side.
                         # Cells keep the size of a full-width row's tiles.
                         "width": width, "cell": round(2500 / width, 2)})
    language = config.get("language", "de")
    if language not in LABELS:
        language = "de"
    weather = config.get("weather")
    if weather and domain_of(weather) != "weather":
        sys.exit(f"weather: must be a weather entity, not {weather}")
    dim = config.get("dim") or {}
    def clock(value, default):
        text = str(value or default)
        try:
            hours, minutes = (int(part) for part in text.split(":"))
            return hours * 60 + minutes if 0 <= hours < 24 and 0 <= minutes < 60 else None
        except ValueError:
            return None
    def share(value, default):
        return min(1.0, max(0.0, float(value))) if _is_number(value) else default
    dim_settings = {
        # Seconds without a touch before the panel dims; 0 switches dimming off
        "after": max(0, int(float(dim.get("after", 120)))) if _is_number(dim.get("after", 120)) else 120,
        "level": share(dim.get("level"), 0.6),            # how much darker by day
        "night_level": share(dim.get("night_level"), 0.85),  # how much darker at night
        "night_start": clock(dim.get("night_start"), "22:00"),  # minutes after midnight
        "night_end": clock(dim.get("night_end"), "06:30"),
    }
    # Personal messages for chosen days (MM-DD) instead of the daily quote.
    # They live only in the panel's own options, never in this repository.
    special_days = {}
    for item in config.get("special_days") or []:
        if isinstance(item, dict) and str(item.get("date", "")).count("-") == 1 and item.get("text"):
            special_days[str(item["date"]).strip()] = {"text": str(item["text"]),
                                                       "author": str(item.get("author", "")),
                                                       "special": True}
    return {"title": config.get("title", "Home"), "language": language, "dim": dim_settings,
            "special_days": special_days,
            "labels": LABELS[language], "sections": sections,
            "weather": weather, "forecast_days": int(config.get("forecast_days", 5))}


def describe(entity, raw, labels, states=None):
    """Reduce a Home Assistant state to what the tablet has to display."""
    if raw is None:
        return {"name": entity["name"] or entity["id"], "text": labels["not_found"],
                "on": False, "available": False}
    result = _describe(entity, raw, labels)
    humidity = (states or {}).get(entity.get("humidity") or "")
    if entity["domain"] == "sensor" and _is_number(raw["state"]) and entity.get("humidity"):
        # Large value, small unit; humidity after a dash
        result["parts"] = {"value": format_number(raw["state"]),
                           "unit": raw["attributes"].get("unit_of_measurement") or "",
                           "humidity": str(round(float(humidity["state"])))
                           if humidity is not None and _is_number(humidity["state"]) else ""}
    room = (states or {}).get(entity.get("sensor") or "")
    if entity["domain"] == "climate" and entity.get("sensor") and result["available"] \
            and _is_number(raw["attributes"].get("temperature")):
        # The room sensor is shown below; the thermostat's own reading would confuse
        result["text"] = f"{format_number(raw['attributes']['temperature'])} °C"
        # A thermostat is always "on"; the tile is coloured only while it heats
        result["on"] = False
    if room is not None and _is_number(room["state"]) and result["available"]:
        target = raw["attributes"].get("temperature") if entity["domain"] == "climate" \
            else raw["state"]
        current = float(room["state"])
        result["sub"] = f"{labels['room']} {format_number(current)} °C"
        heater = (states or {}).get(entity.get("heater") or "")
        if heater is not None and _is_number(heater["attributes"].get("temperature")):
            # The heating automation opens the valve by setting the thermostat high
            heating = float(heater["attributes"]["temperature"]) >= HEATER_OPEN_AT
        elif _is_number(target):
            # Fallback: same lower band as the heating automation
            heating = current < float(target) - 0.5
        else:
            heating = None
        if heating is not None:
            result["heat"] = heating
            result["sub"] += f" · {labels['heating'] if heating else labels['reached']}"
    return result


def _describe(entity, raw, labels):
    state, attributes, domain = raw["state"], raw["attributes"], entity["domain"]
    text = labels["states"].get(state, state)
    if domain == "climate" and state != "unavailable":
        target, current = attributes.get("temperature"), attributes.get("current_temperature")
        text = f"{format_number(target)}°" if target is not None else text
        if current is not None:
            text += f" ({labels['now']} {format_number(current)}°)"
    elif domain == "light" and state == "on" and attributes.get("brightness") is not None:
        text = f"{round(attributes['brightness'] / 2.55)} %"
    elif domain in ("sensor", "input_number") and state not in ("unavailable", "unknown"):
        unit = attributes.get("unit_of_measurement")
        text = format_number(state) if domain == "input_number" else text
        if domain == "sensor":
            text = format_number(state) if _is_number(state) else text
        if unit:
            text = f"{text} {unit}"
    elif domain in ("scene", "script", "button") and state != "unavailable":
        text = labels["run"]
    return {
        "name": entity["name"] or attributes.get("friendly_name") or entity["id"],
        "text": text,
        "on": state in ACTIVE_STATES,
        "available": state != "unavailable",
    }


def describe_flights(ha, entity, raw, labels, states):
    """Count from the OpenSky sensor, recent aircraft from the logbook."""
    result = describe(entity, raw, labels)
    if not result["available"]:
        return result
    count = int(float(raw["state"])) if _is_number(raw["state"]) else 0
    try:
        zone = ZoneInfo(ha.time_zone())
    except Exception:
        zone = timezone.utc
    try:
        entries = ha.flights(entity["id"])
    except Exception as error:  # the tile still shows the count
        print(f"Flight list unavailable: {type(error).__name__}", flush=True)
        entries = []
    seen, flights = set(), []
    for entry in reversed(entries):  # newest first
        callsign = (entry.get("name") or "").replace("✈️", "").strip().upper()
        if not callsign or not callsign.isalnum() or callsign in seen:
            continue
        seen.add(callsign)
        moment = _local_time(entry.get("when"), zone)
        height = ""
        words = (entry.get("message") or "").split()
        if "m" in words:
            value = words[words.index("m") - 1]
            if _is_number(value):
                height = f"{int(float(value)):,} m".replace(",", ".")
        flights.append({"callsign": callsign, "time": moment.strftime("%H:%M") if moment else "",
                        "height": height, "url": FLIGHTRADAR_URL + callsign})
        if len(flights) >= FLIGHT_MAX:
            break
    home = (states or {}).get("zone.home", {}).get("attributes", {})
    map_url = FLIGHTRADAR_URL
    if _is_number(home.get("latitude")) and _is_number(home.get("longitude")):
        map_url += f"{float(home['latitude']):.2f},{float(home['longitude']):.2f}/11"
    result.update({"text": labels["flights_now"].format(n=count), "on": count > 0,
                   "sub": "" if flights else labels["flights_none"],
                   "flights": flights, "map": map_url})
    return result


def absolute_humidity(temperature, relative):
    """Water vapour in g/m³ (Magnus formula), to compare inside and outside air."""
    vapour = relative / 100 * 6.112 * math.exp(17.62 * temperature / (243.12 + temperature))
    return 216.7 * vapour / (273.15 + temperature)


def airing_advice(section, states, labels):
    """Rooms that are humid while the outside air is drier: worth opening a window."""
    settings, rooms = section["airing"], []
    outside_t = states.get(settings["outside_temperature"] or "")
    outside_h = states.get(settings["outside_humidity"] or "")
    outside = None
    if outside_t and outside_h and _is_number(outside_t["state"]) and _is_number(outside_h["state"]):
        outside = absolute_humidity(float(outside_t["state"]), float(outside_h["state"]))
    for entity in section["entities"]:
        temperature = states.get(entity.get("sensor") or "")
        humidity = states.get(entity.get("humidity") or "")
        if not (temperature and humidity and _is_number(temperature["state"])
                and _is_number(humidity["state"])):
            continue
        relative = float(humidity["state"])
        if relative < settings["threshold"]:
            continue
        inside = absolute_humidity(float(temperature["state"]), relative)
        if outside is not None and outside > inside - AIRING_DRIER_BY:
            continue  # opening the window would not dry the room
        name = (entity["name"] or entity["id"]).replace("🐉", "").strip()
        rooms.append(f"{name}\u00a0{round(relative)}\u00a0%")
    if not rooms:
        return {"show": False}
    return {"show": True, "title": labels["airing"], "rooms": " · ".join(rooms),
            "note": labels["airing_outside_drier"] if outside is not None else ""}


def _is_number(value):
    try:
        float(value)
        return True
    except (TypeError, ValueError):
        return False


def _local_time(iso_text, zone):
    try:
        return datetime.fromisoformat(iso_text).astimezone(zone)
    except (TypeError, ValueError):
        return None


def header_info(ha, states, config):
    """Date, current weather, sun times and the daily forecast for the top strip."""
    labels = config["labels"]
    try:
        zone = ZoneInfo(ha.time_zone())
    except Exception:  # unknown zone or Home Assistant unreachable
        zone = timezone.utc
    now = datetime.now(zone)
    info = {"date": f"{labels['weekdays_long'][now.weekday()]}, {now.day}. "
                    f"{labels['months'][now.month - 1]}"
            if config["language"] == "de" else
            f"{labels['weekdays_long'][now.weekday()]} {now.day} de "
            f"{labels['months'][now.month - 1]}"}
    sun = states.get("sun.sun")
    if sun:
        for key, attribute in (("sunrise", "next_rising"), ("sunset", "next_setting")):
            moment = _local_time(sun["attributes"].get(attribute), zone)
            if moment:
                info[key] = moment.strftime("%H:%M")
    weather_id = config.get("weather")
    weather = states.get(weather_id) if weather_id else None
    if not weather:
        return info
    attributes = weather["attributes"]
    unit = attributes.get("temperature_unit", "°C")
    info["weather"] = {
        "icon": WEATHER_ICONS.get(weather["state"], ""),
        "condition": labels["conditions"].get(weather["state"], weather["state"]),
        "temperature": f"{format_number(attributes.get('temperature'))} {unit}",
        "details": " · ".join(part for part in (
            f"{labels['humidity']} {round(attributes['humidity'])} %"
            if _is_number(attributes.get("humidity")) else "",
            f"{labels['wind']} {round(attributes['wind_speed'])} "
            f"{attributes.get('wind_speed_unit', 'km/h')}"
            if _is_number(attributes.get("wind_speed")) else "",
        ) if part),
    }
    try:
        forecast = ha.forecast(weather_id)
    except Exception as error:  # the strip still shows current weather
        print(f"Forecast unavailable: {type(error).__name__}", flush=True)
        forecast = []
    days = []
    for entry in forecast[: config["forecast_days"]]:
        moment = _local_time(entry.get("datetime"), zone)
        if moment is None:
            continue
        rain = entry.get("precipitation_probability")
        days.append({
            "day": labels["today"] if moment.date() == now.date()
            else labels["weekdays"][moment.weekday()],
            "icon": WEATHER_ICONS.get(entry.get("condition"), ""),
            "high": f"{round(entry['temperature'])}°" if _is_number(entry.get("temperature")) else "",
            "low": f"{round(entry['templow'])}°" if _is_number(entry.get("templow")) else "",
            "rain": f"{round(rain)} %" if _is_number(rain) else "",
        })
    info["forecast"] = days
    return info


# Cloud thermostats (Tuya) confirm a new setpoint only after several seconds.
# Until then the panel keeps the value it asked for, so repeated taps count up
# from it and the tile shows it at once.
PENDING_SECONDS = 45
_pending = {}
_pending_lock = threading.Lock()


def pending_target(entity_id, reported):
    """The setpoint just requested, while the thermostat has not reported it yet."""
    with _pending_lock:
        item = _pending.get(entity_id)
        if not item:
            return None
        target, since = item
        if time.monotonic() - since > PENDING_SECONDS or \
                (_is_number(reported) and abs(float(reported) - target) < 0.01):
            del _pending[entity_id]
            return None
        return target


def perform_action(ha, entity_id, action):
    domain, service, extra = ACTIONS[domain_of(entity_id)][action]
    data = {"entity_id": entity_id, **extra}
    if service == "set_temperature":
        attributes = ha.states()[entity_id]["attributes"]
        if attributes.get("temperature") is None:
            raise ValueError("Climate entity has no target temperature")
        step = attributes.get("target_temp_step") or 0.5
        base = pending_target(entity_id, attributes["temperature"])
        base = attributes["temperature"] if base is None else base
        target = base + (step if action == "up" else -step)
        target = max(attributes.get("min_temp", 5), min(attributes.get("max_temp", 30), target))
        data["temperature"] = round(target, 2)
        with _pending_lock:
            _pending[entity_id] = (data["temperature"], time.monotonic())
    ha.call(domain, service, data)


def create_app(ha, config):
    app = Flask(__name__)
    config = normalize(config)
    labels = config["labels"]
    entities = {e["id"]: e for s in config["sections"] for e in s["entities"]}

    def snapshot():
        states = ha.states()
        result = {eid: describe_flights(ha, entity, states.get(eid), labels, states)
                  if entity["type"] == "flights" and states.get(eid) is not None
                  else describe(entity, states.get(eid), labels, states)
                  for eid, entity in entities.items()}
        for eid, entity in entities.items():
            raw = states.get(eid)
            if entity["domain"] == "climate" and raw is not None:
                target = pending_target(eid, raw["attributes"].get("temperature"))
                if target is not None:
                    # Show the requested value (and judge heating by it) until confirmed
                    shown = dict(raw, attributes=dict(raw["attributes"], temperature=target))
                    result[eid] = describe(entity, shown, labels, states)
        result["_header"] = header_info(ha, states, config)
        result["_build"] = BUILD_ID
        for index, section in enumerate(config["sections"]):
            if section["airing"]:
                result[f"_airing_{index}"] = airing_advice(section, states, labels)
        if any(section["quote"] for section in config["sections"]):
            try:
                zone = ZoneInfo(ha.time_zone())
            except Exception:
                zone = timezone.utc
            today = datetime.now(zone).date()
            result["_quote"] = config["special_days"].get(today.strftime("%m-%d")) or quote_for(today)
        return result

    @app.after_request
    def disable_cache(response):
        # Old iOS versions cache XHR responses aggressively
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(requests.RequestException)
    def home_assistant_error(error):
        app.logger.error("Home Assistant request failed: %s", type(error).__name__)
        return jsonify(error="home_assistant_unreachable"), 502

    @app.get("/")
    def index():
        return render_template("index.html", config=config, build=BUILD_ID)

    @app.get("/api/state")
    def state():
        return jsonify(snapshot())

    @app.post("/api/action")
    def action():
        # A custom header forces a CORS preflight, so other websites cannot post here
        if request.headers.get("X-Panel") != "1":
            return jsonify(error="forbidden"), 403
        body = request.get_json(silent=True)
        body = body if isinstance(body, dict) else {}
        entity_id, name = body.get("entity"), body.get("action")
        # Only entities listed in panel.yaml can be controlled
        if not isinstance(entity_id, str) or entity_id not in entities:
            return jsonify(error="unknown_entity"), 404
        if not isinstance(name, str) or name not in ACTIONS.get(domain_of(entity_id), {}):
            return jsonify(error="unknown_action"), 400
        try:
            perform_action(ha, entity_id, name)
        except (KeyError, ValueError):
            return jsonify(error="action_not_possible"), 409
        return jsonify(snapshot())

    return app


def build_default_config(states):
    """Propose a panel from what Home Assistant has; the user trims it afterwards."""

    def name_of(eid):
        name = states[eid]["attributes"].get("friendly_name", eid)
        # Shorten "Wunschtemperatur Wohnzimmer", "Wohnzimmer Temperatura", ...
        for word in ("Wunschtemperatur", "Temperatura", "Temperature", "Temperatur", " Temp"):
            name = name.replace(word, "")
        return " ".join(name.split()) or eid

    def pick(predicate):
        return [{"id": eid, "name": name_of(eid)}
                for eid in sorted(states) if predicate(eid, states[eid])]

    def measures(item, device_class):
        return item["attributes"].get("device_class") == device_class

    sections = []
    # Room target temperatures (helpers driving the heating) beat raw thermostats,
    # whose own setpoint may be moved by automations.
    targets = pick(lambda eid, item: domain_of(eid) == "input_number"
                   and item["attributes"].get("unit_of_measurement") == "°C")
    room_targets = [t for t in targets if "wunsch" in t["id"] or "target" in t["id"]]
    targets = room_targets or targets
    climates = pick(lambda eid, item: domain_of(eid) == "climate")
    if targets:
        sections.append({"name": "Heizung – Wunschtemperatur", "entities": targets})
    elif climates:
        sections.append({"name": "Heizung", "entities": climates})
    temperatures = pick(lambda eid, item: domain_of(eid) == "sensor"
                        and measures(item, "temperature")
                        and not eid.startswith("sensor.system_monitor"))
    if temperatures:
        sections.append({"name": "Temperaturen", "entities": temperatures})
    titles = {
        "light": "Licht", "switch": "Schalter", "cover": "Rollläden",
        "scene": "Szenen", "script": "Skripte", "media_player": "Medien", "fan": "Ventilatoren",
    }
    for domain, title in titles.items():
        found = pick(lambda eid, item, d=domain: domain_of(eid) == d)
        if domain == "switch":
            # Leave out configuration switches (child lock, AdGuard internals, ...)
            found = [e for e in found if not any(
                word in e["id"] for word in ("bloqueo", "child_lock", "adguard"))]
        if found:
            sections.append({"name": title, "entities": found})
    return {"title": "Zuhause", "language": "de", "sections": sections}


def write_config(path, config):
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "# Wall panel configuration. Remove what you do not want on the wall,\n"
        "# reorder sections, rename entries (name: ...). language: de or es.\n"
        "# Restart the app after editing.\n"
    )
    path.write_text(
        header + yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def wait_for_states(ha, attempts=30, delay=10):
    """Home Assistant may still be starting when the app comes up."""
    for attempt in range(1, attempts + 1):
        try:
            return ha.states()
        except requests.RequestException as error:
            print(f"Home Assistant not reachable yet ({type(error).__name__}), "
                  f"retry {attempt}/{attempts}", flush=True)
            time.sleep(delay)
    sys.exit("Home Assistant could not be reached.")


def config_from_options():
    """The app's options may carry the whole panel as YAML (option panel_yaml).

    When set, it takes precedence over panel.yaml, so the panel can be edited
    from the app's Configuration tab without touching files.
    """
    try:
        options = json.loads(OPTIONS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    text = (options.get("panel_yaml") or "").strip()
    if not text:
        return None
    config = yaml.safe_load(text)
    if not isinstance(config, dict):
        sys.exit("Option panel_yaml must be a YAML mapping (title, sections, ...).")
    print("Using the panel from the app option panel_yaml.", flush=True)
    return config


def connection_settings():
    if load_dotenv is not None:
        load_dotenv(BASE_DIR / ".env")
    url, token = os.getenv("HA_URL"), os.getenv("HA_TOKEN")
    if url and token:
        return url, token
    supervisor_token = os.getenv("SUPERVISOR_TOKEN")
    if supervisor_token:
        return SUPERVISOR_CORE_URL, supervisor_token
    sys.exit("Set HA_URL and HA_TOKEN in .env, or run as a Home Assistant app.")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--discover", action="store_true")
    parser.add_argument("--config", default=os.getenv("PANEL_CONFIG") or str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8099)
    args = parser.parse_args()
    config_path = Path(args.config)

    if args.demo:
        ha, config = DemoHomeAssistant(), DEMO_CONFIG
    else:
        ha = HomeAssistant(*connection_settings())
        if args.discover:
            if config_path.exists():
                sys.exit(f"{config_path} already exists; rename or delete it first.")
            write_config(config_path, build_default_config(wait_for_states(ha)))
            print(f"Wrote {config_path}. Remove what you do not want on the panel.")
            return
        config = config_from_options()
        if config is None:
            if not config_path.exists():
                write_config(config_path, build_default_config(wait_for_states(ha)))
                print(f"First start: wrote {config_path} from your Home Assistant.", flush=True)
            config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}

    print(f"Panel running on port {args.port}", flush=True)
    serve(create_app(ha, config), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
