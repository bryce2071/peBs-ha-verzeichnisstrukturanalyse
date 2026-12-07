"""WebDAV- und Gmail-Anbindung gegen nachgebaute Server."""

from __future__ import annotations

import pytest
from nas import NAS
from postfach import KORB, FakeIMAP, Postfach

from pebs_ordnerstruktur import gmail as gmail_modul
from pebs_ordnerstruktur.gmail import GmailFehler, GmailKonto, fetch_lesen, liste_lesen, uid_menge
from pebs_ordnerstruktur.webdav import FehltWebDav, GibtEsSchon, WebDav, WebDavFehler, ZugangFehler, propfind_lesen


def _dav(nas: NAS) -> WebDav:
    return WebDav(nas, nas.basis, "peter", "geheim", "/home/Drive", auth=object())


async def test_scannen_ohne_systemordner() -> None:
    nas = NAS()
    nas.drive({"A/b.pdf": b"123", "A/C/d.txt": b"x", "#recycle/alt.pdf": b"y", "@eaDir/t.jpg": b"z",
               "_Duplikate/2026/x.pdf": b"q", "A/.DS_Store": b"m", "Ä Ü/ß.pdf": b"u"})
    w = await _dav(nas).scannen()
    assert sorted(k.pfad for k in w.alle_ordner()) == ["A", "A/C", "Ä Ü"]
    assert sorted(p for p, _d in w.alle_dateien()) == ["A/C/d.txt", "A/b.pdf", "Ä Ü/ß.pdf"]
    assert w.finden("A").dateien["b.pdf"].groesse == 3
    assert w.finden("A").dateien["b.pdf"].geaendert.startswith("2024-05-01")


async def test_verschieben_anlegen_loeschen() -> None:
    nas = NAS()
    nas.drive({"A/b.pdf": b"1", "Z/b.pdf": b"2", "Leer/.DS_Store": b"", "Voll/x.pdf": b"3"})
    dav = _dav(nas)
    assert await dav.ordner_anlegen("N/M") is True  # Oberordner fehlt → wird mit angelegt
    assert await dav.ordner_anlegen("N/M") is False
    await dav.verschieben("A/b.pdf", "Neu/Tief/b.pdf")  # Zielordner fehlt → wird angelegt
    assert "Neu/Tief/b.pdf" in nas.rel_dateien()
    with pytest.raises(GibtEsSchon):
        await dav.verschieben("Neu/Tief/b.pdf", "Z/b.pdf")
    assert await dav.freier_name("Z", "b.pdf") == "b (2).pdf"
    with pytest.raises(FehltWebDav):
        await dav.verschieben("gibtsnicht.pdf", "Z/x.pdf")
    assert await dav.leer_loeschen("Leer") == (True, "")  # nur Systemmüll drin
    geloescht, grund = await dav.leer_loeschen("Voll")
    assert not geloescht and "nicht leer" in grund
    assert "Voll/x.pdf" in nas.rel_dateien()
    assert (await dav.leer_loeschen(""))[0] is False
    with pytest.raises(WebDavFehler, match="Duplikate-Ordner"):
        await dav.loeschen("Voll")  # außerhalb des Duplikate-Ordners wird nie samt Inhalt gelöscht


async def test_pruefsumme_und_zugang() -> None:
    nas = NAS()
    nas.drive({"a.pdf": b"gleich", "b.pdf": b"gleich", "c.pdf": b"anders"})
    dav = _dav(nas)
    assert await dav.pruefsumme("a.pdf") == await dav.pruefsumme("b.pdf") != await dav.pruefsumme("c.pdf")
    nas.fehler[("PROPFIND", "/home/Drive")] = 401
    with pytest.raises(ZugangFehler):
        await dav.erreichbar()


def test_propfind_mit_vollen_urls() -> None:
    xml = ('<?xml version="1.0"?><d:multistatus xmlns:d="DAV:"><d:response><d:href>https://n:5006/home/Drive/A%20B/'
           '</d:href><d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop>'
           '<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>')
    assert propfind_lesen(xml) == [{"pfad": "/home/Drive/A B", "ordner": True, "groesse": 0, "geaendert": ""}]


def test_imap_hilfen() -> None:
    assert uid_menge([5, 1, 2, 3, 9]) == "1:3,5,9"
    labels = liste_lesen([b'(\\HasNoChildren) "/" "Vertr&AOQ-ge"', (b'(\\HasNoChildren) "/" {4}', b'A"Bc')])
    assert [x["name"] for x in labels] == ["Verträge", 'A"Bc']
    teile = fetch_lesen([(b'1 (UID 7 X-GM-MSGID 99 BODY[HEADER] {5}', b"From:"), b")", b"2 (UID 8 X-GM-MSGID 100)"])
    assert teile == [("1 (UID 7 X-GM-MSGID 99 BODY[HEADER] {5} )", b"From:"), ("2 (UID 8 X-GM-MSGID 100)", None)]


@pytest.fixture
def postfach(monkeypatch: pytest.MonkeyPatch) -> Postfach:
    p = Postfach()
    FakeIMAP.postfach = p
    monkeypatch.setattr(gmail_modul.imaplib, "IMAP4_SSL", FakeIMAP)
    return p


def test_gmail_labels_verschieben_papierkorb(postfach: Postfach) -> None:
    postfach.mail(1, "A <a@amazon.de>", "Bestellung", "<1@x>", ["Rechnungen", "INBOX"])
    postfach.mail(2, "B <b@gmx.de>", "Hallo", "<2@x>", ["Rechnungen"])
    postfach.mail(3, "C <c@x.de>", "Rabatt", "<3@x>", ["Verträge"], abmelde=True)
    with GmailKonto("imap.gmail.com", 993, "ich@gmail.com", "richtig") as g:
        assert sorted(x["name"] for x in g.labels()) == ["Rechnungen", "Verträge"]
        assert g.anzahl("Rechnungen") == 2
        kopf = g.kopfdaten(name="Verträge")
        assert kopf[0]["msgid"] == 3 and kopf[0]["abmelde"] and kopf[0]["mid"] == "<3@x>"
        assert g.label_anlegen("Einkäufe & Bestellungen/Amazon") is True
        assert g.label_anlegen("Einkäufe & Bestellungen/Amazon") is False
        assert g.verschieben("Rechnungen", "Einkäufe & Bestellungen/Amazon", [1, 77]) == ([1], 1)
        assert postfach.mails[1]["labels"] == {"INBOX", "Einkäufe & Bestellungen/Amazon"}
        assert g.in_papierkorb("Rechnungen", [2]) == ([2], 0)
        assert postfach.mails[2]["korb"]
        assert g.label_loeschen("Rechnungen") == (True, "")
        assert g.label_loeschen("Verträge") == (False, "enthält noch 1 Mail(s)")
        assert g.label_loeschen("Einkäufe & Bestellungen") == (False, "hat noch Unterlabels")
        g.label_anlegen("Rechnungen")
        assert g.aus_papierkorb("Rechnungen", [2]) == ([2], 0)
        assert not postfach.mails[2]["korb"] and "Rechnungen" in postfach.mails[2]["labels"]
    assert KORB not in postfach.labels


def test_gmail_falsches_passwort(postfach: Postfach) -> None:
    with pytest.raises(GmailFehler, match="App-Passwort"):
        GmailKonto("imap.gmail.com", 993, "ich@gmail.com", "falsch").verbinden()
