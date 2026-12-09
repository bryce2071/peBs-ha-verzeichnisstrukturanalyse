"""Neue Struktur überlegen und vorhandene Ordner bzw. Labels einordnen – für Synology Drive und Gmail.

Reine Logik ohne Home Assistant. Ein Vorschlag ist eine Liste von Ordnern (bzw. Labels):

    {"pfad": "01 Finanzen/Konten & Karten", "kat": "finanzen", "unter": "konten", "anzahl": 42,
     "beispiele": ["Kontoauszug 2024-01.pdf", …], "grund": "…", "vorhanden": False, "wahl": True}

Für jeden vorhandenen Ordner entsteht eine Empfehlung, wohin er beim Auflösen soll:

    {"ziel": "01 Finanzen/Konten & Karten", "art": "zusammen" | "unterordner" | "je_datei",
     "sicherheit": "sicher" | "wahrscheinlich" | "unklar", "grund": "Name: „kontoauszug“"}

zusammen     der Inhalt kommt direkt ins Ziel (der Name sagt nichts, was das Ziel nicht schon sagt)
unterordner  der Ordner wandert mit seinem Namen ins Ziel („AXA“ → „02 Versicherungen/AXA“)
je_datei     jede Datei und jeder Unterordner wird einzeln eingeordnet; Unklares kommt nach
             „00 Eingang/_Unsortiert/<Name>“ (Drive) bzw. „Sonstiges/<Label>“ (Gmail)
bleibt       „so lassen“ – nur von Hand gewählt, nie empfohlen

Für „Umbenennen oder verschieben“ gibt es außerdem die Liste aller Ordner bzw. Labels (``drive_alle``, ``gmail_alle``).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from .baum import Knoten, blatt, liegt_in, verbinden
from .ordnung import (
    AUFFANG,
    DIENST_NAMEN,
    DRIVE,
    GMAIL,
    GRENZE,
    JAHR_PRAEFIX,
    KAT,
    QUARANTAENE,
    SYSTEM_PRAEFIXE,
    UNSORTIERT,
    Einordnung,
    beste,
    bewerten,
    datei_einordnen,
    erklaerer_fuer,
    gleichbedeutend,
    jahre,
    kategorien,
    mail_einordnen,
    norm,
    unter_bewerten,
)

MIN_DATEIEN_KAT = 3
MIN_DATEIEN_UNTER = 3
MIN_MAILS_KAT = 10
MIN_MAILS_UNTER = 15
MAX_JAHRE = 15
BEISPIELE = 3
INHALT_ANTEIL = 0.6
INHALT_ABDECKUNG = 0.3
KONTEXT_GEWICHT = 0.5
KONTEXT_GRENZE = 0.45


# ---------------------------------------------------------------- Hilfen

def ist_system(name: str) -> bool:
    return not name or name.startswith(SYSTEM_PRAEFIXE) or name == QUARANTAENE


def struktur_index(struktur: list[dict[str, Any]]) -> dict[tuple[str, str | None], str]:
    idx: dict[tuple[str, str | None], str] = {}
    for e in struktur or []:
        if e.get("kat") and e.get("wahl", True):
            idx.setdefault((e["kat"], e.get("unter") or None), e["pfad"])
    return idx


def ziel_fuer(idx: dict[tuple[str, str | None], str], kat: str | None, unter: str | None = None,
              jahr: int | None = None) -> tuple[str | None, str | None]:
    """Zielpfad in der Struktur und die tatsächlich genutzte Unterkategorie."""
    if not kat:
        return None, None
    if kat == "steuern" and jahr and (kat, f"{JAHR_PRAEFIX}{jahr}") in idx:
        return idx[(kat, f"{JAHR_PRAEFIX}{jahr}")], f"{JAHR_PRAEFIX}{jahr}"
    if unter and (kat, unter) in idx:
        return idx[(kat, unter)], unter
    return idx.get((kat, None)), None


def auffang_pfad(struktur: list[dict[str, Any]]) -> str | None:
    return struktur_index(struktur).get((AUFFANG, None))


def unklares_pfad(struktur: list[dict[str, Any]], ziel: str) -> str | None:
    """Wohin Unklares beim Einordnen je Datei kommt: Drive „00 Eingang/_Unsortiert“, Gmail „Sonstiges“."""
    auffang = auffang_pfad(struktur)
    if not auffang:
        return None
    return f"{auffang}/{UNSORTIERT}" if ziel == DRIVE else auffang


def oberste(struktur: list[dict[str, Any]]) -> set[str]:
    """Oberste Ordner bzw. Labels der Struktur (klein geschrieben)."""
    return {e["pfad"].split("/")[0].casefold() for e in struktur or [] if e.get("pfad") and e.get("wahl", True)}


def in_struktur(pfad: str, top: set[str]) -> bool:
    return bool(pfad) and pfad.split("/")[0].casefold() in top


def _unter_name(kat_key: str, unter_key: str, ziel: str) -> str:
    if unter_key.startswith(JAHR_PRAEFIX):
        return unter_key[len(JAHR_PRAEFIX):]
    for u in KAT[kat_key].unter:
        if u.key == unter_key:
            return u.mail if ziel == GMAIL else u.name
    return unter_key


def _grund(anzahl: int, beispiele: list[str], ordner: list[str], wort: str) -> str:
    """Begründung für einen vorgeschlagenen Ordner (die Anzahl steht extra daneben)."""
    teile = []
    if anzahl and beispiele:
        teile.append("z. B. " + ", ".join(f"„{b}“" for b in beispiele[:2]))
    if ordner:
        art = "Ordner" if wort == "Dateien" else ("Label" if len(ordner) == 1 else "Labels")
        teile.append(f"{art} " + ", ".join(f"„{o}“" for o in ordner[:2]) + (" …" if len(ordner) > 2 else ""))
    return " · ".join(teile)


class _Beleg:
    """Gesammelte Hinweise je Kategorie und Unterkategorie."""

    def __init__(self) -> None:
        self.anzahl: Counter[tuple[str, str | None]] = Counter()
        self.beispiele: dict[tuple[str, str | None], list[str]] = defaultdict(list)
        self.ordner: dict[tuple[str, str | None], list[str]] = defaultdict(list)

    def datei(self, e: Einordnung, name: str) -> None:
        if not e.kat:
            return
        schluessel = [(e.kat, None)]
        if e.unter:
            schluessel.append((e.kat, e.unter))
        if e.kat == "steuern" and e.jahr:
            schluessel.append((e.kat, f"{JAHR_PRAEFIX}{e.jahr}"))
        for s in schluessel:
            self.anzahl[s] += 1
            if len(self.beispiele[s]) < BEISPIELE:
                self.beispiele[s].append(name)

    def name(self, e: Einordnung, name: str) -> None:
        if not e.kat:
            return
        schluessel = [(e.kat, None)]
        if e.unter:
            schluessel.append((e.kat, e.unter))
        if e.kat == "steuern" and e.jahr:
            schluessel.append((e.kat, f"{JAHR_PRAEFIX}{e.jahr}"))
        for s in schluessel:
            if name not in self.ordner[s]:
                self.ordner[s].append(name)


def _vorschlag_bauen(beleg: _Beleg, ziel: str, nummern: bool, min_kat: int, min_unter: int,
                     vorhanden: set[str], wort: str) -> list[dict[str, Any]]:
    aus: list[dict[str, Any]] = []
    for kat in kategorien(ziel):
        k = (kat.key, None)
        drin = ziel in kat.kern or beleg.anzahl[k] >= min_kat or bool(beleg.ordner[k])
        if not drin:
            continue
        pfad = kat.anzeigename(ziel, nummern)
        grund = _grund(beleg.anzahl[k], beleg.beispiele[k], beleg.ordner[k], wort)
        if not grund:
            grund = kat.beschreibung or ("Grundordner für jeden Haushalt" if ziel == DRIVE else "Auffang für Unklares")
        aus.append({"pfad": pfad, "kat": kat.key, "unter": None, "anzahl": beleg.anzahl[k],
                    "beispiele": beleg.beispiele[k], "grund": grund, "icon": kat.icon,
                    "vorhanden": pfad.casefold() in vorhanden, "wahl": True})
        unter_keys = [u.key for u in kat.unter_fuer(ziel)]
        if kat.key == "steuern":
            js = sorted({int(s[1][len(JAHR_PRAEFIX):]) for s in list(beleg.anzahl) + list(beleg.ordner)
                         if s[0] == "steuern" and s[1] and s[1].startswith(JAHR_PRAEFIX)
                         and (beleg.anzahl[s] >= 2 or beleg.ordner[s])})
            unter_keys += [f"{JAHR_PRAEFIX}{j}" for j in js[-MAX_JAHRE:]]
        for u in unter_keys:
            s = (kat.key, u)
            if beleg.anzahl[s] < min_unter and not beleg.ordner[s]:
                continue
            upfad = f"{pfad}/{_unter_name(kat.key, u, ziel)}"
            aus.append({"pfad": upfad, "kat": kat.key, "unter": u, "anzahl": beleg.anzahl[s],
                        "beispiele": beleg.beispiele[s],
                        "grund": _grund(beleg.anzahl[s], beleg.beispiele[s], beleg.ordner[s], wort),
                        "icon": kat.icon, "vorhanden": upfad.casefold() in vorhanden, "wahl": True})
    return aus


# ---------------------------------------------------------------- Synology Drive

def dateien_einordnen(wurzel: Knoten) -> dict[str, Einordnung]:
    """Jede Datei einmal einordnen (nach Name, sonst Endung)."""
    aus: dict[str, Einordnung] = {}
    for k in _sichtbare_ordner(wurzel, mit_wurzel=True):
        for d in k.dateien.values():
            aus[verbinden(k.pfad, d.name)] = datei_einordnen(d.name, DRIVE)
    return aus


def _sichtbare_ordner(wurzel: Knoten, mit_wurzel: bool = False) -> list[Knoten]:
    aus = [wurzel] if mit_wurzel else []
    stapel = list(reversed(list(wurzel.ordner.values())))
    while stapel:
        k = stapel.pop()
        if ist_system(k.name):
            continue
        aus.append(k)
        stapel.extend(reversed(list(k.ordner.values())))
    return aus


def drive_vorschlag(wurzel: Knoten, einordnungen: dict[str, Einordnung], nummern: bool = True
                    ) -> list[dict[str, Any]]:
    beleg = _Beleg()
    for pfad, e in einordnungen.items():
        beleg.datei(e, blatt(pfad))
    for k in _sichtbare_ordner(wurzel):
        e = _name_einordnen(k.name, DRIVE)
        beleg.name(e, k.name)
    vorhanden = {k.pfad.casefold() for k in _sichtbare_ordner(wurzel)}
    return _vorschlag_bauen(beleg, DRIVE, nummern, MIN_DATEIEN_KAT, MIN_DATEIEN_UNTER, vorhanden, "Dateien")


def _name_einordnen(name: str, ziel: str) -> Einordnung:
    from .ordnung import einordnen  # noqa: PLC0415

    e = einordnen(name, ziel, ist_name=True)
    if e.kat == "steuern" and not e.jahr:
        js = jahre(name)
        e.jahr = js[-1] if js else None
    return e


class Inhalt:
    """Kategorien der Dateien je Ordner (mit allen Unterordnern) – einmal von unten nach oben gezählt."""

    def __init__(self, wurzel: Knoten, einordnungen: dict[str, Einordnung]) -> None:
        self.kat: dict[str, Counter[str]] = {}
        self.unter: dict[str, Counter[tuple[str, str]]] = {}
        self.jahr: dict[str, Counter[int]] = {}
        self.gesamt: dict[str, int] = {}
        self._zaehlen(wurzel, einordnungen)

    def _zaehlen(self, k: Knoten, einordnungen: dict[str, Einordnung]) -> None:
        kat: Counter[str] = Counter()
        unter: Counter[tuple[str, str]] = Counter()
        jahr: Counter[int] = Counter()
        gesamt = 0
        for d in k.dateien.values():
            gesamt += 1
            e = einordnungen.get(verbinden(k.pfad, d.name))
            if e and e.kat:
                kat[e.kat] += 1
                if e.unter:
                    unter[(e.kat, e.unter)] += 1
                if e.jahr:
                    jahr[e.jahr] += 1
        for kind in k.ordner.values():
            if ist_system(kind.name):
                continue
            self._zaehlen(kind, einordnungen)
            kat.update(self.kat[kind.pfad])
            unter.update(self.unter[kind.pfad])
            jahr.update(self.jahr[kind.pfad])
            gesamt += self.gesamt[kind.pfad]
        self.kat[k.pfad], self.unter[k.pfad], self.jahr[k.pfad], self.gesamt[k.pfad] = kat, unter, jahr, gesamt


def _kontext(namen: list[str], ziel: str) -> dict[str, tuple[float, set[str]]]:
    """Punkte aus den Namen der Oberordner (der nächste zählt am meisten)."""
    aus: dict[str, tuple[float, set[str]]] = {}
    for i, name in enumerate(namen):
        gewicht = KONTEXT_GEWICHT * (0.7 ** i)
        for key, (p, w) in bewerten(norm(name), ziel, ist_name=True).items():
            alt_p, alt_w = aus.get(key, (0.0, set()))
            aus[key] = (alt_p + gewicht * p, alt_w | w)
    return aus


def _verbinden(a: dict[str, tuple[float, set[str]]], b: dict[str, tuple[float, set[str]]]
               ) -> dict[str, tuple[float, set[str]]]:
    aus = dict(a)
    for key, (p, w) in b.items():
        alt_p, alt_w = aus.get(key, (0.0, set()))
        aus[key] = (alt_p + p, alt_w | w)
    return aus


def entscheiden(name: str, oberordner: list[str], inhalt_kat: Counter[str], inhalt_unter: Counter[tuple[str, str]],
                inhalt_jahr: Counter[int], gesamt: int, idx: dict[tuple[str, str | None], str], ziel: str,
                wort: str = "Dateien") -> dict[str, Any]:
    """Wohin gehört ein Ordner bzw. Label? Name vor Oberordnern vor Inhalt."""
    unklar = {"ziel": None, "art": "je_datei", "sicherheit": "unklar", "kat": None, "unter": None}
    name_n = norm(name)
    p_name = bewerten(name_n, ziel, ist_name=True)
    p_kontext = _kontext(oberordner, ziel)
    key, _p = beste(_verbinden(p_name, p_kontext))
    grund = ""
    sicherheit = "unklar"
    if key and p_name.get(key, (0.0, set()))[0] >= GRENZE:
        sicherheit = "sicher"
        grund = "Name: " + ", ".join(f"„{w}“" for w in sorted(p_name[key][1])[:3])
    elif key:
        sicherheit = "wahrscheinlich"
        grund = f"Name und Oberordner „{oberordner[0]}“" if oberordner else "Name"
    else:
        eingeordnet = sum(inhalt_kat.values())
        if eingeordnet:
            top, n = inhalt_kat.most_common(1)[0]
            if n >= 3 and n / eingeordnet >= INHALT_ANTEIL and eingeordnet / max(gesamt, 1) >= INHALT_ABDECKUNG:
                key, sicherheit = top, "wahrscheinlich"
                grund = f"Inhalt: {n} von {gesamt} {wort}"
        if key is None and p_kontext:
            k2, _p2 = beste(p_kontext, grenze=KONTEXT_GRENZE)
            if k2:
                key, sicherheit = k2, "wahrscheinlich"
                grund = f"Oberordner „{oberordner[0]}“" if oberordner else "Oberordner"
    if key is None:
        return {**unklar, "grund": "Name und Inhalt lassen keine Zuordnung zu – wird je Datei einsortiert"
                if wort == "Dateien" else "Name und Inhalt lassen keine Zuordnung zu – wird je Mail einsortiert"}
    kat = KAT[key]
    unter = unter_bewerten(name_n, kat, ziel, ist_name=True)
    # Heißt der Ordner wie die Kategorie selbst („Haus“, „Kinder“, „Bank“), gehört er in ihren Hauptordner –
    # dort verteilt das Zusammenführen den Inhalt in passende Unterordner.
    wie_kategorie = sicherheit == "sicher" and gleichbedeutend(name, erklaerer_fuer(key, None, kat.name))
    if unter is None and not wie_kategorie:
        von_kat = Counter({u: n for (k, u), n in inhalt_unter.items() if k == key})
        if von_kat:
            u, n = von_kat.most_common(1)[0]
            if n >= 3 and n / max(inhalt_kat.get(key, 0), 1) >= INHALT_ANTEIL:
                unter = u
    jahr = None
    if key == "steuern":
        js = jahre(name)
        if js:
            jahr = js[-1]
        elif inhalt_jahr and not wie_kategorie:
            j, n = inhalt_jahr.most_common(1)[0]
            if n / max(sum(inhalt_jahr.values()), 1) >= INHALT_ANTEIL:
                jahr = j
    zielpfad, genutzt = ziel_fuer(idx, key, unter, jahr)
    if zielpfad is None:
        return {**unklar, "kat": key, "grund": f"{grund} → „{kat.name}“ ist nicht in der Struktur"}
    art = "zusammen" if gleichbedeutend(name, erklaerer_fuer(key, genutzt, blatt(zielpfad))) else "unterordner"
    return {"ziel": zielpfad, "art": art, "sicherheit": sicherheit, "kat": key, "unter": genutzt, "grund": grund}


def drive_bestand(wurzel: Knoten, einordnungen: dict[str, Einordnung], struktur: list[dict[str, Any]],
                  genutzt: dict[str, list[str]] | None = None) -> list[dict[str, Any]]:
    """Alle Ordner außerhalb der neuen Struktur – mit Empfehlung, wohin sie beim Auflösen gehören."""
    idx = struktur_index(struktur)
    top = oberste(struktur)
    inhalt = Inhalt(wurzel, einordnungen)
    genutzt = genutzt or {}
    aus: list[dict[str, Any]] = []
    if wurzel.dateien:
        aus.append({"pfad": ".", "name": "Dateien im Hauptordner", "eltern": None, "tiefe": 1,
                    "dateien": wurzel.direkte_anzahl(), "gesamt": wurzel.direkte_anzahl(),
                    "groesse": wurzel.direkte_groesse(), "unterordner": 0,
                    "vorschlag": {"ziel": idx.get((AUFFANG, None)), "art": "je_datei", "sicherheit": "unklar",
                                  "kat": None, "unter": None,
                                  "grund": "Jede Datei wird einzeln eingeordnet, Unklares kommt in den Eingang"},
                    "genutzt_von": [], "dienst": False})
    stapel = [k for k in reversed(list(wurzel.ordner.values()))]
    while stapel:
        k = stapel.pop()
        if ist_system(k.name) or in_struktur(k.pfad, top):
            continue
        ober = [v.name for v in k.vorfahren()]
        vorschlag = entscheiden(k.name, ober, inhalt.kat.get(k.pfad, Counter()), inhalt.unter.get(k.pfad, Counter()),
                                inhalt.jahr.get(k.pfad, Counter()), inhalt.gesamt.get(k.pfad, 0), idx, DRIVE)
        nutzer = sorted({n for p, ns in genutzt.items() for n in ns if liegt_in(p, k.pfad) or liegt_in(k.pfad, p)})
        aus.append({"pfad": k.pfad, "name": k.name, "eltern": k.eltern.pfad if k.eltern and k.eltern.pfad else None,
                    "tiefe": k.pfad.count("/") + 1, "dateien": k.direkte_anzahl(), "gesamt": k.gesamt_anzahl(),
                    "groesse": k.gesamt_groesse(), "unterordner": len([x for x in k.ordner if not ist_system(x)]),
                    "vorschlag": vorschlag, "genutzt_von": nutzer,
                    "dienst": bool(DIENST_NAMEN.search(k.name))})
        stapel.extend(reversed([x for x in k.ordner.values() if not ist_system(x.name)]))
    return aus


def drive_alle(wurzel: Knoten, struktur: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Alle Ordner (für „Umbenennen oder verschieben“) – mit Zahlen, ohne Empfehlung."""
    top = oberste(struktur)
    return [{"pfad": k.pfad, "dateien": k.direkte_anzahl(), "gesamt": k.gesamt_anzahl(), "groesse": k.gesamt_groesse(),
             "unterordner": len([x for x in k.ordner if not ist_system(x)]), "struktur": in_struktur(k.pfad, top)}
            for k in _sichtbare_ordner(wurzel)]


# ---------------------------------------------------------------- Gmail

def gmail_vorschlag(labels: list[dict[str, Any]], stichprobe: list[dict[str, Any]], nummern: bool = False
                    ) -> list[dict[str, Any]]:
    """labels: [{"name": "Rechnungen/Amazon", "anzahl": 120}], stichprobe: [{"von", "betreff", "abmelde"}]."""
    beleg = _Beleg()
    for m in stichprobe:
        e = mail_einordnen(m.get("von") or "", m.get("betreff") or "", bool(m.get("abmelde")))
        beleg.datei(e, (m.get("betreff") or "")[:60] or "(ohne Betreff)")
    for lab in labels:
        e = _name_einordnen(blatt(lab["name"]), GMAIL)
        beleg.name(e, lab["name"])
    vorhanden = {lab["name"].casefold() for lab in labels}
    return _vorschlag_bauen(beleg, GMAIL, nummern, MIN_MAILS_KAT, MIN_MAILS_UNTER, vorhanden, "Mails")


def mails_zaehlen(mails: list[dict[str, Any]]) -> tuple[Counter[str], Counter[tuple[str, str]], int]:
    kat: Counter[str] = Counter()
    unter: Counter[tuple[str, str]] = Counter()
    for m in mails:
        e = mail_einordnen(m.get("von") or "", m.get("betreff") or "", bool(m.get("abmelde")))
        if e.kat:
            kat[e.kat] += 1
            if e.unter:
                unter[(e.kat, e.unter)] += 1
    return kat, unter, len(mails)


def gmail_bestand(labels: list[dict[str, Any]], proben: dict[str, list[dict[str, Any]]],
                  struktur: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Alle Labels außerhalb der neuen Struktur – mit Empfehlung. proben: Label → Stichprobe seiner Mails."""
    idx = struktur_index(struktur)
    top = oberste(struktur)
    namen = {lab["name"] for lab in labels}
    aus: list[dict[str, Any]] = []
    for lab in sorted(labels, key=lambda x: x["name"].casefold()):
        name = lab["name"]
        if in_struktur(name, top):
            continue
        teile = name.split("/")
        ober = ["/".join(teile[:i]) for i in range(len(teile) - 1, 0, -1)]
        kat, unter, gesamt = mails_zaehlen(proben.get(name) or [])
        vorschlag = entscheiden(teile[-1], [blatt(o) for o in ober], kat, unter, Counter(), gesamt, idx, GMAIL,
                                wort="Mails")
        eltern = next((o for o in ober if o in namen), None)
        aus.append({"pfad": name, "name": teile[-1], "eltern": eltern, "tiefe": len(teile),
                    "dateien": int(lab.get("anzahl") or 0), "gesamt": int(lab.get("anzahl") or 0),
                    "groesse": 0, "unterordner": sum(1 for n in namen if n.startswith(name + "/")),
                    "vorschlag": vorschlag, "genutzt_von": [], "dienst": False})
    return aus


def gmail_alle(labels: list[dict[str, Any]], struktur: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Alle Labels (für „Umbenennen oder verschieben“) – mit Anzahl der Mails, ohne Empfehlung."""
    top = oberste(struktur)
    namen = [lab["name"] for lab in labels]
    return [{"pfad": lab["name"], "dateien": int(lab.get("anzahl") or 0), "gesamt": int(lab.get("anzahl") or 0),
             "groesse": 0, "unterordner": sum(1 for n in namen if n.startswith(lab["name"] + "/")),
             "struktur": in_struktur(lab["name"], top)}
            for lab in sorted(labels, key=lambda x: x["name"].casefold())]
