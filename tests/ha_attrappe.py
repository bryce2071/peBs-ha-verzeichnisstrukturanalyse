"""Attrappen der benötigten Home-Assistant-Schnittstellen (und voluptuous) für Tests ohne Home Assistant.

Nachgebildet ist nur, was die Integration nutzt. Ob die echte Home-Assistant-API genau so aussieht, prüfen diese
Tests nicht – dafür laufen hassfest und der Start in Home Assistant.
"""

from __future__ import annotations

import asyncio
import copy
import sys
import types
from collections import defaultdict
from datetime import datetime
from enum import Enum, StrEnum
from typing import Any
from zoneinfo import ZoneInfo

ZEITZONE = ZoneInfo("Europe/Berlin")


def _modul(name: str, **inhalt: Any) -> types.ModuleType:
    modul = sys.modules.get(name) or types.ModuleType(name)
    for schluessel, wert in inhalt.items():
        setattr(modul, schluessel, wert)
    sys.modules[name] = modul
    if "." in name:
        eltern, _, kurz = name.rpartition(".")
        setattr(_modul(eltern), kurz, modul)
    else:
        modul.__path__ = []  # type: ignore[attr-defined]
    return modul


# ---------------------------------------------------------------- voluptuous

class Marker:
    def __init__(self, schema: str, default: Any = None, description: Any = None, msg: Any = None) -> None:
        self.schema = schema
        self.default = default

    def __hash__(self) -> int:
        return hash(self.schema)

    def __eq__(self, anderes: object) -> bool:
        return str(anderes) == self.schema if not isinstance(anderes, Marker) else anderes.schema == self.schema

    def __str__(self) -> str:
        return self.schema


class Required(Marker):
    pass


class Optional(Marker):
    pass


class Schema:
    def __init__(self, schema: Any, extra: Any = None) -> None:
        self.schema = schema

    def __call__(self, daten: Any) -> Any:
        return daten

    @property
    def felder(self) -> list[str]:
        return [str(k) for k in self.schema]


def _durch(*_a: Any, **_k: Any) -> Any:
    return lambda x: x


# ---------------------------------------------------------------- Home Assistant

def callback(funktion: Any) -> Any:
    return funktion


class HomeAssistantError(Exception):
    pass


class ServiceValidationError(HomeAssistantError):
    pass


class Unauthorized(HomeAssistantError):
    def __init__(self, context: Any = None) -> None:
        super().__init__("unauthorized")


class ConfigEntryState(Enum):
    LOADED = "loaded"
    NOT_LOADED = "not_loaded"


class ConfigEntry:
    def __init__(self, domain: str = "pebs_ordnerstruktur", data: dict[str, Any] | None = None,
                 options: dict[str, Any] | None = None, entry_id: str = "e1", title: str = "") -> None:
        self.domain = domain
        self.data = data or {}
        self.options = options or {}
        self.entry_id = entry_id
        self.title = title
        self.state = ConfigEntryState.LOADED
        self.disabled_by = None
        self.runtime_data: Any = None
        self._beim_entladen: list[Any] = []
        self.aufgaben: list[asyncio.Task[Any]] = []

    def async_on_unload(self, funktion: Any) -> None:
        self._beim_entladen.append(funktion)

    def async_create_background_task(self, hass: Any, ziel: Any, name: str, eager_start: bool = True
                                     ) -> asyncio.Task[Any]:
        task = asyncio.get_running_loop().create_task(ziel, name=name)
        self.aufgaben.append(task)
        return task


class _Ablauf:
    hass: Any = None

    def async_show_form(self, **werte: Any) -> dict[str, Any]:
        return {"type": "form", **werte}

    def async_show_menu(self, **werte: Any) -> dict[str, Any]:
        return {"type": "menu", **werte}

    def async_create_entry(self, **werte: Any) -> dict[str, Any]:
        return {"type": "create_entry", **werte}

    def async_abort(self, reason: str) -> dict[str, Any]:
        return {"type": "abort", "reason": reason}


class ConfigFlow(_Ablauf):
    def __init_subclass__(cls, domain: str | None = None, **weitere: Any) -> None:
        super().__init_subclass__(**weitere)
        cls.domain = domain

    def _async_current_entries(self) -> list[Any]:
        return self.hass.config_entries.async_entries(self.domain)


class OptionsFlow(_Ablauf):
    config_entry: Any = None


class Eintraege:
    def __init__(self) -> None:
        self.liste: list[ConfigEntry] = []

    def async_entries(self, domain: str | None = None) -> list[ConfigEntry]:
        return [e for e in self.liste if domain is None or e.domain == domain]


class HomeAssistant:
    def __init__(self) -> None:
        self.config_entries = Eintraege()
        self.data: dict[str, Any] = {}
        self.signale: dict[str, list[Any]] = defaultdict(list)
        self.sitzung: Any = None

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        return asyncio.get_running_loop()

    async def async_add_executor_job(self, funktion: Any, *args: Any) -> Any:
        return funktion(*args)


class DeviceEntryType(StrEnum):
    SERVICE = "service"


class DeviceInfo(dict):
    def __init__(self, **werte: Any) -> None:
        super().__init__(**werte)


def async_dispatcher_send(hass: HomeAssistant, signal: str, *args: Any) -> None:
    for ziel in list(hass.signale[signal]):
        ziel(*args)


def async_dispatcher_connect(hass: HomeAssistant, signal: str, ziel: Any) -> Any:
    hass.signale[signal].append(ziel)
    return lambda: hass.signale[signal].remove(ziel)


class Store:
    daten: dict[str, Any] = {}

    def __init__(self, hass: Any, version: int, key: str) -> None:
        self.key = key

    async def async_load(self) -> Any:
        return copy.deepcopy(Store.daten.get(self.key))

    async def async_save(self, daten: Any) -> None:
        Store.daten[self.key] = copy.deepcopy(daten)

    def async_delay_save(self, funktion: Any, verzoegerung: float = 0) -> None:
        Store.daten[self.key] = copy.deepcopy(funktion())

    async def async_remove(self) -> None:
        Store.daten.pop(self.key, None)


def async_get_clientsession(hass: HomeAssistant, verify_ssl: bool = True) -> Any:
    return hass.sitzung


def jetzt() -> datetime:
    return datetime.now(ZEITZONE)


def parse_datetime(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text) if text else None
    except ValueError:
        return None


def as_local(zeit: datetime) -> datetime:
    return zeit.astimezone(ZEITZONE)


class _Selektor:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs


class SelectOptionDict(dict):
    def __init__(self, value: str, label: str) -> None:
        super().__init__(value=value, label=label)


class SelectSelectorMode(StrEnum):
    DROPDOWN = "dropdown"


class SensorDeviceClass(StrEnum):
    ENUM = "enum"


class Entitaet:
    hass: Any = None

    def async_write_ha_state(self) -> None:
        pass

    def async_on_remove(self, funktion: Any) -> None:
        pass


class Platform(StrEnum):
    SENSOR = "sensor"
    BUTTON = "button"


class ClientError(Exception):
    pass


class BasicAuth:
    def __init__(self, benutzer: str, passwort: str = "") -> None:
        self.login = benutzer
        self.password = passwort


def installieren() -> None:
    if "aiohttp" not in sys.modules:
        _modul("aiohttp", ClientError=ClientError, BasicAuth=BasicAuth)
    _modul("voluptuous", Schema=Schema, Required=Required, Optional=Optional, In=_durch, All=_durch, Any=_durch,
           Match=_durch)
    _modul("homeassistant")
    _modul("homeassistant.core", HomeAssistant=HomeAssistant, callback=callback, ServiceCall=object,
           ServiceResponse=dict, SupportsResponse=types.SimpleNamespace(OPTIONAL="optional", ONLY="only"))
    _modul("homeassistant.exceptions", HomeAssistantError=HomeAssistantError,
           ServiceValidationError=ServiceValidationError, Unauthorized=Unauthorized)
    _modul("homeassistant.config_entries", ConfigEntry=ConfigEntry, ConfigEntryState=ConfigEntryState,
           ConfigFlow=ConfigFlow, ConfigFlowResult=dict, OptionsFlow=OptionsFlow)
    _modul("homeassistant.const", MATCH_ALL="*", Platform=Platform)
    _modul("homeassistant.helpers")
    _modul("homeassistant.helpers.aiohttp_client", async_get_clientsession=async_get_clientsession)
    _modul("homeassistant.helpers.device_registry", DeviceEntryType=DeviceEntryType, DeviceInfo=DeviceInfo)
    _modul("homeassistant.helpers.dispatcher", async_dispatcher_send=async_dispatcher_send,
           async_dispatcher_connect=async_dispatcher_connect)
    _modul("homeassistant.helpers.storage", Store=Store)
    _modul("homeassistant.helpers.entity_platform", AddConfigEntryEntitiesCallback=object)
    _modul("homeassistant.helpers.selector", SelectOptionDict=SelectOptionDict, SelectSelector=_Selektor,
           SelectSelectorConfig=_Selektor, SelectSelectorMode=SelectSelectorMode, BooleanSelector=_Selektor,
           TextSelector=_Selektor)
    _modul("homeassistant.util")
    _modul("homeassistant.util.dt", now=jetzt, parse_datetime=parse_datetime, as_local=as_local)
    _modul("homeassistant.components")
    _modul("homeassistant.components.sensor", SensorDeviceClass=SensorDeviceClass, SensorEntity=Entitaet)
    _modul("homeassistant.components.button", ButtonEntity=Entitaet)
