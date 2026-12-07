"""Nachgebautes Gmail-Postfach für imaplib: Labels als Ordner, Gmail-Kennungen, UID je Ordner, MOVE und Papierkorb."""

from __future__ import annotations

import imaplib
import re
from collections import defaultdict
from typing import Any

from pebs_ordnerstruktur.mutf7 import dekodieren, kodieren

ALLE = "[Gmail]/Alle Nachrichten"
KORB = "[Gmail]/Papierkorb"


class Postfach:
    def __init__(self) -> None:
        self.mails: dict[int, dict[str, Any]] = {}
        self.labels: set[str] = set()
        self._uids: dict[str, dict[int, int]] = defaultdict(dict)
        self._naechste: dict[str, int] = defaultdict(lambda: 1)
        self.befehle: list[str] = []

    def label(self, name: str) -> None:
        teile = name.split("/")
        for i in range(1, len(teile) + 1):
            self.labels.add("/".join(teile[:i]))

    def mail(self, msgid: int, von: str, betreff: str, mid: str, labels: list[str], groesse: int = 1000,
             abmelde: bool = False) -> None:
        for lab in labels:
            if lab != "INBOX":
                self.label(lab)
        kopf = f"From: {von}\r\nSubject: {betreff}\r\n"
        if mid:
            kopf += f"Message-ID: {mid}\r\n"
        if abmelde:
            kopf += "List-Unsubscribe: <mailto:ab@example.com>\r\n"
        self.mails[msgid] = {"kopf": (kopf + "\r\n").encode(), "labels": set(labels), "groesse": groesse,
                             "korb": False}

    def inhalt(self, ordner: str) -> list[int]:
        if ordner == ALLE:
            return sorted(m for m, d in self.mails.items() if not d["korb"])
        if ordner == KORB:
            return sorted(m for m, d in self.mails.items() if d["korb"])
        return sorted(m for m, d in self.mails.items() if ordner in d["labels"] and not d["korb"])

    def uid(self, ordner: str, msgid: int) -> int:
        karte = self._uids[ordner]
        if msgid not in karte:
            karte[msgid] = self._naechste[ordner]
            self._naechste[ordner] += 1
        return karte[msgid]

    def mit_label(self, name: str) -> set[int]:
        return set(self.inhalt(name))


def _name(arg: Any) -> str:
    s = arg.decode() if isinstance(arg, bytes) else str(arg)
    if s.startswith('"') and s.endswith('"'):
        s = re.sub(r'\\(.)', r"\1", s[1:-1])
    return dekodieren(s)


def _menge(text: str) -> list[int]:
    aus = []
    for teil in text.split(","):
        if ":" in teil:
            a, b = teil.split(":")
            aus += list(range(int(a), int(b) + 1))
        elif teil:
            aus.append(int(teil))
    return aus


class FakeIMAP:
    postfach: Postfach | None = None
    passwort = "richtig"

    def __init__(self, host: str, port: int = 993, timeout: Any = None) -> None:
        self.p = FakeIMAP.postfach
        self.capabilities = ("IMAP4REV1", "X-GM-EXT-1", "MOVE", "UIDPLUS")
        self.gewaehlt: str | None = None

    def login(self, benutzer: str, passwort: str) -> tuple[str, list[bytes]]:
        if passwort != FakeIMAP.passwort:
            raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials")
        return "OK", [b"Success"]

    def logout(self) -> tuple[str, list[bytes]]:
        return "BYE", [b""]

    def close(self) -> tuple[str, list[bytes]]:
        self.gewaehlt = None
        return "OK", [b""]

    def list(self, *_: Any) -> tuple[str, list[bytes]]:
        zeilen = [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasChildren \\Noselect) "/" "[Gmail]"',
                  f'(\\All \\HasNoChildren) "/" "{ALLE}"'.encode(), f'(\\HasNoChildren \\Trash) "/" "{KORB}"'.encode()]
        for lab in sorted(self.p.labels):
            kinder = "\\HasChildren" if any(x.startswith(lab + "/") for x in self.p.labels) else "\\HasNoChildren"
            zeilen.append(f'({kinder}) "/" "{kodieren(lab)}"'.encode())
        return "OK", zeilen

    def _gibt(self, name: str) -> bool:
        return name in self.p.labels or name in (ALLE, KORB, "INBOX")

    def select(self, mailbox: Any, readonly: bool = False) -> tuple[str, list[bytes]]:
        name = _name(mailbox)
        if not self._gibt(name):
            return "NO", [b"[NONEXISTENT] Unknown Mailbox"]
        self.gewaehlt = name
        return "OK", [str(len(self.p.inhalt(name))).encode()]

    def status(self, mailbox: Any, namen: str) -> tuple[str, list[bytes]]:
        name = _name(mailbox)
        if not self._gibt(name):
            return "NO", [b"Unknown"]
        return "OK", [f'"{kodieren(name)}" (MESSAGES {len(self.p.inhalt(name))})'.encode()]

    def create(self, mailbox: Any) -> tuple[str, list[bytes]]:
        name = _name(mailbox)
        if name in self.p.labels:
            return "NO", [b"[ALREADYEXISTS] Duplicate folder name"]
        self.p.label(name)
        return "OK", [b"Success"]

    def delete(self, mailbox: Any) -> tuple[str, list[bytes]]:
        name = _name(mailbox)
        if name not in self.p.labels:
            return "NO", [b"Unknown"]
        self.p.labels.discard(name)
        for d in self.p.mails.values():
            d["labels"].discard(name)
        return "OK", [b"Success"]

    def rename(self, alt: Any, neu: Any) -> tuple[str, list[bytes]]:
        """Wie Gmail: Unterlabels gehen mit, fehlende Oberlabels entstehen, die Mails behalten das Label."""
        a, n = _name(alt), _name(neu)
        if a not in self.p.labels:
            return "NO", [b"[NONEXISTENT] Unknown Mailbox"]
        if n in self.p.labels and n.casefold() != a.casefold():
            return "NO", [b"[ALREADYEXISTS] Duplicate folder name"]
        betroffen = sorted(x for x in self.p.labels if x == a or x.startswith(a + "/"))
        self.p.labels -= set(betroffen)
        for x in betroffen:
            y = n + x[len(a):]
            self.p.label(y)
            self.p._uids[y] = self.p._uids.pop(x, {})
            self.p._naechste[y] = self.p._naechste.pop(x, 1)
        for d in self.p.mails.values():
            d["labels"] = {n + lab[len(a):] if lab == a or lab.startswith(a + "/") else lab for lab in d["labels"]}
        return "OK", [b"Success"]

    def uid(self, befehl: str, *args: Any) -> tuple[str, list[Any]]:
        self.p.befehle.append(befehl)
        ordner = self.gewaehlt or ""
        if befehl == "SEARCH":
            return "OK", [" ".join(str(self.p.uid(ordner, m)) for m in self.p.inhalt(ordner)).encode()]
        karte = {self.p.uid(ordner, m): m for m in self.p.inhalt(ordner)}
        uids = [u for u in _menge(str(args[0])) if u in karte]
        if befehl == "FETCH":
            teile = str(args[1])
            aus: list[Any] = []
            for i, u in enumerate(uids, 1):
                m = karte[u]
                d = self.p.mails[m]
                kopf = f"{i} (UID {u} X-GM-MSGID {m}"
                if "RFC822.SIZE" in teile:
                    kopf += f' RFC822.SIZE {d["groesse"]} INTERNALDATE "01-Jan-2024 10:00:00 +0100"'
                if "BODY.PEEK" in teile:
                    aus.append((f'{kopf} BODY[HEADER.FIELDS (FROM)] {{{len(d["kopf"])}}}'.encode(), d["kopf"]))
                    aus.append(b")")
                else:
                    aus.append((kopf + ")").encode())
            return "OK", aus
        if befehl in ("MOVE", "COPY"):
            ziel = _name(args[1])
            for u in uids:
                d = self.p.mails[karte[u]]
                if ziel == KORB:
                    d["korb"] = True
                elif ordner == KORB:
                    d["korb"] = False
                    d["labels"].add(ziel)
                else:
                    d["labels"].add(ziel)
                    if befehl == "MOVE":
                        d["labels"].discard(ordner)
            return "OK", [b"[COPYUID 1 1:1 1:1] Done"]
        if befehl == "STORE":
            for u in uids:
                if args[1] == "-X-GM-LABELS":
                    self.p.mails[karte[u]]["labels"].discard(_name(str(args[2])[1:-1]))
            return "OK", []
        return "BAD", [b"unknown"]
