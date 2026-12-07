"""IMAP-Ordnernamen im „modified UTF-7“ (RFC 3501): „Verträge“ ↔ „Vertr&AOQ-ge“, „&“ ↔ „&-“."""

from __future__ import annotations

import base64


def kodieren(text: str) -> str:
    aus: list[str] = []
    puffer: list[str] = []

    def leeren() -> None:
        if puffer:
            roh = "".join(puffer).encode("utf-16-be")
            aus.append("&" + base64.b64encode(roh).decode("ascii").rstrip("=").replace("/", ",") + "-")
            puffer.clear()

    for zeichen in text:
        if 0x20 <= ord(zeichen) <= 0x7E:
            leeren()
            aus.append("&-" if zeichen == "&" else zeichen)
        else:
            puffer.append(zeichen)
    leeren()
    return "".join(aus)


def dekodieren(text: str) -> str:
    aus: list[str] = []
    i = 0
    while i < len(text):
        zeichen = text[i]
        if zeichen != "&":
            aus.append(zeichen)
            i += 1
            continue
        ende = text.find("-", i)
        if ende == -1:
            aus.append(text[i:])
            break
        if ende == i + 1:
            aus.append("&")
        else:
            teil = text[i + 1:ende].replace(",", "/")
            teil += "=" * (-len(teil) % 4)
            try:
                aus.append(base64.b64decode(teil).decode("utf-16-be"))
            except (ValueError, UnicodeDecodeError):
                aus.append(text[i:ende + 1])
        i = ende + 1
    return "".join(aus)


def zitieren(name: str) -> str:
    """Kodiert und in Anführungszeichen – so nimmt imaplib den Namen unverändert (alte und neue Python-Versionen)."""
    roh = kodieren(name).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{roh}"'
