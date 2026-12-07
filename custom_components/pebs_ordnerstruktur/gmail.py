"""Gmail über IMAP (Zugang der Home-Assistant-Integration IMAP, App-Passwort): Labels lesen, anlegen, umbenennen,
löschen, Mails zwischen Labels verschieben und in den Papierkorb legen.

Alle Aufrufe blockieren – die Integration ruft sie im Executor auf. Mails werden nur mit BODY.PEEK gelesen (bleiben
ungelesen); Inhalte werden nicht geladen, nur Absender, Betreff, Message-ID und Abmeldelink.
Labels sind in Gmail Ordner: Mail „verschieben“ = altes Label weg, neues dazu (die Mail bleibt in „Alle Nachrichten“).
"""

from __future__ import annotations

import email
import imaplib
import re
import ssl
from collections.abc import Callable
from datetime import datetime
from email.header import decode_header, make_header
from typing import Any

from .mutf7 import dekodieren, zitieren

ZEITLIMIT_S = 60
STUECK = 400  # so viele Mails je FETCH/MOVE
KOPFFELDER = "FROM SUBJECT MESSAGE-ID LIST-UNSUBSCRIBE"
SYSTEM_LABELS = ("INBOX",)


class GmailFehler(Exception):
    """Gmail ist nicht erreichbar oder lehnt etwas ab."""


def _dek(wert: Any) -> str:
    try:
        return str(make_header(decode_header(str(wert or ""))))
    except Exception:  # noqa: BLE001
        return str(wert or "")


def _text(teil: Any) -> str:
    return teil.decode("utf-8", "replace") if isinstance(teil, bytes) else str(teil)


def roh_zitieren(roh: str) -> str:
    """Schon kodierten Namen in Anführungszeichen setzen."""
    return '"' + roh.replace("\\", "\\\\").replace('"', '\\"') + '"'


def uid_menge(uids: list[int]) -> str:
    """[1, 2, 3, 7, 9, 10] → „1:3,7,9:10“."""
    if not uids:
        return ""
    s = sorted(set(uids))
    teile = []
    start = vorher = s[0]
    for u in s[1:]:
        if u == vorher + 1:
            vorher = u
            continue
        teile.append(f"{start}:{vorher}" if vorher != start else str(start))
        start = vorher = u
    teile.append(f"{start}:{vorher}" if vorher != start else str(start))
    return ",".join(teile)


_LISTE = re.compile(r'^\((?P<flags>[^)]*)\)\s+(?P<trenner>"(?:[^"\\]|\\.)*"|NIL)\s+(?P<name>.*)$')


def liste_lesen(zeilen: list[Any]) -> list[dict[str, Any]]:
    """LIST-Antwort → [{"name": "Verträge", "roh": "Vertr&AOQ-ge", "flags": {"\\HasNoChildren"}}]."""
    aus = []
    for z in zeilen or []:
        if z is None:
            continue
        if isinstance(z, tuple):  # Name als Literal: (b'(\\HasNoChildren) "/" {12}', b'Name')
            kopf, name_roh = _text(z[0]), _text(z[1])
            m = _LISTE.match(re.sub(r"\{\d+\}$", '""', kopf))
            if not m:
                continue
            roh = name_roh
        else:
            m = _LISTE.match(_text(z).strip())
            if not m:
                continue
            roh = m.group("name").strip()
            if roh.startswith('"') and roh.endswith('"'):
                roh = re.sub(r'\\(.)', r"\1", roh[1:-1])
        flags = {f for f in m.group("flags").split() if f}
        aus.append({"name": dekodieren(roh), "roh": roh, "flags": flags})
    return aus


def fetch_lesen(daten: list[Any]) -> list[tuple[str, bytes | None]]:
    """FETCH-Antwort von imaplib in (Kopfzeile, Literal) je Mail zerlegen."""
    aus: list[list[Any]] = []
    aktuell: list[Any] | None = None
    for teil in daten or []:
        if isinstance(teil, tuple):
            if aktuell is not None:
                aus.append(aktuell)
            aktuell = [_text(teil[0]), teil[1] if isinstance(teil[1], bytes) else None]
        elif isinstance(teil, bytes):
            s = _text(teil)
            if re.match(r"^\d+ \(", s):
                if aktuell is not None:
                    aus.append(aktuell)
                    aktuell = None
                aus.append([s, None])
            elif aktuell is not None:
                aktuell[0] += " " + s
    if aktuell is not None:
        aus.append(aktuell)
    return [(a[0], a[1]) for a in aus]


def _zahl(muster: str, text: str) -> int | None:
    m = re.search(muster, text)
    return int(m.group(1)) if m else None


def _datum(kopf: str) -> str:
    m = re.search(r'INTERNALDATE "([^"]+)"', kopf)
    if not m:
        return ""
    try:
        return datetime.strptime(m.group(1), "%d-%b-%Y %H:%M:%S %z").isoformat()
    except ValueError:
        return ""


def mail_lesen(kopf: str, literal: bytes | None) -> dict[str, Any] | None:
    uid = _zahl(r"\bUID (\d+)", kopf)
    msgid = _zahl(r"X-GM-MSGID (\d+)", kopf)
    if uid is None or msgid is None:
        return None
    aus: dict[str, Any] = {"uid": uid, "msgid": msgid, "groesse": _zahl(r"RFC822\.SIZE (\d+)", kopf) or 0,
                           "datum": _datum(kopf), "von": "", "betreff": "", "mid": "", "abmelde": False}
    if literal:
        try:
            n = email.message_from_bytes(literal)
            aus["von"] = _dek(n.get("From"))[:200]
            aus["betreff"] = _dek(n.get("Subject"))[:200]
            aus["mid"] = str(n.get("Message-ID") or "").strip()[:250]
            aus["abmelde"] = bool(n.get("List-Unsubscribe"))
        except Exception:  # noqa: BLE001
            pass
    return aus


class GmailKonto:
    """Eine IMAP-Verbindung zu Gmail. Nutzung: ``with GmailKonto(...) as g: g.labels()``."""

    def __init__(self, server: str, port: int, benutzer: str, passwort: str, zeitlimit: int = ZEITLIMIT_S) -> None:
        self.server = server
        self.port = int(port or 993)
        self.benutzer = benutzer
        self.passwort = passwort
        self.zeitlimit = zeitlimit
        self.imap: imaplib.IMAP4_SSL | None = None
        self.ordner: list[dict[str, Any]] = []
        self.kann_move = False
        self._gewaehlt: tuple[str, bool] | None = None

    # -------------------------------------------------- Verbindung

    def __enter__(self) -> GmailKonto:
        self.verbinden()
        return self

    def __exit__(self, *_: Any) -> None:
        self.trennen()

    def verbinden(self) -> None:
        try:
            self.imap = imaplib.IMAP4_SSL(self.server, self.port, timeout=self.zeitlimit)
            self.imap.login(self.benutzer, self.passwort)
        except imaplib.IMAP4.error as err:
            self.imap = None
            raise GmailFehler(f"Anmeldung bei {self.server} abgelehnt – App-Passwort der IMAP-Integration prüfen "
                              f"({_text(err)[:120]}).") from err
        except (TimeoutError, OSError, ssl.SSLError) as err:
            self.imap = None
            raise GmailFehler(f"{self.server} nicht erreichbar: {err}") from err
        faehig = {c.upper() for c in (self.imap.capabilities or ())}
        if "X-GM-EXT-1" not in faehig:
            self.trennen()
            raise GmailFehler("Das Postfach ist kein Gmail-Postfach (X-GM-EXT-1 fehlt).")
        self.kann_move = "MOVE" in faehig and "MOVE" in imaplib.Commands
        self._gewaehlt = None
        self.ordner = self._liste()

    def trennen(self) -> None:
        if self.imap is not None:
            try:
                self.imap.logout()
            except Exception:  # noqa: BLE001
                pass
        self.imap = None
        self._gewaehlt = None

    def _ok(self, antwort: tuple[str, Any], was: str) -> Any:
        typ, daten = antwort
        if typ != "OK":
            text = " ".join(_text(d) for d in daten or [] if d)[:200]
            raise GmailFehler(f"{was}: {text or typ}")
        return daten

    def _imap(self) -> imaplib.IMAP4_SSL:
        if self.imap is None:
            raise GmailFehler("Keine Verbindung zu Gmail.")
        return self.imap

    def _liste(self) -> list[dict[str, Any]]:
        return liste_lesen(self._ok(self._imap().list(), "Labels lesen"))

    def _sonder(self, flagge: str) -> str | None:
        return next((o["roh"] for o in self.ordner if flagge in o["flags"]), None)

    def _waehlen(self, roh: str, schreiben: bool) -> int:
        try:
            daten = self._ok(self._imap().select(roh_zitieren(roh), readonly=not schreiben),
                             f"Label öffnen „{dekodieren(roh)}“")
        except imaplib.IMAP4.readonly as err:
            raise GmailFehler(f"„{dekodieren(roh)}“ ist schreibgeschützt.") from err
        self._gewaehlt = (roh, schreiben)
        try:
            return int(_text((daten or [b"0"])[0]) or 0)
        except ValueError:
            return 0

    def _roh(self, name: str) -> str:
        """Rohname (modified UTF-7) eines Labels über seinen lesbaren Namen."""
        for o in self.ordner:
            if o["name"] == name:
                return o["roh"]
        cf = name.casefold()
        for o in self.ordner:
            if o["name"].casefold() == cf:
                return o["roh"]
        raise GmailFehler(f"Label „{name}“ gibt es nicht.")

    # -------------------------------------------------- Lesen

    def labels(self) -> list[dict[str, Any]]:
        """Eigene Labels (ohne Posteingang, [Gmail]-Ordner und Ordner, die man nicht öffnen kann)."""
        self.ordner = self._liste()
        aus = []
        for o in self.ordner:
            n = o["name"]
            if (n.upper() in SYSTEM_LABELS or n.startswith(("[Gmail]", "[Google Mail]")) or "\\Noselect" in o["flags"]
                    or "\\NoSelect" in o["flags"]):
                continue
            aus.append({"name": n, "roh": o["roh"]})
        return aus

    def anzahl(self, name: str) -> int:
        daten = self._ok(self._imap().status(roh_zitieren(self._roh(name)), "(MESSAGES)"), f"Anzahl in „{name}“")
        m = re.search(r"MESSAGES (\d+)", " ".join(_text(d) for d in daten if d))
        return int(m.group(1)) if m else 0

    def alle_nachrichten(self) -> str:
        roh = self._sonder("\\All")
        if not roh:
            raise GmailFehler("Ordner „Alle Nachrichten“ nicht gefunden – in Gmail unter Einstellungen → "
                              "Labels „In IMAP anzeigen“ einschalten.")
        return roh

    def papierkorb(self) -> str:
        roh = self._sonder("\\Trash")
        if not roh:
            raise GmailFehler("Papierkorb nicht gefunden – in Gmail „In IMAP anzeigen“ für den Papierkorb einschalten.")
        return roh

    def _uids(self) -> list[int]:
        daten = self._ok(self._imap().uid("SEARCH", None, "ALL"), "Mails suchen")
        return [int(u) for u in _text((daten or [b""])[0] or b"").split() if u.isdigit()]

    def kopfdaten(self, name: str | None = None, roh: str | None = None, letzte: int | None = None,
                  felder: str = KOPFFELDER, fortschritt: Callable[[int, int], None] | None = None
                  ) -> list[dict[str, Any]]:
        """Kopfdaten der Mails eines Labels (nur lesend); ``letzte`` = nur die neuesten so vielen."""
        self._waehlen(roh or self._roh(name or ""), schreiben=False)
        uids = self._uids()
        if letzte is not None:
            uids = uids[-letzte:]
        aus: list[dict[str, Any]] = []
        for i in range(0, len(uids), STUECK):
            stueck = uids[i:i + STUECK]
            teile = "(UID X-GM-MSGID RFC822.SIZE INTERNALDATE BODY.PEEK[HEADER.FIELDS (" + felder + ")])"
            daten = self._ok(self._imap().uid("FETCH", uid_menge(stueck), teile), "Mails lesen")
            for kopf, literal in fetch_lesen(daten):
                m = mail_lesen(kopf, literal)
                if m:
                    aus.append(m)
            if fortschritt:
                fortschritt(min(i + STUECK, len(uids)), len(uids))
        return aus

    def kennungen(self, roh: str, schreiben: bool = True) -> dict[int, int]:
        """Gmail-Kennung → UID im gerade gewählten Label."""
        self._waehlen(roh, schreiben=schreiben)
        uids = self._uids()
        aus: dict[int, int] = {}
        for i in range(0, len(uids), 2000):
            daten = self._ok(self._imap().uid("FETCH", uid_menge(uids[i:i + 2000]), "(UID X-GM-MSGID)"),
                             "Kennungen lesen")
            for kopf, _lit in fetch_lesen(daten):
                uid = _zahl(r"\bUID (\d+)", kopf)
                msgid = _zahl(r"X-GM-MSGID (\d+)", kopf)
                if uid is not None and msgid is not None:
                    aus[msgid] = uid
        return aus

    # -------------------------------------------------- Ändern

    def label_anlegen(self, name: str) -> bool:
        """Legt das Label an (samt Oberlabels). True = neu angelegt, False = gab es schon."""
        if any(o["name"].casefold() == name.casefold() for o in self.ordner):
            return False
        typ, daten = self._imap().create(zitieren(name))
        if typ != "OK":
            text = " ".join(_text(d) for d in daten or [] if d)
            if "exist" in text.lower():
                self.ordner = self._liste()
                return False
            raise GmailFehler(f"Label „{name}“ anlegen: {text[:200] or typ}")
        self.ordner = self._liste()
        return True

    def _bewegen(self, uids: list[int], ziel_roh: str, entfernen_roh: str) -> None:
        """Mails des gewählten Labels (UIDs) nach ``ziel_roh`` verschieben."""
        imap = self._imap()
        ziel = roh_zitieren(ziel_roh or "")
        for i in range(0, len(uids), STUECK):
            menge = uid_menge(uids[i:i + STUECK])
            if self.kann_move:
                self._ok(imap.uid("MOVE", menge, ziel), "Mails verschieben")
            else:
                self._ok(imap.uid("COPY", menge, ziel), "Mails kopieren")
                quelle = roh_zitieren(entfernen_roh)
                self._ok(imap.uid("STORE", menge, "-X-GM-LABELS", f"({quelle})"), "altes Label entfernen")

    def verschieben(self, von: str, nach: str, msgids: list[int]) -> tuple[list[int], int]:
        """Mails (Gmail-Kennungen) von Label ``von`` nach ``nach``. Rückgabe: verschobene Kennungen, Anzahl fehlender."""
        von_roh = self._roh(von)
        nach_roh = self._roh(nach)
        karte = self.kennungen(von_roh)
        da = [m for m in msgids if m in karte]
        if da:
            self._bewegen([karte[m] for m in da], nach_roh, von_roh)
        return da, len(msgids) - len(da)

    def in_papierkorb(self, von: str, msgids: list[int]) -> tuple[list[int], int]:
        von_roh = self._roh(von)
        karte = self.kennungen(von_roh)
        da = [m for m in msgids if m in karte]
        if da:
            self._bewegen([karte[m] for m in da], self.papierkorb(), von_roh)
        return da, len(msgids) - len(da)

    def aus_papierkorb(self, nach: str, msgids: list[int]) -> tuple[list[int], int]:
        korb = self.papierkorb()
        karte = self.kennungen(korb)
        da = [m for m in msgids if m in karte]
        if da:
            self._bewegen([karte[m] for m in da], self._roh(nach), korb)
        return da, len(msgids) - len(da)

    def label_umbenennen(self, alt: str, neu: str) -> None:
        """Benennt ein Label um – Gmail nimmt seine Unterlabels mit, die Mails behalten es unter neuem Namen."""
        self.ordner = self._liste()
        alt_roh = self._roh(alt)
        if alt.casefold() != neu.casefold() and any(o["name"].casefold() == neu.casefold() for o in self.ordner):
            raise GmailFehler(f"Label „{neu}“ gibt es schon.")
        if self._gewaehlt:
            gewaehlt = dekodieren(self._gewaehlt[0]).casefold()
            if gewaehlt == alt.casefold() or gewaehlt.startswith(alt.casefold() + "/"):
                self._imap().close()
                self._gewaehlt = None
        self._ok(self._imap().rename(roh_zitieren(alt_roh), zitieren(neu)), f"Label „{alt}“ umbenennen")
        self.ordner = self._liste()

    def label_loeschen(self, name: str) -> tuple[bool, str]:
        """Löscht ein leeres Label ohne Unterlabels. Rückgabe (gelöscht, Grund)."""
        self.ordner = self._liste()
        if not any(o["name"].casefold() == name.casefold() for o in self.ordner):
            return False, "gibt es nicht mehr"
        if any(o["name"].casefold().startswith(name.casefold() + "/") for o in self.ordner):
            return False, "hat noch Unterlabels"
        n = self.anzahl(name)
        if n:
            return False, f"enthält noch {n} Mail(s)"
        if self._gewaehlt and dekodieren(self._gewaehlt[0]).casefold() == name.casefold():
            self._imap().close()
            self._gewaehlt = None
        self._ok(self._imap().delete(roh_zitieren(self._roh(name))), f"Label „{name}“ löschen")
        self.ordner = self._liste()
        return True, ""
