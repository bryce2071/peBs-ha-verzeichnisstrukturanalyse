"""Paket: Versionsnummer überall gleich, Dienste und Übersetzungen passen zusammen, Karte und Manifest vollständig."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

WURZEL = Path(__file__).resolve().parent.parent
PAKET = WURZEL / "custom_components" / "pebs_ordnerstruktur"


def test_versionsnummer_ueberall_gleich() -> None:
    manifest = json.loads((PAKET / "manifest.json").read_text(encoding="utf-8"))
    const = re.search(r'^VERSION = "([^"]+)"', (PAKET / "const.py").read_text(encoding="utf-8"), re.M).group(1)
    karte = re.search(r'const VERSION = "([^"]+)"', (PAKET / "frontend" / "pebs-ordnerstruktur-karte.js")
                      .read_text(encoding="utf-8")).group(1)
    assert manifest["version"] == const == karte
    assert re.fullmatch(r"\d+\.\d+\.\d+", const)


def test_manifest() -> None:
    m = json.loads((PAKET / "manifest.json").read_text(encoding="utf-8"))
    assert m["domain"] == "pebs_ordnerstruktur" and m["name"].startswith("peBs ")
    assert m["config_flow"] is True and m["single_config_entry"] is True
    assert json.loads((WURZEL / "hacs.json").read_text(encoding="utf-8"))["name"] == m["name"]


def _texte(wert: object) -> list[str]:
    if isinstance(wert, str):
        return [wert]
    if isinstance(wert, dict):
        return [t for v in wert.values() for t in _texte(v)]
    return []


def test_dienste_und_uebersetzungen() -> None:
    dienste = yaml.safe_load((PAKET / "services.yaml").read_text(encoding="utf-8"))
    for sprache in ("de", "en"):
        t = json.loads((PAKET / "translations" / f"{sprache}.json").read_text(encoding="utf-8"))
        assert set(t["services"]) == set(dienste), sprache
        for name, d in dienste.items():
            assert set((d or {}).get("fields") or {}) == set(t["services"][name].get("fields") or {}), (sprache, name)
        felder = set(t["config"]["step"]["user"]["data"])
        assert felder == set(t["options"]["step"]["init"]["data"])
        assert set(t["config"]["error"]) >= {"keine_quelle", "webdav_zugang", "drive_fehlt", "imap_zugang"}
        # hassfest: {…} in Texten gilt als Platzhalter und muss ein gültiger Name sein
        for text in _texte(t):
            for platzhalter in re.findall(r"\{([^}]*)\}", text):
                assert re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", platzhalter), (sprache, text)
        assert set(t["entity"]["sensor"]["phase"]["state"]) == {"neu", "vorschlag", "angelegt", "vorschau", "laeuft",
                                                                  "fehler"}


def test_dienste_im_code_angemeldet() -> None:
    dienste = set(yaml.safe_load((PAKET / "services.yaml").read_text(encoding="utf-8")))
    const = (PAKET / "const.py").read_text(encoding="utf-8")
    angemeldet = set(re.findall(r'^DIENST_\w+ = "(\w+)"', const, re.M))
    assert angemeldet == dienste


def test_symbole() -> None:
    for name in ("icon.png", "icon@2x.png"):
        assert (PAKET / "brand" / name).stat().st_size > 1000


def test_keine_echten_daten_im_repo() -> None:
    """Das Repo ist öffentlich: keine Zugangsdaten, IP-Adressen oder Mailadressen außer Beispielen."""
    for pfad in [*PAKET.rglob("*.py"), *PAKET.rglob("*.js"), *(WURZEL / "tests").rglob("*.py")]:
        text = pfad.read_text(encoding="utf-8")
        assert not re.search(r"192\.168\.\d+\.\d+", text), pfad
        for adresse in re.findall(r"[\w.+-]+@[A-Za-z][\w-]*\.[A-Za-z][\w.]*", text):
            if adresse.endswith((".png", ".svg")):
                continue
            assert adresse.split("@")[1].split(".")[0] in {
                "amazon", "x", "gmx", "dak", "telekom", "elster", "paypal", "shop", "shop-beispiel", "gmail",
                "unbekannt-xyz", "firma-xyz", "web", "example", "a", "b", "c", "m", "max"} or "example" in adresse, (
                pfad, adresse)
