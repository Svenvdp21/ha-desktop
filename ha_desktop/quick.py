"""Snelbediening: apparaten bedienen en sensoren aflezen vanuit het systeemvak.

De indeling (config.quick_layout) bestaat uit secties met tegels, zoals een
HA-dashboard:
  [{"name": "Woonkamer", "icon": "mdi:sofa",
    "entities": [{"entity_id": "light.stalamp", "name": "Stalamp", "icon": "mdi:floor-lamp"}]}]
"name" en "icon" van een tegel zijn optioneel; standaard komen ze uit Home Assistant.

QuickClient houdt via subscribe_entities live de status bij en roept acties aan
(light.turn_on enz.) over dezelfde websocket. Het paneel met tegels staat in panel.py.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from PySide6.QtCore import QDateTime, QLocale, QObject, Qt, Signal

from ha_desktop.config import Config
from ha_desktop.hasocket import HaSocket
from ha_desktop.i18n import N_, _, language

# Aan/uit-schakelbaar, wat je alleen kunt starten, wat eigen acties heeft en wat je alleen
# kunt aflezen. Ook de volgorde binnen een sectie.
TOGGLE_DOMAINS = ("light", "switch", "fan", "input_boolean")
RUN_DOMAINS = ("scene", "script")
READ_DOMAINS = ("binary_sensor", "sensor")
# "Indelen per ruimte" neemt alleen deze mee: met alle sensoren erbij wordt het paneel onleesbaar.
AREA_DOMAINS = TOGGLE_DOMAINS + RUN_DOMAINS
DOMAINS = AREA_DOMAINS + ("cover", "climate", "media_player") + READ_DOMAINS

MAX_COLUMNS = 4
DEFAULT_COLUMNS = 2
TILE_SIZES = ("compact", "normal", "large")
DEFAULT_SIZE = "normal"

# supported_features van Home Assistant.
COVER_OPEN, COVER_CLOSE, COVER_SET_POSITION, COVER_STOP = 1, 2, 4, 8
CLIMATE_TEMPERATURE, CLIMATE_TURN_OFF, CLIMATE_TURN_ON = 1, 128, 256
MEDIA_PAUSE, MEDIA_VOLUME, MEDIA_TURN_ON, MEDIA_TURN_OFF, MEDIA_STOP, MEDIA_PLAY = 1, 4, 128, 256, 4096, 16384

# Standaardiconen van Home Assistant: (aan, uit).
DEFAULT_ICONS = {
    "light": ("mdi:lightbulb", "mdi:lightbulb-off"),
    "outlet": ("mdi:power-plug", "mdi:power-plug-off"),
    "switch": ("mdi:toggle-switch-variant", "mdi:toggle-switch-variant-off"),
    "fan": ("mdi:fan", "mdi:fan-off"),
    "input_boolean": ("mdi:check-circle-outline", "mdi:close-circle-outline"),
    "scene": ("mdi:palette", "mdi:palette"),
    "script": ("mdi:script-text-play", "mdi:script-text"),
    "cover": ("mdi:window-shutter-open", "mdi:window-shutter"),
    "garage": ("mdi:garage-open", "mdi:garage"),
    "climate": ("mdi:thermostat", "mdi:thermostat"),
    "media_player": ("mdi:cast-connected", "mdi:cast"),
    "binary_sensor": ("mdi:checkbox-marked-circle", "mdi:radiobox-blank"),
    "door": ("mdi:door-open", "mdi:door-closed"),
    "window": ("mdi:window-open", "mdi:window-closed"),
    "motion": ("mdi:motion-sensor", "mdi:motion-sensor-off"),
    "sensor": ("mdi:eye", "mdi:eye"),
    "temperature": ("mdi:thermometer", "mdi:thermometer"),
    "humidity": ("mdi:water-percent", "mdi:water-percent"),
    "power": ("mdi:flash", "mdi:flash"),
    "energy": ("mdi:lightning-bolt", "mdi:lightning-bolt"),
    "battery": ("mdi:battery", "mdi:battery"),
}
# Apparaatklassen met een eigen icoon, per soort.
CLASS_ICONS = {
    "switch": ("outlet",),
    "cover": ("garage",),
    "binary_sensor": ("door", "window", "motion"),
    "sensor": ("temperature", "humidity", "power", "energy", "battery"),
}
# Binaire sensoren waarvan "aan" iets anders betekent dan aan: (aan, uit). Bij een slot is dat van slot!
CLASS_STATES = {
    "lock": (N_("Unlocked"), N_("Locked")),
    "safety": (N_("Unsafe"), N_("Safe")),
    "battery": (N_("Low"), N_("Normal")),
    "connectivity": (N_("Connected"), N_("Disconnected")),
    "plug": (N_("Plugged in"), N_("Unplugged")),
}
# Binaire sensoren waarvan "aan" open betekent, of dat er iets waargenomen is.
OPEN_CLASSES = ("door", "window", "garage_door", "opening")
DETECT_CLASSES = ("motion", "occupancy", "presence", "moisture", "smoke", "gas", "carbon_monoxide",
                  "sound", "vibration", "problem", "tamper")
# Kleuren van actieve tegels in het standaardthema van Home Assistant.
AMBER, CYAN, BLUE = "#ffc107", "#00bcd4", "#03a9f4"
PURPLE, ORANGE, GREEN = "#926bc7", "#ff8100", "#4caf50"
# Status, in beide talen gelijk; _("Open") is de knop "Openen".
OPEN = "Open"


def clean_columns(value: object) -> int:
    return value if type(value) is int and 1 <= value <= MAX_COLUMNS else DEFAULT_COLUMNS


def clean_size(value: object) -> str:
    return value if isinstance(value, str) and value in TILE_SIZES else DEFAULT_SIZE


def domain(entity_id: str) -> str:
    return entity_id.split(".", 1)[0]


def entity_name(entity_id: str, state: dict | None) -> str:
    return str(((state or {}).get("attributes") or {}).get("friendly_name") or entity_id)


def is_on(state: dict | None) -> bool:
    return bool(state) and state.get("state") == "on"


def _attrs(state: dict | None) -> dict:
    return (state or {}).get("attributes") or {}


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def supports(state: dict | None, feature: int) -> bool:
    features = _attrs(state).get("supported_features")
    return isinstance(features, int) and bool(features & feature)


def is_active(entity_id: str, state: dict | None) -> bool:
    """Krijgt de tegel kleur? Aan, open, verwarmt/koelt of een speler die aanstaat."""
    value = (state or {}).get("state")
    if value in (None, "unknown", "unavailable"):
        return False
    dom = domain(entity_id)
    if dom == "cover":
        return value != "closed"
    if dom in ("climate", "media_player"):
        return value not in ("off", "standby")
    return dom != "sensor" and value == "on"


def available(state: dict | None) -> bool:
    # Scènes staan op "unknown" tot ze een keer gestart zijn; die zijn wel bruikbaar.
    return bool(state) and state.get("state") != "unavailable"


def brightness_pct(entity_id: str, state: dict | None) -> int | None:
    """Helderheid 0-100 van een dimbare lamp (0 = uit), of None als hij niet dimbaar is."""
    if domain(entity_id) != "light" or not state:
        return None
    attrs = state.get("attributes") or {}
    modes = attrs.get("supported_color_modes") or []
    if not modes or set(modes) <= {"onoff"}:
        return None
    if state.get("state") != "on":
        return 0
    value = attrs.get("brightness")
    return round(value * 100 / 255) if isinstance(value, (int, float)) else 100


@dataclass(frozen=True)
class Slider:
    """Wat je instelt door opzij te slepen: helderheid, positie, volume of temperatuur."""

    value: float
    minimum: float = 0
    maximum: float = 100
    step: float = 1
    key_step: float = 10  # per druk op een pijltjestoets

    def snap(self, value: float) -> float:
        value = round(round(value / self.step) * self.step, 2)
        return max(self.minimum, min(self.maximum, value))

    def at(self, fraction: float) -> float:
        return self.snap(self.minimum + fraction * (self.maximum - self.minimum))

    def fraction(self, value: float) -> float:
        return max(0.0, min(1.0, (value - self.minimum) / (self.maximum - self.minimum)))


def slider(entity_id: str, state: dict | None) -> Slider | None:
    """Het schuifje van een tegel, of None als er niets in te stellen valt."""
    dom, attrs = domain(entity_id), _attrs(state)
    if not available(state):
        return None
    if dom == "light":
        pct = brightness_pct(entity_id, state)
        return None if pct is None else Slider(pct)
    if dom == "cover":
        position = attrs.get("current_position")
        return Slider(position) if supports(state, COVER_SET_POSITION) and _number(position) else None
    if dom == "media_player":
        volume = attrs.get("volume_level")
        return Slider(round(volume * 100)) if supports(state, MEDIA_VOLUME) and _number(volume) else None
    if dom == "climate" and is_active(entity_id, state) and supports(state, CLIMATE_TEMPERATURE):
        value, low, high = (attrs.get(key) for key in ("temperature", "min_temp", "max_temp"))
        if _number(value) and _number(low) and _number(high) and low < high:
            step = attrs.get("target_temp_step")
            step = step if _number(step) and step > 0 else 0.5
            return Slider(value, low, high, step, step)
    return None


def _hvac_mode(entity_id: str, state: dict | None) -> str:
    """Stand om naar te schakelen bij een thermostaat zonder aan/uit-acties, of ""."""
    modes = _attrs(state).get("hvac_modes") or []
    wanted = ("off",) if is_active(entity_id, state) else ("heat_cool", "heat", "cool", "auto")
    return next((mode for mode in wanted if mode in modes), "")


def click_service(entity_id: str, state: dict | None) -> str | None:
    """De actie bij een klik, of None als de tegel alleen iets toont.

    Net als de HA-frontend een gerichte actie naar de getoonde status, geen toggle: een
    tweede klik voordat HA de nieuwe status meldt, zet een lamp dan niet meteen weer terug.
    """
    dom, value = domain(entity_id), (state or {}).get("state")
    if dom in RUN_DOMAINS:
        return "turn_on"
    if dom in TOGGLE_DOMAINS:
        return "turn_off" if is_on(state) else "turn_on"
    if dom == "cover":
        if value in ("opening", "closing") and supports(state, COVER_STOP):
            return "stop_cover"
        close = value in ("open", "opening")
        return ("close_cover" if close else "open_cover") if supports(
            state, COVER_CLOSE if close else COVER_OPEN) else None
    if dom == "climate":
        on = is_active(entity_id, state)
        if supports(state, CLIMATE_TURN_OFF if on else CLIMATE_TURN_ON):
            return "turn_off" if on else "turn_on"
        return "set_hvac_mode" if _hvac_mode(entity_id, state) else None
    if dom == "media_player":
        if not is_active(entity_id, state):
            options = [(MEDIA_TURN_ON, "turn_on"), (MEDIA_PLAY, "media_play")]
        elif value in ("playing", "buffering"):
            options = [(MEDIA_PAUSE, "media_pause"), (MEDIA_STOP, "media_stop"), (MEDIA_TURN_OFF, "turn_off")]
        else:
            options = [(MEDIA_PLAY, "media_play"), (MEDIA_TURN_OFF, "turn_off")]
        return next((service for feature, service in options if supports(state, feature)), None)
    return None


def entity_icon(entity_id: str, state: dict | None, override: str = "") -> str:
    """Icoon van een tegel: zelf gekozen, anders dat uit HA, anders de standaard."""
    attrs = _attrs(state)
    if override:
        return override
    if str(attrs.get("icon", "")).startswith("mdi:"):
        return attrs["icon"]
    dom, device_class = domain(entity_id), attrs.get("device_class")
    key = device_class if device_class in CLASS_ICONS.get(dom, ()) else dom
    on_icon, off_icon = DEFAULT_ICONS.get(key, ("mdi:help-circle-outline",) * 2)
    return on_icon if is_active(entity_id, state) else off_icon


def tile_color(entity_id: str, state: dict | None) -> str:
    """Kleur van het icoon; "" als de tegel uit staat."""
    dom = domain(entity_id)
    if dom in RUN_DOMAINS:
        return BLUE
    if not is_active(entity_id, state):
        return ""
    if dom == "climate":
        return {"heat": ORANGE, "cool": BLUE}.get(state["state"], GREEN)
    rgb = _attrs(state).get("rgb_color")
    if dom == "light" and isinstance(rgb, list) and len(rgb) == 3:
        return "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, int(c))) for c in rgb))
    return {"fan": CYAN, "cover": PURPLE, "media_player": BLUE}.get(dom, AMBER)


def number_text(value: object) -> str:
    """Een getal met hooguit twee decimalen, in het Nederlands met een komma; andere tekst blijft gelijk."""
    text = str(value)
    whole, dot, decimals = text.partition(".")
    if not dot or not decimals.isdigit() or not whole.lstrip("-").isdigit():
        return text
    if len(decimals) > 2:
        text = f"{float(text):.2f}".rstrip("0").rstrip(".")
    return text.replace(".", ",") if language() == "nl" else text


def _sensor_text(state: dict) -> str:
    attrs, value = _attrs(state), str(state.get("state"))
    if attrs.get("device_class") == "timestamp":
        moment = QDateTime.fromString(value, Qt.DateFormat.ISODate)
        if moment.isValid():
            return QLocale().toString(moment.toLocalTime(), QLocale.FormatType.ShortFormat)
    unit = str(attrs.get("unit_of_measurement") or "")
    if not unit and not attrs.get("state_class"):
        return value  # geen getal maar tekst, bijvoorbeeld een versienummer
    return number_text(value) + (unit if unit in ("%", "") else f" {unit}")


def _target_text(entity_id: str, state: dict | None) -> str:
    """Ingestelde temperatuur van een thermostaat, ook als dat een bereik is."""
    level, attrs = slider(entity_id, state), _attrs(state)
    if level:
        return level_text(entity_id, level.value)
    low, high = attrs.get("target_temp_low"), attrs.get("target_temp_high")
    if is_active(entity_id, state) and _number(low) and _number(high):
        return f"{number_text(low)}–{number_text(high)}°"
    return ""


def level_text(entity_id: str, value: float) -> str:
    """Tekst bij een stand van het schuifje, ook tijdens het slepen."""
    dom = domain(entity_id)
    if dom == "climate":
        return f"{number_text(value)}°"
    if dom == "media_player":
        return _("Volume {pct}%").format(pct=value)
    on, off = (OPEN, _("Closed")) if dom == "cover" else (_("On"), _("Off"))
    return f"{on} · {value}%" if value else off


def state_text(entity_id: str, state: dict | None) -> str:
    if not available(state):
        return _("Unavailable")
    dom, value, attrs = domain(entity_id), str(state.get("state")), _attrs(state)
    if dom == "scene":
        return _("Scene")
    if dom == "script":
        return _("Running") if is_on(state) else _("Script")
    if dom not in TOGGLE_DOMAINS and value == "unknown":
        return _("Unknown")
    if dom == "sensor":
        return _sensor_text(state)
    if dom == "binary_sensor":
        if attrs.get("device_class") in OPEN_CLASSES:
            return OPEN if is_on(state) else _("Closed")
        if attrs.get("device_class") in CLASS_STATES:
            return _(CLASS_STATES[attrs["device_class"]][0 if is_on(state) else 1])
        if attrs.get("device_class") in DETECT_CLASSES:
            return _("Detected") if is_on(state) else _("Clear")
        return _("On") if is_on(state) else _("Off")
    if dom == "cover":
        if value in ("opening", "closing"):
            return _("Opening…") if value == "opening" else _("Closing…")
        position = attrs.get("current_position")
        if value == "open" and _number(position) and 0 < position < 100:
            return level_text(entity_id, position)
        return OPEN if value == "open" else _("Closed")
    if dom == "climate":
        modes = {"off": _("Off"), "heat": _("Heat"), "cool": _("Cool"), "heat_cool": _("Heat/cool"),
                 "auto": _("Automatic"), "dry": _("Dry"), "fan_only": _("Fan only")}
        mode, target, current = modes.get(value, value), _target_text(entity_id, state), attrs.get("current_temperature")
        now = _("now {temperature}°").format(temperature=number_text(current)) if _number(current) else ""
        return " · ".join(filter(None, (target, now, mode)))
    if dom == "media_player":
        texts = {"playing": _("Playing"), "paused": _("Paused"), "idle": _("Idle"), "buffering": _("Loading…"),
                 "on": _("On"), "off": _("Off"), "standby": _("Standby")}
        title = attrs.get("media_title") if value in ("playing", "paused") else ""
        return texts.get(value, value) + (f" · {title}" if title else "")
    if not is_on(state):
        return _("Off")
    pct = brightness_pct(entity_id, state)
    return level_text(entity_id, pct) if pct else _("On")


def short_text(entity_id: str, state: dict | None) -> str:
    """Status voor een compacte tegel: alleen wat je niet al aan de kleur ziet."""
    if domain(entity_id) in READ_DOMAINS and available(state):
        return state_text(entity_id, state)
    if domain(entity_id) == "climate":
        return _target_text(entity_id, state)
    level = slider(entity_id, state)
    if level is None or not is_active(entity_id, state) or domain(entity_id) == "media_player":
        return ""
    return f"{level.value}%"


def sort_key(state: dict) -> tuple[int, str]:
    entity_id = str(state.get("entity_id", ""))
    return DOMAINS.index(domain(entity_id)), entity_name(entity_id, state).lower()


def clean_layout(raw: object) -> list[dict]:
    """De indeling uit config.json, met alleen geldige onderdelen."""
    sections = []
    for section in raw if isinstance(raw, list) else []:
        if not isinstance(section, dict):
            continue
        entities = []
        for entry in section.get("entities") or []:
            if not isinstance(entry, dict) or domain(str(entry.get("entity_id", ""))) not in DOMAINS:
                continue
            entities.append({k: str(v) for k, v in entry.items() if k in ("entity_id", "name", "icon") and v})
        sections.append({"name": str(section.get("name") or ""), "icon": str(section.get("icon") or ""),
                         "entities": entities})
    return sections


def rename_tile(raw: object, entry: dict, name: str) -> object:
    """Kopie van de indeling uit config.json met een andere naam voor deze tegel ("" = naam uit HA).

    Al het andere blijft staan zoals het is, ook wat clean_layout zou weglaten. Staat het
    apparaat er vaker in met dezelfde naam, dan krijgen al die tegels de nieuwe naam.
    """
    def key(tile: dict) -> tuple[str, str]:
        return str(tile.get("entity_id", "")), str(tile.get("name") or "")

    layout = copy.deepcopy(raw)
    for section in layout if isinstance(layout, list) else []:
        tiles = section.get("entities") if isinstance(section, dict) else None
        for tile in tiles if isinstance(tiles, list) else []:
            if not isinstance(tile, dict) or key(tile) != key(entry) or key(tile)[1] == name:
                continue
            if name:
                tile["name"] = name
            else:
                tile.pop("name", None)
    return layout


def layout_entity_ids(layout: list[dict]) -> list[str]:
    return list(dict.fromkeys(e["entity_id"] for section in layout for e in section["entities"]))


def layout_by_area(states: list[dict], areas: list[dict], devices: list[dict], entities: list[dict]) -> list[dict]:
    """Eén sectie per ruimte, zoals het ruimtedashboard van HA; de rest onder "Overig".

    entities komt uit config/entity_registry/list_for_display (korte sleutels:
    ei = entity_id, ai = ruimte, di = apparaat, ec = categorie, hb = verborgen).
    """
    device_area = {d.get("id"): d.get("area_id") for d in devices}
    registry = {e.get("ei"): e for e in entities}
    by_area: dict[str | None, list[dict]] = {}
    for state in sorted((s for s in states if domain(str(s.get("entity_id", ""))) in AREA_DOMAINS), key=sort_key):
        entry = registry.get(state["entity_id"], {})
        if "ec" in entry or entry.get("hb"):
            continue  # configuratie-/diagnose-entiteiten en verborgen entiteiten, net als HA
        area = entry.get("ai") or device_area.get(entry.get("di"))
        by_area.setdefault(area, []).append({"entity_id": state["entity_id"]})
    layout = [{"name": str(a.get("name") or ""), "icon": str(a.get("icon") or ""), "entities": by_area[a["area_id"]]}
              for a in areas if by_area.get(a.get("area_id"))]
    if by_area.get(None):
        layout.append({"name": _("Other"), "icon": "", "entities": by_area[None]})
    return layout


def apply_event(states: dict[str, dict], event: dict) -> bool:
    """Verwerk een subscribe_entities-bericht in states; True als er iets veranderde.

    "a": volledige status (bij start of nieuwe entiteit), "c": verschillen ("+" nieuw
    of gewijzigd, "-" verwijderde attributen), "r": verwijderde entiteiten.
    """
    changed = False
    for entity_id, s in (event.get("a") or {}).items():
        states[entity_id] = {"entity_id": entity_id, "state": s.get("s"), "attributes": dict(s.get("a") or {})}
        changed = True
    for entity_id, diff in (event.get("c") or {}).items():
        current = states.get(entity_id)
        if current is None:
            continue
        plus = diff.get("+") or {}
        if "s" in plus:
            current["state"] = plus["s"]
        current["attributes"].update(plus.get("a") or {})
        for key in (diff.get("-") or {}).get("a") or []:
            current["attributes"].pop(key, None)
        changed = True
    for entity_id in event.get("r") or []:
        changed = states.pop(entity_id, None) is not None or changed
    return changed


class QuickClient(HaSocket):
    # Status van een of meer entiteiten, of de indeling zelf, is veranderd.
    changed = Signal()
    call_failed = Signal(str)

    def __init__(self, config: Config, parent: QObject | None = None) -> None:
        super().__init__(config, parent)
        self.layout: list[dict] = []
        self.entity_ids: list[str] = []
        self.states: dict[str, dict] = {}
        self._sub_id = 0
        self._calls: dict[int, str] = {}
        self._opened: set[str] = set()  # zie activate

    def configure(self, base_url: str, token: str, layout: list[dict]) -> None:
        """(Her)start met deze instellingen; zonder tegels blijft de verbinding dicht."""
        self.layout = clean_layout(layout)
        entity_ids = layout_entity_ids(self.layout)
        if self._running and (base_url, token, entity_ids) == (self._base_url, self._token, self.entity_ids):
            self.changed.emit()  # alleen namen, iconen of volgorde anders
            return
        self.entity_ids = entity_ids
        self.states.clear()
        if entity_ids and token:
            self.start(base_url, token)
        else:
            self.stop()
            if entity_ids:
                self._set_state("error", _("Quick controls need an access token. Add one in Settings."))
        self.changed.emit()

    def activate(self, entity_id: str) -> None:
        """Klik op een tegel: schakelen, starten, openen/sluiten of afspelen/pauzeren."""
        state = self.states.get(entity_id)
        service = click_service(entity_id, state)
        if service == "open_cover" and state["state"] == "unknown":
            # Rolluik zonder terugmelding: om en om openen en sluiten.
            if entity_id in self._opened and supports(state, COVER_CLOSE):
                service = "close_cover"
            self._opened ^= {entity_id}
        if service:
            data = {"hvac_mode": _hvac_mode(entity_id, state)} if service == "set_hvac_mode" else None
            self._call(domain(entity_id), service, entity_id, data)

    def set_level(self, entity_id: str, value: float) -> None:
        """Stand van het schuifje (zie slider) naar Home Assistant sturen."""
        dom = domain(entity_id)
        if dom == "light":
            self.set_brightness(entity_id, int(value))
        elif dom == "cover":
            self._call(dom, "set_cover_position", entity_id, {"position": int(value)})
        elif dom == "media_player":
            self._call(dom, "volume_set", entity_id, {"volume_level": value / 100})
        elif dom == "climate":
            self._call(dom, "set_temperature", entity_id, {"temperature": value})

    def set_brightness(self, entity_id: str, pct: int) -> None:
        if pct <= 0:
            self._call("light", "turn_off", entity_id)
        else:
            self._call("light", "turn_on", entity_id, {"brightness_pct": min(100, pct)})

    def _call(self, dom: str, service: str, entity_id: str, data: dict | None = None) -> None:
        if self.state != "connected":
            return
        msg = {"type": "call_service", "domain": dom, "service": service,
               "target": {"entity_id": entity_id}}
        if data:
            msg["service_data"] = data
        self._calls[self._send(msg)] = entity_id

    def _subscribe(self) -> None:
        # Na opnieuw verbinden komt alles opnieuw binnen als "a".
        self.states.clear()
        self._calls.clear()
        self._sub_id = self._send({"type": "subscribe_entities", "entity_ids": self.entity_ids})
        self.changed.emit()

    def _handle(self, msg: dict) -> None:
        kind, msg_id = msg.get("type"), msg.get("id")
        if kind == "result" and msg_id == self._sub_id:
            if msg.get("success"):
                self._subscribed()
            else:
                err = (msg.get("error") or {}).get("message") or _("unknown error")
                self._fail(_("Loading quick controls failed: {error}").format(error=err))
        elif kind == "result" and msg_id in self._calls:
            entity_id = self._calls.pop(msg_id)
            if not msg.get("success"):
                err = (msg.get("error") or {}).get("message") or _("unknown error")
                name = entity_name(entity_id, self.states.get(entity_id))
                self.call_failed.emit(_("Couldn't control {name}: {error}").format(name=name, error=err))
        elif kind == "event" and msg_id == self._sub_id:
            if apply_event(self.states, msg.get("event") or {}):
                self.changed.emit()

    def sections(self) -> list[tuple[dict, list[dict]]]:
        """Secties met de tegels waarvan de status bekend is; lege secties vallen weg."""
        result = []
        for section in self.layout:
            entries = [e for e in section["entities"] if e["entity_id"] in self.states]
            if entries:
                result.append((section, entries))
        return result
