"""Ordnungsschema: Kategorien mit Stichwörtern und Absenderdomains – und das Einordnen von Namen, Dateien und Mails.

Reine Logik ohne Home Assistant. Stichwörter sind normalisiert (klein, ä→ae, ö→oe, ü→ue, ß→ss, Satzzeichen → Leerzeichen):

  wort      kommt in einem Wort vor, auch mitten in zusammengesetzten Wörtern („versicherung“ trifft „Hausratversicherung“)
  ^wort     ein Wort beginnt so („^steuer“ trifft „Steuerbescheid“, nicht „Lohnsteuer“)
  =wort     nur das ganze Wort („=kfz“)
  a b       mehrere Wörter: kommen genau so hintereinander vor
  #…        gilt nur für Ordner- und Labelnamen, nicht für Datei- oder Mailtexte („#=mg“)

„nicht“ schließt Wörter aus, in denen ein Treffer steckt („bank“ in „Datenbank“). Schwache Wörter („schwach“) zählen
weniger – damit gewinnt bei „Arztrechnung“ das Thema (Gesundheit) gegen die Belegart (Rechnung).
Domains: mit Punkt = genau diese Domain oder eine Unterdomain („dak.de“); ohne Punkt = ein Teil der Domain beginnt so
(„sparkasse“ trifft „sparkasse-baden-baden.de“).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

DRIVE = "drive"
GMAIL = "gmail"
ZIELE = (DRIVE, GMAIL)

AUFFANG = "eingang"  # Auffang-Kategorie: Drive „00 Eingang“, Gmail „Sonstiges“
JAHR_PRAEFIX = "jahr:"

# ---------------------------------------------------------------- Kategorien

KATEGORIEN: list[dict[str, Any]] = [
    {
        "key": AUFFANG, "nr": 0, "name": "Eingang", "mail": "Sonstiges", "icon": "mdi:inbox-arrow-down-outline",
        "kern": (DRIVE, GMAIL),
        "beschreibung": "Neues und noch nicht Einsortiertes",
        "namen": ["eingang", "posteingang", "inbox", "unsortiert", "sonstiges", "diverses", "verschiedenes"],
        "woerter": [],
    },
    {
        "key": "finanzen", "nr": 1, "name": "Finanzen", "icon": "mdi:bank-outline", "kern": (DRIVE,),
        "namen": ["finanzen", "finanz", "geld", "bank", "banken", "finance", "money"],
        "woerter": [
            "bank", "konto", "kontoauszug", "girokonto", "tagesgeld", "festgeld", "sparbuch", "kreditkarte", "girocard",
            "ueberweisung", "dauerauftrag", "kredit", "darlehen", "finanzierung", "tilgung", "depot", "=aktie",
            "=aktien", "=etf", "=etfs", "fonds", "wertpapier", "dividende", "bauspar", "geldanlage", "sparplan",
            "vermoegen", "bitcoin", "krypto", "crypto", "coinbase", "paypal", "klarna", "sparkasse", "volksbank",
            "raiffeisen", "sparda", "postbank", "commerzbank", "deutsche bank", "=ing", "=dkb", "comdirect",
            "consorsbank", "=n26", "trade republic", "traderepublic", "scalable", "=bhw", "wuestenrot",
            "schwaebisch hall", "=lbs", "zinsen", "schufa", "haushaltsbuch", "=geld", "finanzen", "finanzguru",
            "entgelte", "entgeltinformation", "entgeltaufstellung", "kontofuehrung", "=buchungen", "umsaetze",
        ],
        "schwach": ["=budget", "=gold"],
        "nicht": ["datenbank", "werkbank", "sitzbank", "gartenbank", "bankett", "benutzerkonto", "nutzerkonto",
                  "kundenkonto", "spielkonto", "powerbank", "hantelbank", "eckbank", "hobelbank", "drehbank",
                  "schulbank", "sandbank", "ofenbank", "saunabank"],
        "domains": [
            "sparda", "sparkasse", "volksbank", "vrbank", "raiffeisen", "postbank", "commerzbank", "comdirect",
            "consorsbank", "dkb.de", "ing.de", "n26.com", "traderepublic.com", "scalable.capital", "paypal", "klarna",
            "coinbase.com", "bitpanda.com", "bhw.de", "wuestenrot", "schwaebisch-hall.de", "lbs.de", "deutsche-bank.de",
            "targobank", "santander", "barclays", "americanexpress", "amex", "schufa", "finanzguru", "mastercard",
            "visa.de", "advanzia", "hanseaticbank", "consors", "smava", "auxmoney", "trading212", "justetf",
        ],
        "unter": [
            {"key": "konten", "name": "Konten & Karten", "mail": "Bank & Konten",
             "namen": ["konten", "konto", "kontoauszuege", "karten", "bank", "girokonto"],
             "woerter": ["konto", "kontoauszug", "girokonto", "kreditkarte", "tagesgeld", "festgeld", "sparbuch",
                         "ueberweisung", "dauerauftrag", "girocard", "=ec karte", "lastschrift", "entgelte",
                         "entgeltinformation", "entgeltaufstellung", "kontofuehrung", "=buchungen", "umsaetze"],
             "domains": ["sparda", "sparkasse", "volksbank", "vrbank", "postbank", "commerzbank", "comdirect", "dkb.de",
                         "ing.de", "n26.com", "deutsche-bank.de", "targobank", "barclays", "americanexpress", "amex",
                         "advanzia", "hanseaticbank", "mastercard", "visa.de"]},
            {"key": "kredite", "name": "Kredite & Darlehen", "namen": ["kredite", "kredit", "darlehen"],
             "woerter": ["kredit", "darlehen", "finanzierung", "tilgung", "baufinanzierung", "hypothek", "ratenkauf"],
             "nicht": ["kreditkarte"], "domains": ["smava", "auxmoney"]},
            {"key": "anlage", "name": "Geldanlage", "mail": "Geldanlage & Krypto",
             "namen": ["geldanlage", "anlage", "depot", "investment", "investments", "aktien", "krypto"],
             "woerter": ["depot", "=aktie", "=aktien", "=etf", "=etfs", "fonds", "wertpapier", "dividende", "geldanlage",
                         "sparplan", "bitcoin", "krypto", "crypto", "coinbase", "trade republic", "traderepublic",
                         "scalable", "=gold"],
             "domains": ["coinbase.com", "bitpanda.com", "traderepublic.com", "scalable.capital", "consorsbank",
                         "trading212", "justetf"]},
            {"key": "bausparen", "name": "Bausparen", "namen": ["bausparen", "bausparvertrag", "bausparvertraege"],
             "woerter": ["bauspar", "=bhw", "wuestenrot", "schwaebisch hall", "=lbs"],
             "domains": ["bhw.de", "wuestenrot", "schwaebisch-hall.de", "lbs.de"]},
            {"key": "zahlungen", "name": "PayPal & Zahlungen", "nur": GMAIL, "namen": ["paypal", "zahlungen"],
             "woerter": ["paypal", "klarna", "zahlung"], "domains": ["paypal", "klarna"]},
        ],
    },
    {
        "key": "versicherungen", "nr": 2, "name": "Versicherungen", "icon": "mdi:shield-check-outline",
        "kern": (DRIVE,),
        "namen": ["versicherungen", "versicherung", "insurance", "policen", "versicherer"],
        "woerter": [
            "versicherung", "versicherer", "versichert", "=police", "=policen", "versicherungsschein", "beitragsrechnung",
            "schadensmeldung", "schadenmeldung", "schadensfall", "schadenanzeige", "haftpflicht", "hausrat",
            "wohngebaeude", "gebaeudeversicherung", "rechtsschutz", "unfallversicherung", "berufsunfaehig", "=bu",
            "lebensversicherung", "risikoleben", "zahnzusatz", "zusatzversicherung", "krankenzusatz", "kasko",
            "kfz versicherung", "kfzversicherung", "autoversicherung", "fahrzeugversicherung", "motorradversicherung",
            "=axa", "allianz", "=huk", "huk coburg", "=ergo", "debeka", "signal iduna", "=r v", "generali", "zurich",
            "gothaer", "=lvm", "provinzial", "=devk", "continentale", "barmenia", "wuerttembergische", "nuernberger",
            "alte leipziger", "=hdi", "=vhv", "cosmosdirekt", "=arag", "helvetia", "baloise", "sparkassenversicherung",
            "riester", "ruerup", "direktversicherung", "pensionskasse", "altersvorsorge",
        ],
        "nicht": ["sozialversicherung", "versicherungsnummer", "deutsche rentenversicherung", "versicherungsverlauf"],
        "domains": [
            "axa", "axa.de", "allianz", "huk.de", "huk24", "ergo.de", "debeka", "signal-iduna", "ruv.de", "generali",
            "zurich", "gothaer", "lvm.de", "provinzial", "devk", "continentale", "barmenia", "wuerttembergische",
            "nuernberger", "alte-leipziger", "hdi.de", "vhv", "cosmosdirekt", "arag", "helvetia", "baloise",
            "sparkassenversicherung", "sv-versicherung", "wgv", "verti", "da-direkt", "hannoversche", "europa.de",
            "getsafe", "wefox", "friday.de", "adcuri",
        ],
        "unter": [
            {"key": "haftpflicht", "name": "Haftpflicht", "namen": ["haftpflicht"], "woerter": ["haftpflicht"]},
            {"key": "haus", "name": "Haus & Hausrat", "namen": ["haus", "hausrat", "wohngebaeude", "gebaeude"],
             "woerter": ["hausrat", "wohngebaeude", "gebaeudeversicherung", "elementar", "glasversicherung"]},
            {"key": "kfz", "name": "Kfz", "namen": ["kfz", "auto", "autos", "fahrzeug", "fahrzeuge", "pkw"],
             "woerter": ["=kfz", "^auto", "kasko", "fahrzeugversicherung", "motorrad", "=pkw"],
             "nicht": ["automat", "autor", "automation", "autoload", "autostart", "autosave", "autodesk", "autoplay"]},
            {"key": "leben", "name": "Leben & Rente", "namen": ["leben", "rente", "altersvorsorge", "vorsorge"],
             "woerter": ["lebensversicherung", "risikoleben", "rentenversicherung", "altersvorsorge", "riester",
                         "ruerup", "=bav", "betriebsrente", "direktversicherung", "pensionskasse"]},
            {"key": "unfall", "name": "Unfall & BU", "namen": ["unfall", "bu", "berufsunfaehigkeit"],
             "woerter": ["unfall", "berufsunfaehig", "=bu", "invaliditaet"]},
            {"key": "rechtsschutz", "name": "Rechtsschutz", "namen": ["rechtsschutz"], "woerter": ["rechtsschutz"]},
            {"key": "kranken", "name": "Kranken & Zahn", "namen": ["kranken", "zahn", "zusatz"],
             "woerter": ["zahnzusatz", "krankenzusatz", "zusatzversicherung", "auslandskranken", "pflegezusatz"]},
            {"key": "reise", "name": "Reise", "namen": ["reise", "reisen"],
             "woerter": ["reiseversicherung", "reiseruecktritt", "reiseabbruch", "auslandsreise"]},
        ],
    },
    {
        "key": "vertraege", "nr": 3, "name": "Verträge & Abos", "icon": "mdi:file-sign", "kern": (DRIVE,),
        "namen": ["vertraege", "vertrag", "abos", "abo", "abonnements", "mitgliedschaften"],
        "woerter": [
            "vertrag", "vertraege", "kuendigung", "=abo", "=abos", "^abonnement", "mitgliedschaft", "^strom",
            "oekostrom", "=gas", "erdgas", "gasvertrag", "gasabrechnung", "energieversorger", "abschlag",
            "zaehlerstand", "=internet", "=dsl", "glasfaser", "kabelanschluss", "telefon", "festnetz", "mobilfunk",
            "handyvertrag", "=sim", "simkarte", "^esim", "telekom", "vodafone", "=o2", "telefonica", "=1 1",
            "congstar", "fraenk", "netflix", "spotify", "disney", "amazon prime", "=dazn", "=sky", "youtube premium",
            "rundfunk", "=gez", "fitnessstudio", "zeitung", "zeitschrift", "=enbw", "=eon", "e on", "vattenfall",
            "stadtwerke", "naturstrom", "lichtblick", "tibber", "ostrom", "=gema",
        ],
        "schwach": ["=handy", "verlaengerung", "tarif"],
        "nicht": ["arbeitsvertrag", "mietvertrag", "kaufvertrag", "leasingvertrag", "bausparvertrag", "aenderungsvertrag",
                  "aufhebungsvertrag", "darlehensvertrag", "kreditvertrag", "bauvertrag", "vertragsarzt",
                  "versicherungsvertrag", "stromlaufplan", "stromspeicher", "solarstrom", "stromzaehler"],
        "domains": [
            "telekom", "t-mobile", "vodafone", "o2online", "o2.de", "telefonica", "1und1", "congstar", "fraenk",
            "enbw", "eon.de", "vattenfall", "stadtwerke", "naturstrom", "lichtblick", "tibber", "ostrom", "octopus",
            "netflix", "spotify", "disneyplus", "dazn", "sky.de", "rundfunkbeitrag", "beitragsservice", "waipu",
            "zattoo", "audible", "kindle", "deezer", "apple.com", "itunes.com", "mcfit", "fitx", "urban-sports",
            "zeit.de", "spiegel.de", "faz.net", "sueddeutsche", "bnn.de", "abo", "verivox",
        ],
        "unter": [
            {"key": "energie", "name": "Strom & Gas", "namen": ["strom", "gas", "energie", "strom und gas"],
             "woerter": ["^strom", "oekostrom", "=gas", "erdgas", "gasvertrag", "energie", "abschlag", "zaehlerstand",
                         "=enbw", "=eon", "vattenfall", "stadtwerke", "naturstrom", "lichtblick", "tibber", "ostrom"],
             "domains": ["enbw", "eon.de", "vattenfall", "stadtwerke", "naturstrom", "lichtblick", "tibber", "ostrom",
                         "octopus"]},
            {"key": "telefon", "name": "Telefon & Internet", "mail": "Telefon & Internet",
             "namen": ["telefon", "internet", "handy", "mobilfunk", "dsl", "festnetz"],
             "woerter": ["=internet", "=dsl", "glasfaser", "telefon", "festnetz", "mobilfunk", "handyvertrag", "=handy",
                         "=sim", "simkarte", "telekom", "vodafone", "=o2", "=1 1", "congstar", "fraenk"],
             "domains": ["telekom", "t-mobile", "vodafone", "o2online", "o2.de", "telefonica", "1und1", "congstar",
                         "fraenk"]},
            {"key": "abos", "name": "Abos & Mitgliedschaften", "mail": "Abos & Streaming",
             "namen": ["abos", "abo", "mitgliedschaften", "streaming", "vereine"],
             "woerter": ["=abo", "=abos", "^abonnement", "mitgliedschaft", "netflix", "spotify", "disney",
                         "amazon prime", "=dazn", "=sky", "zeitung", "zeitschrift", "fitness", "rundfunk", "=gez"],
             "domains": ["netflix", "spotify", "disneyplus", "dazn", "sky.de", "rundfunkbeitrag", "beitragsservice",
                         "waipu", "zattoo", "audible", "deezer", "mcfit", "fitx", "urban-sports", "zeit.de",
                         "spiegel.de", "faz.net", "sueddeutsche", "bnn.de"]},
        ],
    },
    {
        "key": "steuern", "nr": 4, "name": "Steuern", "icon": "mdi:calculator-variant-outline", "kern": (DRIVE,),
        "namen": ["steuern", "steuer", "finanzamt", "steuererklaerung", "steuererklaerungen", "tax", "taxes"],
        "woerter": [
            "^steuer", "finanzamt", "=elster", "einkommensteuer", "lohnsteuer", "jahressteuerbescheinigung",
            "freistellungsauftrag", "spendenquittung", "zuwendungsbestaetigung", "steuerberater", "werbungskosten",
            "grundsteuer", "kirchensteuer", "umsatzsteuer", "kapitalertragsteuer", "kraftfahrzeugsteuer", "kfz steuer",
            "steuernummer", "steuer id", "steuerbescheid", "steuererklaerung", "lohnsteuerhilfe",
        ],
        "nicht": ["steuerung", "steuergeraet", "steuerkette", "steuerrad", "steuerknueppel", "steuerbox",
                  "steuermodul", "fernsteuer"],
        "domains": ["elster.de", "finanzamt", "bzst.de", "lohnsteuerhilfe", "vlh.de", "smartsteuer.de", "wiso",
                    "taxfix", "steuergo", "steuerberater"],
        "unter": [],  # Jahre kommen aus dem Inhalt („jahr:2024“)
    },
    {
        "key": "haus", "nr": 5, "name": "Haus & Wohnen", "icon": "mdi:home-outline", "kern": (DRIVE,),
        "namen": ["haus", "wohnen", "wohnung", "eigenheim", "immobilie", "immobilien", "zuhause", "home", "hausakte"],
        "woerter": [
            "^haus", "hausbau", "wohnung", "eigenheim", "immobilie", "grundstueck", "grundbuch", "notar",
            "bauantrag", "baugenehmigung", "bauplan", "bauplaene", "bauakte", "baubeschreibung", "bauvertrag",
            "bauleitung", "bautraeger", "baustelle", "neubau", "anbau", "umbau", "=bau", "grundriss", "architekt",
            "statik", "handwerker", "reparatur", "renovierung", "sanierung", "modernisierung", "kostenvoranschlag",
            "heizung", "waermepumpe", "=wp", "heizkoerper", "fussbodenheizung", "stiebel", "viessmann", "vaillant",
            "buderus", "photovoltaik", "fotovoltaik", "=pv", "pv anlage", "^solar", "wechselrichter", "fronius",
            "batteriespeicher", "stromspeicher", "wallbox", "wattpilot", "einspeis", "marktstammdaten",
            "energieausweis", "=kfw", "=bafa", "warmwasser", "legionellen", "^garten", "=pool", "^pool", "teich",
            "rasen", "terrasse", "garage", "carport", "^dach", "fenster", "=tuer", "^tueren", "haustuer", "kueche",
            "moebel", "nebenkosten", "betriebskosten", "^muell", "abfall", "abwasser", "wasserrechnung",
            "wassergebuehr", "schornsteinfeger", "kaminfeger", "hausmeister", "hausgeld", "miete", "mietvertrag",
            "vermieter", "elektriker", "sanitaer", "installateur", "alarmanlage", "rauchmelder", "maler",
            "dachdecker", "schreiner", "fliesen", "^zaun", "bewaesserung", "maehroboter",
        ],
        "nicht": ["hausarzt", "hausrat", "haushalt", "hausaufgab", "hausarbeit", "hausapotheke", "kindergarten",
                  "carpool", "pooling"],
        "domains": ["stiebel-eltron", "viessmann", "vaillant", "buderus", "fronius", "solarweb", "sma.de",
                    "kfw.de", "bafa.de", "schornsteinfeger", "netze-bw", "netzebw", "westnetz", "bayernwerk",
                    "syna.de", "hausgeld", "immoscout24", "immowelt"],
        "unter": [
            {"key": "kauf", "name": "Kauf & Grundbuch", "namen": ["kauf", "grundbuch", "hauskauf", "notar"],
             "woerter": ["kaufvertrag", "notar", "grundbuch", "grundstueck", "flurkarte", "lageplan", "erschliessung",
                         "immobilie", "expose", "hauskauf"]},
            {"key": "bau", "name": "Bau & Pläne", "namen": ["bau", "plaene", "bauplaene", "hausbau", "bauakte"],
             "woerter": ["bauantrag", "baugenehmigung", "bauplan", "bauplaene", "bauakte", "baubeschreibung",
                         "bauvertrag", "grundriss", "architekt", "statik", "hausbau", "neubau", "anbau", "umbau",
                         "=bau", "plaene"]},
            {"key": "handwerker", "name": "Handwerker & Reparaturen",
             "namen": ["handwerker", "reparaturen", "reparatur", "renovierung", "sanierung"],
             "woerter": ["handwerker", "reparatur", "renovierung", "sanierung", "modernisierung", "kostenvoranschlag",
                         "elektriker", "sanitaer", "installateur", "maler", "dachdecker", "schreiner", "fliesen"]},
            {"key": "energie", "name": "Heizung, PV & Energie", "mail": "Heizung & PV",
             "namen": ["energie", "heizung", "pv", "photovoltaik", "solar", "technik", "haustechnik"],
             "woerter": ["heizung", "waermepumpe", "=wp", "heizkoerper", "fussbodenheizung", "stiebel", "viessmann",
                         "vaillant", "buderus", "photovoltaik", "fotovoltaik", "=pv", "^solar", "wechselrichter",
                         "fronius", "batteriespeicher", "stromspeicher", "wallbox", "wattpilot", "einspeis",
                         "marktstammdaten", "energieausweis", "=kfw", "=bafa", "warmwasser", "legionellen"],
             "domains": ["stiebel-eltron", "viessmann", "vaillant", "buderus", "fronius", "solarweb", "sma.de",
                         "kfw.de", "bafa.de", "netze-bw", "netzebw", "westnetz", "bayernwerk", "syna.de"]},
            {"key": "garten", "name": "Garten & Pool", "namen": ["garten", "pool", "aussenanlage", "aussenanlagen"],
             "woerter": ["^garten", "=pool", "^pool", "teich", "rasen", "terrasse", "maehroboter", "bewaesserung",
                         "^zaun"]},
            {"key": "nebenkosten", "name": "Nebenkosten & Gemeinde", "namen": ["nebenkosten", "betriebskosten"],
             "woerter": ["nebenkosten", "betriebskosten", "^muell", "abfall", "abwasser", "wasserrechnung",
                         "wassergebuehr", "schornsteinfeger", "kaminfeger", "hausgeld", "gebuehrenbescheid"]},
            {"key": "miete", "name": "Miete", "namen": ["miete", "vermietung", "mietvertrag"],
             "woerter": ["miete", "mietvertrag", "vermieter", "mietkaution", "wohnungsuebergabe"]},
        ],
    },
    {
        "key": "fahrzeuge", "nr": 6, "name": "Fahrzeuge", "mail": "Auto & Mobilität", "icon": "mdi:car-outline",
        "kern": (DRIVE,),
        "namen": ["fahrzeuge", "fahrzeug", "auto", "autos", "kfz", "pkw", "mobilitaet", "car", "cars"],
        "woerter": [
            "^auto", "=autos", "fahrzeug", "=kfz", "=pkw", "fahrzeugschein", "fahrzeugbrief", "zulassung",
            "zulassungsbescheinigung", "=tuev", "^tuev", "hauptuntersuchung", "=hu", "=dekra", "=gtue", "werkstatt",
            "inspektion", "^reifen", "winterreifen", "sommerreifen", "leasing", "fahrtenbuch", "^tank", "tankbeleg",
            "tankquittung", "ladekarte", "ladevorgang", "ladesaeule", "elektroauto", "=e auto", "bussgeld",
            "strafzettel", "knoellchen", "parkticket", "=maut", "vignette", "=adac", "#=mg", "=mg4", "=mg 4",
            "mg motor", "mgmotor", "=saic", "=vw", "volkswagen", "=bmw", "mercedes", "=audi", "=opel", "=skoda",
            "=seat", "=cupra", "=ford", "renault", "peugeot", "citroen", "toyota", "hyundai", "=kia", "tesla",
            "=byd", "volvo", "mazda", "nissan", "porsche", "dacia", "fahrrad", "=e bike", "ebike", "pedelec",
            "motorrad", "=roller", "anhaenger", "wohnmobil", "wohnwagen",
        ],
        "nicht": ["automat", "autor", "automation", "autoload", "autostart", "autosave", "autodesk", "autoplay",
                  "autocad", "autoexec", "wassertank", "oeltank", "tankstutzen"],
        "domains": ["mgmotor", "mg-motor", "saic", "volkswagen", "vw.de", "bmw", "mercedes-benz", "audi", "opel",
                    "skoda", "seat", "cupra", "ford", "renault", "toyota", "hyundai", "kia.com", "tesla", "byd",
                    "volvocars", "adac", "tuev", "dekra", "gtue", "aral", "shell", "esso", "jet.de", "totalenergies",
                    "ionity", "maingau", "chargemap", "plugsurfing", "elli.eco", "ayvens", "leaseplan", "ald",
                    "sixt", "europcar", "carglass", "atu", "reifen", "kfz-steuer", "mobile.de", "autoscout24"],
        "unter": [
            {"key": "kauf", "name": "Kauf & Leasing", "namen": ["kauf", "leasing", "fahrzeugpapiere", "papiere"],
             "woerter": ["leasing", "fahrzeugschein", "fahrzeugbrief", "zulassung", "zulassungsbescheinigung",
                         "fahrzeugkauf", "autokauf", "=coc", "uebergabeprotokoll", "kaufvertrag"],
             "domains": ["ayvens", "leaseplan", "ald", "mobile.de", "autoscout24"]},
            {"key": "werkstatt", "name": "Werkstatt & TÜV", "namen": ["werkstatt", "tuev", "service", "wartung"],
             "woerter": ["werkstatt", "inspektion", "=tuev", "^tuev", "=hu", "hauptuntersuchung", "=dekra", "=gtue",
                         "^reifen", "reparatur", "wartung", "serviceheft"],
             "domains": ["tuev", "dekra", "gtue", "carglass", "atu", "reifen"]},
            {"key": "fahrten", "name": "Fahrtenbuch, Tanken & Laden", "mail": "Tanken & Laden",
             "namen": ["fahrtenbuch", "tanken", "laden", "fahrten"],
             "woerter": ["fahrtenbuch", "^tank", "tankbeleg", "tankquittung", "ladekarte", "ladevorgang", "ladesaeule",
                         "ladestation", "kilometerstand"],
             "domains": ["aral", "shell", "esso", "jet.de", "totalenergies", "ionity", "maingau", "chargemap",
                         "plugsurfing", "elli.eco"]},
            {"key": "bussgeld", "name": "Bußgelder & Parken", "namen": ["bussgeld", "bussgelder", "parken"],
             "woerter": ["bussgeld", "strafzettel", "knoellchen", "verwarnung", "anhoerungsbogen", "parkticket",
                         "=parken", "=maut", "vignette"]},
            {"key": "fahrrad", "name": "Fahrräder", "namen": ["fahrrad", "fahrraeder", "bike", "bikes"],
             "woerter": ["fahrrad", "=e bike", "ebike", "pedelec", "=bike"]},
        ],
    },
    {
        "key": "gesundheit", "nr": 7, "name": "Gesundheit", "icon": "mdi:heart-pulse", "kern": (DRIVE,),
        "namen": ["gesundheit", "medizin", "medizinisches", "arzt", "aerzte", "krankenkasse", "health"],
        "woerter": [
            "gesundheit", "arzt", "aerzt", "praxis", "klinik", "krankenhaus", "krankenkasse", "krankenversicherung",
            "rezept", "befund", "=labor", "laborwerte", "blutbild", "attest", "arztbrief", "entlassbrief",
            "^physio", "ergotherapie", "logopaedie", "heilpraktiker", "apotheke", "medikament", "medikation",
            "^impf", "brille", "optiker", "kontaktlinsen", "hoergeraet", "^zahn", "heil und kostenplan", "=kur",
            "kurantrag", "^reha", "^pflege", "arbeitsunfaehig", "krankmeldung", "=au", "au bescheinigung",
            "diabetes", "insulin", "dexcom", "blutzucker", "=hba1c", "=mrt", "roentgen", "ultraschall",
            "op bericht", "=dak", "=tk", "techniker krankenkasse", "=aok", "barmer", "=ikk", "=bkk", "knappschaft",
            "=hkk", "patientenakte", "=epa", "leistungsauskunft", "patientenquittung", "bonusheft", "vorsorge",
            "gesundheitskarte", "=covid", "corona test",
        ],
        "nicht": ["kochrezept", "backrezept", "rezeptsammlung", "rezeptideen", "chefkoch", "zahnrad", "zahnbuerste",
                  "pflegeleicht", "rasenpflege", "gartenpflege", "autopflege", "praxisanleitung", "praxistipp",
                  "altersvorsorge", "vorsorgevollmacht", "brillenetui"],
        "domains": ["dak.de", "tk.de", "aok", "barmer.de", "ikk", "bkk", "knappschaft.de", "hkk.de", "bitmarck.de",
                    "doctolib", "jameda", "apotheke", "docmorris", "shop-apotheke", "medpex", "dexcom", "diabeloop",
                    "yourloops", "abbott", "libreview", "fielmann", "apollo.de", "kind.com", "zavamed", "teleclinic"],
        "unter": [
            {"key": "kasse", "name": "Krankenkasse", "namen": ["krankenkasse", "kasse", "krankenversicherung"],
             "woerter": ["krankenkasse", "krankenversicherung", "=dak", "=tk", "=aok", "barmer", "=ikk", "=bkk",
                         "knappschaft", "=hkk", "leistungsauskunft", "patientenquittung", "bonusheft",
                         "beitragsbescheinigung", "versichertenkarte", "gesundheitskarte", "=epa", "patientenakte"],
             "domains": ["dak.de", "tk.de", "aok", "barmer.de", "ikk", "bkk", "knappschaft.de", "hkk.de",
                         "bitmarck.de"]},
            {"key": "aerzte", "name": "Ärzte & Befunde", "mail": "Ärzte & Termine",
             "namen": ["aerzte", "arzt", "befunde", "befund", "arztbriefe"],
             "woerter": ["arzt", "aerzt", "praxis", "befund", "=labor", "laborwerte", "blutbild", "arztbrief", "attest",
                         "=mrt", "roentgen", "ultraschall", "klinik", "krankenhaus", "entlass", "op bericht", "^zahn",
                         "brille", "optiker"],
             "domains": ["doctolib", "jameda", "teleclinic", "fielmann", "apollo.de"]},
            {"key": "rezepte", "name": "Rezepte & Medikamente", "mail": "Rezepte & Apotheke",
             "namen": ["rezepte", "medikamente", "apotheke"],
             "woerter": ["rezept", "medikament", "medikation", "apotheke", "insulin", "dexcom"],
             "domains": ["apotheke", "docmorris", "shop-apotheke", "medpex", "dexcom", "zavamed"]},
            {"key": "krankmeldungen", "name": "Krankmeldungen", "namen": ["krankmeldungen", "krankmeldung", "au"],
             "woerter": ["arbeitsunfaehig", "krankmeldung", "=au", "au bescheinigung"]},
            {"key": "therapie", "name": "Therapien & Reha", "namen": ["therapie", "therapien", "reha"],
             "woerter": ["^physio", "ergotherapie", "logopaedie", "^reha", "=kur", "kurantrag", "heilpraktiker",
                         "osteopath"]},
        ],
    },
    {
        "key": "familie", "nr": 8, "name": "Familie", "mail": "Familie & Schule", "icon": "mdi:account-group-outline",
        "kern": (DRIVE,),
        "namen": ["familie", "family", "kinder", "familiensachen"],
        "woerter": [
            "familie", "^kinder", "=kind", "=baby", "schwangerschaft", "=geburt", "hochzeit", "heirat", "taufe",
            "kommunion", "konfirmation", "firmung", "schule", "grundschule", "gymnasium", "realschule",
            "gesamtschule", "werkrealschule", "=kita", "kindergarten", "=hort", "tagesmutter", "elterngeld",
            "elternzeit", "kindergeld", "familienkasse", "unterhalt", "studium", "=uni", "universitaet", "hochschule",
            "abitur", "klassenfahrt", "nachhilfe", "musikschule", "ferienbetreuung", "elternbrief", "elternabend",
            "stundenplan", "schulzeugnis", "halbjahreszeugnis", "jahreszeugnis", "u heft",
        ],
        "schwach": ["zeugnis", "geburtstag", "einladung"],
        "nicht": ["kindle", "fahrschule", "arbeitszeugnis", "zwischenzeugnis", "dienstzeugnis", "kinderarzt",
                  "kinderreisepass"],
        "domains": ["schulmanager", "sdui", "itslearning", "moodle", "webuntis", "untis", "edupage", "elternportal",
                    "schule", "kita", "familienkasse", "kindergeld"],
        "unter": [
            {"key": "schule", "name": "Schule & Kita", "namen": ["schule", "kita", "kindergarten", "schulsachen"],
             "woerter": ["schule", "=kita", "kindergarten", "=hort", "zeugnis", "klassenfahrt", "nachhilfe",
                         "elternbrief", "elternabend", "stundenplan", "abitur", "gymnasium", "realschule", "grundschule",
                         "musikschule", "ferienbetreuung"],
             "domains": ["schulmanager", "sdui", "itslearning", "moodle", "webuntis", "untis", "edupage",
                         "elternportal", "schule", "kita"]},
            {"key": "kinder", "name": "Kinder & Elterngeld", "namen": ["kinder", "elterngeld", "kindergeld"],
             "woerter": ["kindergeld", "elterngeld", "elternzeit", "familienkasse", "unterhalt", "=baby", "=geburt",
                         "u heft", "schwangerschaft"],
             "domains": ["familienkasse", "kindergeld"]},
            {"key": "feiern", "name": "Feiern & Anlässe", "namen": ["feiern", "feste", "anlaesse"],
             "woerter": ["hochzeit", "taufe", "kommunion", "konfirmation", "firmung", "geburtstag", "=feier",
                         "jubilaeum"]},
            {"key": "studium", "name": "Studium & Ausbildung", "namen": ["studium", "uni", "ausbildung"],
             "woerter": ["studium", "=uni", "universitaet", "hochschule", "semester", "immatrikulation", "bafoeg"]},
        ],
    },
    {
        "key": "arbeit", "nr": 9, "name": "Arbeit & Beruf", "icon": "mdi:briefcase-outline", "kern": (DRIVE,),
        "namen": ["arbeit", "beruf", "job", "karriere", "work", "firma"],
        "woerter": [
            "=arbeit", "^arbeitgeber", "arbeitnehmer", "=beruf", "^beruflich", "=job", "=jobs", "jobwechsel",
            "gehalt", "^lohn", "entgelt", "verdienstbescheinigung", "arbeitsvertrag", "aenderungsvertrag",
            "aufhebungsvertrag", "bewerbung", "lebenslauf", "anschreiben", "arbeitszeugnis", "zwischenzeugnis",
            "dienstzeugnis", "fortbildung", "weiterbildung", "schulung", "seminar", "zertifikat", "ausbildung",
            "praktikum", "dienstreise", "reisekosten", "spesen", "firmenwagen", "dienstwagen", "vermoegenswirksam",
            "=vwl", "zeiterfassung", "urlaubsantrag", "arbeitszeit", "homeoffice", "betriebsrat", "gewerkschaft",
        ],
        "nicht": ["arbeitsunfaehig", "lohnsteuer", "hausarbeit", "facharbeit", "seminararbeit", "bachelorarbeit",
                  "masterarbeit", "abschlussarbeit", "arbeitsagentur", "arbeitslos", "entgeltumwandlung",
                  "entgelte", "entgeltinformation", "entgeltaufstellung"],
        "domains": ["personio", "datev", "stepstone", "xing.com", "indeed", "workday", "successfactors", "kununu",
                    "softgarden", "jobware", "monster.de"],
        "unter": [
            {"key": "gehalt", "name": "Gehalt & Abrechnungen", "namen": ["gehalt", "lohn", "abrechnungen",
                                                                         "gehaltsabrechnungen"],
             "woerter": ["gehalt", "^lohn", "entgelt", "verdienstbescheinigung", "vermoegenswirksam", "=vwl"],
             "domains": ["datev", "personio"]},
            {"key": "vertrag", "name": "Verträge & Zeugnisse", "namen": ["vertraege", "zeugnisse", "arbeitsvertrag"],
             "woerter": ["arbeitsvertrag", "aenderungsvertrag", "aufhebungsvertrag", "arbeitszeugnis",
                         "zwischenzeugnis", "dienstzeugnis", "kuendigung", "^arbeitgeber"]},
            {"key": "bewerbung", "name": "Bewerbungen", "namen": ["bewerbungen", "bewerbung"],
             "woerter": ["bewerbung", "lebenslauf", "anschreiben", "=cv"],
             "domains": ["stepstone", "indeed", "xing.com", "softgarden", "jobware", "monster.de"]},
            {"key": "weiterbildung", "name": "Weiterbildung & Zertifikate",
             "namen": ["weiterbildung", "fortbildung", "zertifikate", "schulungen"],
             "woerter": ["fortbildung", "weiterbildung", "schulung", "seminar", "zertifikat", "lehrgang"]},
            {"key": "reisekosten", "name": "Reisekosten", "namen": ["reisekosten", "spesen", "dienstreisen"],
             "woerter": ["dienstreise", "reisekosten", "spesen"]},
        ],
    },
    {
        "key": "behoerden", "nr": 10, "name": "Behörden & Dokumente", "mail": "Behörden",
        "icon": "mdi:card-account-details-outline", "kern": (DRIVE,),
        "namen": ["behoerden", "behoerde", "aemter", "amt", "dokumente", "urkunden", "ausweise", "papiere",
                  "persoenliche dokumente", "wichtige dokumente", "wichtiges"],
        "woerter": [
            "behoerde", "=amt", "^amts", "amtlich", "landratsamt", "buergeramt", "standesamt", "ordnungsamt",
            "einwohnermeldeamt", "jugendamt", "sozialamt", "bauamt", "versorgungsamt", "ausweis", "personalausweis",
            "reisepass", "=pass", "^passbild", "passfoto", "fuehrerschein", "geburtsurkunde", "heiratsurkunde",
            "sterbeurkunde", "urkunde", "stammbuch", "meldebescheinigung", "ummeldung", "gemeinde", "stadtverwaltung",
            "rathaus", "=rente", "deutsche rentenversicherung", "=drv", "renteninformation", "rentenbescheid",
            "rentenantrag", "versicherungsverlauf", "sozialversicherung", "jobcenter", "arbeitsagentur",
            "agentur fuer arbeit", "wohngeld", "bafoeg", "amtsgericht", "landgericht", "=gericht", "=klage",
            "anwalt", "rechtsanwalt", "vollmacht", "vorsorgevollmacht", "patientenverfuegung", "betreuungsverfuegung",
            "testament", "=erbe", "erbschaft", "erbschein", "nachlass", "wahlbenachrichtigung", "briefwahl", "=zoll",
            "aufenthalt", "einbuergerung",
        ],
        "nicht": ["passwort", "kompass", "passend", "impfpass", "bordpass"],
        "domains": ["deutsche-rentenversicherung.de", "drv-bund.de", "bund.de", "service-bw.de", "bw.de",
                    "arbeitsagentur.de", "jobcenter", "zoll.de", "polizei", "justiz", "notar", "landratsamt",
                    "gemeinde", "rathaus", "buergerservice", "stadt", "ihk.de", "rentenservice"],
        "unter": [
            {"key": "ausweise", "name": "Ausweise & Urkunden", "namen": ["ausweise", "urkunden", "papiere"],
             "woerter": ["ausweis", "personalausweis", "reisepass", "=pass", "fuehrerschein", "urkunde",
                         "geburtsurkunde", "heiratsurkunde", "stammbuch", "sozialversicherungsausweis", "passfoto"]},
            {"key": "rente", "name": "Rente", "namen": ["rente", "renten", "rentenversicherung"],
             "woerter": ["=rente", "deutsche rentenversicherung", "=drv", "renteninformation", "rentenbescheid",
                         "rentenantrag", "versicherungsverlauf"],
             "domains": ["deutsche-rentenversicherung.de", "drv-bund.de", "rentenservice"]},
            {"key": "recht", "name": "Recht & Vorsorge", "namen": ["recht", "vorsorge", "anwalt", "testament"],
             "woerter": ["anwalt", "rechtsanwalt", "=gericht", "amtsgericht", "landgericht", "notar", "vollmacht",
                         "vorsorgevollmacht", "patientenverfuegung", "betreuungsverfuegung", "testament", "nachlass",
                         "erbschein", "=klage"]},
            {"key": "gemeinde", "name": "Gemeinde & Ämter", "namen": ["gemeinde", "aemter", "stadt"],
             "woerter": ["gemeinde", "rathaus", "landratsamt", "buergeramt", "meldebescheinigung", "ummeldung",
                         "standesamt", "wahlbenachrichtigung", "briefwahl", "=zoll", "jobcenter", "arbeitsagentur",
                         "wohngeld"],
             "domains": ["service-bw.de", "bw.de", "zoll.de", "gemeinde", "rathaus", "buergerservice", "landratsamt"]},
        ],
    },
    {
        "key": "einkaeufe", "nr": 11, "name": "Einkäufe & Garantien", "mail": "Einkäufe & Bestellungen",
        "icon": "mdi:cart-outline", "kern": (DRIVE,),
        "namen": ["einkaeufe", "einkauf", "rechnungen", "belege", "quittungen", "garantien", "kaeufe", "bestellungen",
                  "anleitungen", "handbuecher", "shopping"],
        "woerter": [
            "garantie", "gewaehrleistung", "bedienungsanleitung", "betriebsanleitung", "montageanleitung",
            "gebrauchsanweisung", "benutzerhandbuch", "kassenbon", "kaufbeleg", "lieferschein", "bestellbestaetigung", "auftragsbestaetigung",
            "versandbestaetigung", "retoure", "ruecksendung", "reklamation", "amazon", "=ebay", "=otto", "zalando",
            "mediamarkt", "media markt", "saturn", "=ikea", "=obi", "hornbach", "=toom", "conrad", "reichelt",
            "alternate", "notebooksbilliger", "cyberport", "=lidl", "=aldi", "kaufland", "rossmann", "tchibo",
            "galaxus", "=temu", "aliexpress", "kleinanzeigen", "thomann", "=dhl", "=hermes", "=dpd", "=gls", "=ups",
        ],
        "schwach": ["rechnung", "quittung", "=bon", "beleg", "bestellung", "lieferung", "kaufvertrag", "anleitung",
                    "handbuch", "=manual", "datenblatt"],
        "nicht": ["berechnung", "abbuchung", "belegung", "mietvertrag"],
        "domains": [
            "amazon", "ebay", "otto.de", "zalando", "mediamarkt", "saturn", "ikea", "obi.de", "hornbach", "bauhaus",
            "toom", "conrad", "reichelt", "alternate", "notebooksbilliger", "cyberport", "galaxus", "temu",
            "aliexpress", "shein", "tchibo", "lidl", "aldi", "kaufland", "dm.de", "rossmann", "idealo", "dhl",
            "hermes", "dpd", "gls-pakete", "gls-group", "ups.com", "fedex", "kleinanzeigen", "vinted", "etsy",
            "thomann", "bonprix", "aboutyou", "decathlon", "baur", "lidl.de", "kaufland.de", "manomano", "bol.com",
        ],
        "unter": [
            {"key": "belege", "name": "Rechnungen & Belege", "mail": "Rechnungen",
             "namen": ["rechnungen", "belege", "quittungen", "kassenbons"],
             "woerter": ["rechnung", "quittung", "kassenbon", "=bon", "beleg", "kaufbeleg", "lieferschein",
                         "auftragsbestaetigung"]},
            {"key": "bestellungen", "name": "Bestellungen & Versand", "nur": GMAIL,
             "namen": ["bestellungen", "versand", "pakete"],
             "woerter": ["bestellung", "versand", "lieferung", "sendung", "paket", "zustellung"],
             "domains": ["amazon", "dhl", "hermes", "dpd", "gls-pakete", "gls-group", "ups.com", "fedex"]},
            {"key": "garantien", "name": "Garantien", "namen": ["garantien", "garantie", "gewaehrleistung"],
             "woerter": ["garantie", "gewaehrleistung", "reklamation", "retoure", "ruecksendung"]},
            {"key": "anleitungen", "name": "Anleitungen & Handbücher", "nur": DRIVE,
             "namen": ["anleitungen", "handbuecher", "bedienungsanleitungen", "manuals"],
             "woerter": ["anleitung", "bedienungsanleitung", "handbuch", "=manual", "betriebsanleitung",
                         "montageanleitung", "gebrauchsanweisung", "datenblatt", "quickstart", "quick start",
                         "user guide", "benutzerhandbuch"]},
        ],
    },
    {
        "key": "reisen", "nr": 12, "name": "Reisen & Freizeit", "icon": "mdi:airplane",
        "namen": ["reisen", "reise", "urlaub", "urlaube", "freizeit", "travel", "ferien", "hobbys", "hobby"],
        "woerter": [
            "=reise", "=reisen", "^reiseplan", "reiseunterlagen", "urlaub", "^ferienw", "ferienhaus", "^flug",
            "boardingpass", "bordkarte", "=hotel", "hotelbuchung", "buchungsbestaetigung", "reisebestaetigung",
            "camping", "kreuzfahrt", "mietwagen", "bahnticket", "zugticket", "=bahn", "=ticket", "=tickets",
            "eintrittskarte", "konzert", "festival", "freizeitpark", "europapark", "europa park", "=hobby",
            "=hobbys", "^sport", "sportverein", "=verein", "angeln", "=jagd", "skiurlaub", "wandern",
        ],
        "schwach": ["=ferien", "buchung", "ausflug"],
        "nicht": ["abbuchung", "transport", "reiseversicherung", "reiseruecktritt", "reisekosten", "dienstreise",
                  "kinderreisepass", "reisepass"],
        "domains": ["booking.com", "airbnb", "expedia", "lufthansa", "eurowings", "ryanair", "easyjet", "condor",
                    "tuifly", "tui.com", "tui.de", "bahn.de", "deutschebahn", "flixbus", "flix.de", "hrs.de",
                    "trivago", "holidaycheck", "fewo-direkt", "hometogo", "eventim", "ticketmaster", "reservix",
                    "europapark", "europa-park", "getyourguide", "omio", "opodo", "check24-urlaub"],
        "unter": [
            {"key": "reisen", "name": "Reisen", "namen": ["reisen", "reise", "urlaub", "urlaube"],
             "woerter": ["=reise", "=reisen", "urlaub", "^ferienw", "ferienhaus", "^flug", "boardingpass", "bordkarte",
                         "=hotel", "hotelbuchung", "camping", "kreuzfahrt", "mietwagen", "bahnticket", "zugticket",
                         "reiseunterlagen", "reisebestaetigung", "buchungsbestaetigung"],
             "domains": ["booking.com", "airbnb", "expedia", "lufthansa", "eurowings", "ryanair", "easyjet", "condor",
                         "tuifly", "tui.com", "tui.de", "bahn.de", "deutschebahn", "flixbus", "hrs.de", "trivago",
                         "holidaycheck", "fewo-direkt", "hometogo", "omio", "opodo"]},
            {"key": "tickets", "name": "Tickets & Events", "namen": ["tickets", "events", "konzerte"],
             "woerter": ["=ticket", "=tickets", "eintrittskarte", "konzert", "festival", "freizeitpark", "europapark",
                         "europa park", "=kino", "theater"],
             "domains": ["eventim", "ticketmaster", "reservix", "europapark", "europa-park", "getyourguide"]},
            {"key": "hobbys", "name": "Hobbys & Sport", "namen": ["hobbys", "hobby", "sport", "verein"],
             "woerter": ["=hobby", "=hobbys", "^sport", "sportverein", "=verein", "angeln", "=jagd", "wandern",
                         "training"]},
        ],
    },
    {
        "key": "medien", "nr": 13, "name": "Fotos & Medien", "icon": "mdi:image-multiple-outline", "nur": DRIVE,
        "namen": ["fotos", "foto", "bilder", "medien", "photos", "pictures", "media", "videos", "musik"],
        "woerter": [
            "^foto", "fotos", "^bilder", "=photo", "=photos", "=pictures", "^video", "=film", "=filme", "^musik",
            "=music", "hoerbuch", "podcast", "kamera", "=camera", "=dcim", "screenshot", "wallpaper",
            "hintergrundbild",
        ],
        "nicht": ["fotovoltaik", "passfoto", "fotokopie", "bilderrahmen", "videoueberwachung", "musikschule"],
        "endungen": {
            "fotos": ["jpg", "jpeg", "png", "heic", "heif", "gif", "bmp", "tif", "tiff", "raw", "cr2", "cr3", "nef",
                      "arw", "dng", "webp", "orf", "rw2"],
            "videos": ["mp4", "mov", "avi", "mkv", "m4v", "3gp", "wmv", "mpg", "mpeg", "mts", "m2ts"],
            "musik": ["mp3", "m4a", "flac", "wav", "aac", "ogg", "wma", "opus", "aiff"],
        },
        "unter": [
            {"key": "fotos", "name": "Fotos", "namen": ["fotos", "bilder", "photos", "pictures"],
             "woerter": ["^foto", "fotos", "^bilder", "=photo", "=photos", "kamera", "=camera", "=dcim", "screenshot"]},
            {"key": "videos", "name": "Videos", "namen": ["videos", "filme"],
             "woerter": ["^video", "=film", "=filme"]},
            {"key": "musik", "name": "Musik & Audio", "namen": ["musik", "audio", "hoerbuecher"],
             "woerter": ["^musik", "=music", "hoerbuch", "podcast"]},
        ],
    },
    {
        "key": "technik", "nr": 14, "name": "Technik & IT", "mail": "Konten & Technik", "icon": "mdi:laptop",
        "namen": ["technik", "=it", "computer", "edv", "software", "tech", "pc"],
        "woerter": [
            "software", "lizenz", "license", "lizenzschluessel", "datensicherung", "=backup", "^backups", "router",
            "fritzbox", "fritz box", "=nas", "synology", "server", "netzwerk", "=wlan", "home assistant",
            "homeassistant", "smarthome", "smart home", "esphome", "zigbee", "tasmota", "shelly", "homematic",
            "raspberry", "arduino", "programmierung", "quellcode", "=code", "=script", "^skript", "=config",
            "konfiguration", "treiber", "firmware", "=windows", "=linux", "=macos", "=computer", "=pc", "drucker",
            "github", "docker", "portainer", "=vpn", "wireguard", "passkey", "zwei faktor", "=2fa",
        ],
        "schwach": ["programm", "=update", "=app", "=apps"],
        "nicht": ["barcode", "qr code", "dresscode", "wahlprogramm", "programmheft", "fernsehprogramm"],
        "domains": ["github.com", "gitlab", "synology", "home-assistant.io", "nabucasa", "esphome", "microsoft",
                    "accounts.google.com", "google.com", "apple.com", "avm.de", "ubiquiti", "docker", "ionos",
                    "strato", "hetzner", "cloudflare", "letsencrypt", "anthropic", "openai", "1password", "enpass",
                    "bitwarden", "dropbox", "notion", "slack", "zoom.us", "samsung", "xiaomi", "tuya", "shelly",
                    "homematic", "tado", "netatmo", "ring.com", "eufy", "sonos", "philips-hue", "meethue",
                    "withings", "garmin", "fitbit", "duolingo", "adobe", "steam", "epicgames", "nintendo",
                    "playstation", "xbox", "twitch"],
        "unter": [
            {"key": "software", "name": "Software & Lizenzen", "mail": "Konten & Sicherheit",
             "namen": ["software", "lizenzen", "programme", "konten"],
             "woerter": ["software", "lizenz", "license", "lizenzschluessel", "installer", "=setup", "treiber",
                         "firmware", "passkey", "zwei faktor", "=2fa", "sicherheitswarnung", "anmeldung"],
             "domains": ["accounts.google.com", "microsoft", "apple.com", "adobe", "1password", "enpass", "bitwarden",
                         "dropbox"]},
            {"key": "smarthome", "name": "Smart Home", "namen": ["smart home", "smarthome", "home assistant"],
             "woerter": ["home assistant", "homeassistant", "smarthome", "smart home", "esphome", "zigbee", "tasmota",
                         "shelly", "=hue", "homematic"],
             "domains": ["home-assistant.io", "nabucasa", "esphome", "tuya", "shelly", "homematic", "tado",
                         "netatmo", "philips-hue", "meethue", "sonos", "ring.com", "eufy"]},
            {"key": "netzwerk", "name": "Netzwerk & NAS", "namen": ["netzwerk", "nas", "server", "heimnetz"],
             "woerter": ["router", "fritzbox", "fritz box", "=nas", "synology", "server", "netzwerk", "=wlan", "=vpn",
                         "wireguard"],
             "domains": ["synology", "avm.de", "ubiquiti", "ionos", "strato", "hetzner", "cloudflare"]},
            {"key": "sicherung", "name": "Sicherungen", "nur": DRIVE, "namen": ["sicherungen", "backups", "backup"],
             "woerter": ["=backup", "^backups", "datensicherung", "sicherungskopie"]},
        ],
    },
    {
        "key": "wissen", "nr": 15, "name": "Wissen & Vorlagen", "icon": "mdi:book-open-variant", "nur": DRIVE,
        "namen": ["wissen", "vorlagen", "templates", "formulare", "lernen"],
        "woerter": [
            "vorlage", "=template", "=templates", "formular", "checkliste", "tutorial", "=lernen", "=wissen",
            "notizen", "ebook", "=e book", "=buch", "^buecher", "kochrezept", "backrezept", "rezeptsammlung",
            "=kochen", "=backen", "chefkoch", "=rezepte",
            "zubereitung", "=salat", "=burger", "=brot", "spareribs", "=ribs", "pulled pork", "marinade", "=rub", "=rubs", "=grillen", "=bbq", "=dessert", "=kuchen", "=torte", "=suppe", "=auflauf", "=eintopf", "stockbrot", "sparerips", "mozzarella", "=pasta", "=nudeln", "=sosse", "=sauce",
        ],
        "schwach": ["muster"],
        "nicht": ["wiedervorlage", "backend"],
        "endungen": {"vorlagen": ["dotx", "xltx", "potx", "ott", "ots", "otp", "dot", "xlt"],
                     "lernen": ["epub", "mobi", "azw", "azw3"]},
        "unter": [
            {"key": "vorlagen", "name": "Vorlagen & Formulare", "namen": ["vorlagen", "formulare", "templates"],
             "woerter": ["vorlage", "=template", "=templates", "formular", "checkliste", "muster"]},
            {"key": "kochen", "name": "Kochen & Backen", "namen": ["kochen", "backen", "rezepte", "kochrezepte"],
             "woerter": ["kochrezept", "backrezept", "rezeptsammlung", "=kochen", "=backen", "chefkoch", "=rezepte",
                         "zubereitung", "=salat", "=burger", "=brot", "spareribs", "=ribs", "pulled pork", "marinade", "=rub", "=rubs", "=grillen", "=bbq", "=dessert", "=kuchen", "=torte", "=suppe", "=auflauf", "=eintopf", "stockbrot", "sparerips", "mozzarella", "=pasta", "=nudeln", "=sosse", "=sauce"]},
            {"key": "lernen", "name": "Lernen & Bücher", "namen": ["lernen", "buecher", "ebooks", "wissen"],
             "woerter": ["ebook", "=e book", "=buch", "^buecher", "tutorial", "=lernen"]},
        ],
    },
    {
        "key": "newsletter", "nr": 16, "name": "Newsletter & Werbung", "icon": "mdi:email-newsletter", "nur": GMAIL,
        "namen": ["newsletter", "werbung", "angebote", "marketing", "promotions"],
        "woerter": ["newsletter", "=angebot", "=angebote", "rabatt", "=sale", "gutschein", "=deal", "=deals",
                    "black friday", "cyber monday", "=aktion", "jetzt sparen", "nur heute", "=prozent", "gewinnspiel"],
        "domains": ["newsletter", "news.", "mailing", "facebookmail.com", "instagram.com", "linkedin.com",
                    "twitter.com", "x.com", "pinterest", "tiktok", "xing.com", "youtube.com", "reddit"],
        "unter": [
            {"key": "social", "name": "Soziale Netzwerke", "namen": ["social", "soziale netzwerke"],
             "woerter": ["facebook", "instagram", "linkedin", "twitter", "pinterest", "tiktok", "youtube"],
             "domains": ["facebookmail.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "pinterest",
                         "tiktok", "youtube.com", "reddit"]},
        ],
    },
    {
        "key": "persoenlich", "nr": 17, "name": "Persönlich", "icon": "mdi:account-heart-outline", "nur": GMAIL,
        "namen": ["persoenlich", "privat", "freunde", "bekannte"],
        "woerter": ["=privat", "persoenlich", "freunde", "=einladung"],
        "domains": [],
        "unter": [],
    },
    {
        "key": "archiv", "nr": 98, "name": "Archiv", "icon": "mdi:archive-outline",
        "namen": ["archiv", "archive", "alt", "alte", "old", "erledigt"],
        "woerter": ["#archiv", "#=archive", "#=alt", "#=alte", "#=old", "#ehemalig", "#=erledigt", "#historie"],
        "unter": [],
    },
]

# Absender mit privaten Postfächern: ohne anderen Treffer → „Persönlich“
PRIVATE_POSTFAECHER = (
    "gmail.com", "googlemail.com", "web.de", "gmx.de", "gmx.net", "gmx.at", "gmx.ch", "t-online.de", "yahoo.com",
    "yahoo.de", "outlook.com", "outlook.de", "hotmail.com", "hotmail.de", "live.com", "live.de", "icloud.com",
    "me.com", "mac.com", "freenet.de", "arcor.de", "posteo.de", "mailbox.org", "aol.com", "online.de", "magenta.de",
    "protonmail.com", "proton.me", "mail.de", "email.de", "kabelmail.de",
)

# Belegwörter in Betreffzeilen: dann ist eine Mail mit Abmeldelink trotzdem kein Newsletter
TRANSAKTION = re.compile(
    r"rechnung|bestell|versand|lieferung|zustellung|zahlung|ueberweisung|kontoauszug|vertrag|termin|bestaetigung|"
    r"buchung|ticket|passwort|sicherheit|anmeldung|code|beitrag|abrechnung|police|bescheid|mahnung"
)
NEWSLETTER_BETREFF = re.compile(
    r"newsletter|angebot|rabatt|\bsale\b|gutschein|\bdeals?\b|black friday|cyber monday|\baktion|jetzt sparen|"
    r"nur heute|gewinnspiel|% ?(?:auf|rabatt|reduziert)|\d+ ?%"
)

# Ordner, die nie zum Auflösen angeboten werden (Systemordner von DSM und Synology Drive)
SYSTEM_PRAEFIXE = ("#", "@", ".")
QUARANTAENE = "_Duplikate"
# Unklares landet im Eingang in diesem Unterordner: „00 Eingang“ ist der Import-Ordner von peBs Assistent, und der lässt
# Ordner mit „_“ vorne liegen – sonst würde er jeden Ordner mit Unklarem als ein Dokument importieren.
UNSORTIERT = "_Unsortiert"
MUELL_DATEIEN = {".ds_store", "thumbs.db", "desktop.ini", "ehthumbs.db", ".localized"}
# Namen, die wahrscheinlich ein Dienst nutzt (nur Warnung, die Auswahl bleibt möglich)
DIENST_NAMEN = re.compile(r"paperless|consume|immich|docker|portainer|hyper.?backup|^_?backups?$|surveillance|"
                          r"homeassistant|home.?assistant.?config|syncthing|nextcloud|plex|jellyfin|emby",
                          re.IGNORECASE)


# ---------------------------------------------------------------- Text

_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ẞ": "Ss"})
_NICHT_ALNUM = re.compile(r"[^a-z0-9]+")
_JAHR = re.compile(r"(?<!\d)(19[89]\d|20[0-4]\d)(?!\d)")


def norm(text: str) -> str:
    """„Kontoauszug_Sparda-2023.PDF“ → „kontoauszug sparda 2023 pdf“ (Binnenmajuskeln bleiben zusammen: „PayPal“)."""
    t = str(text or "").translate(_UMLAUTE)
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"([a-z])(\d)", r"\1 \2", t)
    t = re.sub(r"(\d)([a-z])", r"\1 \2", t)
    return _NICHT_ALNUM.sub(" ", t).strip()


def jahre(text: str) -> list[int]:
    return [int(j) for j in _JAHR.findall(str(text or ""))]


def endung(name: str) -> str:
    _stamm, punkt, ext = str(name or "").rpartition(".")
    return ext.lower() if punkt and _stamm and len(ext) <= 5 else ""


def ohne_endung(name: str) -> str:
    stamm, punkt, ext = str(name or "").rpartition(".")
    return stamm if punkt and stamm and len(ext) <= 5 else str(name or "")


# ---------------------------------------------------------------- Stichwörter übersetzen

@dataclass
class Muster:
    """Übersetzte Stichwortliste: genaue Wörter, Wortanfänge, Teilwörter und Wortfolgen."""

    genau: dict[str, str] = field(default_factory=dict)
    anfang: re.Pattern[str] | None = None
    teil: re.Pattern[str] | None = None
    nicht: re.Pattern[str] | None = None
    nur_name: set[str] = field(default_factory=set)

    @classmethod
    def aus(cls, woerter: list[str], nicht: list[str] | None = None) -> Muster:
        m = cls()
        anfaenge: list[str] = []
        teile: list[str] = []
        for roh in woerter:
            w = roh
            name_nur = w.startswith("#")
            if name_nur:
                w = w[1:]
            art = w[0] if w[:1] in "=^" else ""
            wort = w[1:] if art else w
            wort = " ".join(norm(wort).split()) if wort.strip() else ""
            if not wort:
                continue
            schluessel = ("=" if art == "=" else "^" if art == "^" else "~") + wort
            if name_nur:
                m.nur_name.add(schluessel)
            if art == "=":
                m.genau[wort] = schluessel
            elif art == "^":
                anfaenge.append(wort)
            else:
                teile.append(wort)
        # Vorausschau statt Verbrauch: überlappende Stichwörter zählen alle („kfz versicherung“ und „versicherung“)
        if anfaenge:
            m.anfang = re.compile(r"(?<![^ ])(?=(" + "|".join(sorted(map(re.escape, set(anfaenge)), key=len,
                                                                       reverse=True)) + "))")
        if teile:
            m.teil = re.compile("(?=(" + "|".join(sorted(map(re.escape, set(teile)), key=len, reverse=True)) + "))")
        if nicht:
            ns = [norm(n.lstrip("^=")) for n in nicht if norm(n.lstrip("^="))]
            if ns:
                m.nicht = re.compile("|".join(sorted(map(re.escape, set(ns)), key=len, reverse=True)))
        return m

    def treffer(self, text: str, woerter: set[str] | None = None, ist_name: bool = False) -> set[str]:
        """Getroffene Stichwörter (als Schlüssel „=wort“, „^wort“, „~wort“) im normalisierten Text."""
        if not text:
            return set()
        if woerter is None:
            woerter = set(text.split())
        aus: set[str] = set()
        for wort in woerter:
            s = self.genau.get(wort)
            if s and not self._ausgeschlossen(wort):
                aus.add(s)
        # Wortfolgen aus genauen Wörtern („=1 1“, „=e bike“)
        for wort, s in self.genau.items():
            if " " in wort and f" {wort} " in f" {text} ":
                aus.add(s)
        for regex, praefix in ((self.anfang, "^"), (self.teil, "~")):
            if regex is None:
                continue
            for t in regex.finditer(text):
                start = t.start(1)
                anfang = text.rfind(" ", 0, start) + 1
                ende = text.find(" ", t.end(1))
                umgebung = text[anfang:ende if ende >= 0 else len(text)]
                if self._ausgeschlossen(umgebung if " " not in t.group(1) else t.group(1)):
                    continue
                aus.add(praefix + t.group(1))
        if not ist_name and self.nur_name:
            aus -= self.nur_name
        return aus

    def _ausgeschlossen(self, wort: str) -> bool:
        return bool(self.nicht and self.nicht.search(wort))


def _domain_passt(domain: str, muster: str) -> bool:
    if not domain or not muster:
        return False
    if muster.endswith("."):  # „news.“ = Unterdomain, die so beginnt
        return domain.startswith(muster) or f".{muster}" in f".{domain}"
    if "." in muster:
        return domain == muster or domain.endswith("." + muster)
    teile = re.split(r"[.\-]", domain)
    return any(t.startswith(muster) for t in teile[:-1] or teile)


# ---------------------------------------------------------------- Kategorien übersetzen


@dataclass
class Unter:
    key: str
    name: str
    mail: str
    muster: Muster
    domains: tuple[str, ...]
    namen: tuple[str, ...]
    nur: str | None


@dataclass
class Kategorie:
    key: str
    nr: int
    name: str
    mail: str
    icon: str
    beschreibung: str
    kern: tuple[str, ...]
    nur: str | None
    muster: Muster
    schwach: Muster
    domains: tuple[str, ...]
    namen: tuple[str, ...]
    endungen: dict[str, set[str]]
    unter: list[Unter]

    def anzeigename(self, ziel: str, nummern: bool) -> str:
        if ziel == GMAIL:
            return self.mail
        return f"{self.nr:02d} {self.name}" if nummern else self.name

    def gilt_fuer(self, ziel: str) -> bool:
        return self.nur in (None, ziel)

    def unter_fuer(self, ziel: str) -> list[Unter]:
        return [u for u in self.unter if u.nur in (None, ziel)]


def _uebersetzen() -> dict[str, Kategorie]:
    aus: dict[str, Kategorie] = {}
    for d in KATEGORIEN:
        nicht = d.get("nicht") or []
        unter = []
        for u in d.get("unter") or []:
            unter.append(Unter(
                key=u["key"], name=u["name"], mail=u.get("mail") or u["name"],
                muster=Muster.aus(u.get("woerter") or [], (u.get("nicht") or []) + nicht),
                domains=tuple(u.get("domains") or ()), namen=tuple(norm(n) for n in u.get("namen") or ()),
                nur=u.get("nur"),
            ))
        aus[d["key"]] = Kategorie(
            key=d["key"], nr=int(d["nr"]), name=d["name"], mail=d.get("mail") or d["name"], icon=d.get("icon") or "",
            beschreibung=d.get("beschreibung") or "", kern=tuple(d.get("kern") or ()), nur=d.get("nur"),
            muster=Muster.aus(d.get("woerter") or [], nicht), schwach=Muster.aus(d.get("schwach") or [], nicht),
            domains=tuple(d.get("domains") or ()), namen=tuple(norm(n.lstrip("=")) for n in d.get("namen") or ()),
            endungen={k: set(v) for k, v in (d.get("endungen") or {}).items()}, unter=unter,
        )
    return aus


KAT: dict[str, Kategorie] = _uebersetzen()
REIHENFOLGE: list[str] = [k["key"] for k in KATEGORIEN]


def kategorien(ziel: str) -> list[Kategorie]:
    return [KAT[k] for k in REIHENFOLGE if KAT[k].gilt_fuer(ziel)]


# ---------------------------------------------------------------- Bewerten

STARK = 1.0
SCHWACH = 0.4
DOMAIN = 2.5
ENDUNG = 0.6
GRENZE = 0.9   # ab hier gilt ein Text als eingeordnet
ABSTAND = 0.3  # so weit muss die beste Kategorie vor der zweiten liegen


@dataclass
class Einordnung:
    kat: str | None
    unter: str | None = None
    punkte: float = 0.0
    woerter: tuple[str, ...] = ()
    jahr: int | None = None

    @property
    def sicher(self) -> bool:
        return self.kat is not None


def _stichwort(s: str) -> str:
    return s[1:]


def bewerten(text: str, ziel: str, ist_name: bool = False, domain: str = "", ext: str = ""
             ) -> dict[str, tuple[float, set[str]]]:
    """Punkte je Kategorie für einen (schon normalisierten) Text, optional mit Absenderdomain und Dateiendung."""
    woerter = set(text.split()) if text else set()
    aus: dict[str, tuple[float, set[str]]] = {}
    for kat in kategorien(ziel):
        stark = kat.muster.treffer(text, woerter, ist_name)
        schwach = kat.schwach.treffer(text, woerter, ist_name) - stark
        punkte = min(3.0, STARK * len(stark) + SCHWACH * len(schwach))
        gefunden = {_stichwort(s) for s in stark | schwach}
        if domain and any(_domain_passt(domain, m) for m in kat.domains):
            punkte += DOMAIN
            gefunden.add("@" + domain)
        if ext and any(ext in endungen for endungen in kat.endungen.values()):
            punkte += ENDUNG
            gefunden.add("." + ext)
        if punkte > 0:
            aus[kat.key] = (punkte, gefunden)
    return aus


def beste(punkte: dict[str, tuple[float, set[str]]], grenze: float = GRENZE) -> tuple[str | None, float]:
    if not punkte:
        return None, 0.0
    reihe = sorted(punkte.items(), key=lambda kv: kv[1][0], reverse=True)
    erste, (p1, _w) = reihe[0]
    p2 = reihe[1][1][0] if len(reihe) > 1 else 0.0
    if p1 >= grenze and p1 - p2 >= ABSTAND:
        return erste, p1
    return None, p1


def unter_bewerten(text: str, kat: Kategorie, ziel: str, ist_name: bool = False, domain: str = "", ext: str = ""
                   ) -> str | None:
    woerter = set(text.split()) if text else set()
    punkte: dict[str, tuple[float, set[str]]] = {}
    for u in kat.unter_fuer(ziel):
        t = u.muster.treffer(text, woerter, ist_name)
        p = STARK * len(t)
        if domain and any(_domain_passt(domain, m) for m in u.domains):
            p += DOMAIN
        if ext and ext in kat.endungen.get(u.key, set()):
            p += ENDUNG
        if p > 0:
            punkte[u.key] = (p, set())
    key, _p = beste(punkte, grenze=0.6)
    return key


def einordnen(text: str, ziel: str, ist_name: bool = False, domain: str = "", ext: str = "",
              grenze: float = GRENZE) -> Einordnung:
    """Text (Datei-, Ordner-, Labelname oder Betreff) einer Kategorie und Unterkategorie zuordnen.

    Ein schwaches Wort allein reicht, wenn keine andere Kategorie etwas findet („Rechnung Fernseher“ → Einkäufe).
    """
    t = norm(text)
    punkte = bewerten(t, ziel, ist_name=ist_name, domain=domain, ext=ext)
    key, p = beste(punkte, grenze)
    if key is None and len(punkte) == 1 and p >= SCHWACH and not ist_name:
        key = next(iter(punkte))
    if key is None:
        return Einordnung(None, punkte=p)
    kat = KAT[key]
    unter = unter_bewerten(t, kat, ziel, ist_name=ist_name, domain=domain, ext=ext)
    jahr = None
    if key == "steuern":
        js = jahre(text)
        jahr = js[-1] if js else None
    return Einordnung(key, unter, p, tuple(sorted(punkte[key][1])), jahr)


def datei_einordnen(name: str, ziel: str = DRIVE) -> Einordnung:
    """Datei nach ihrem Namen einordnen; ohne Treffer zählt die Endung (Fotos, Videos, Musik, Vorlagen, E-Books)."""
    ext = endung(name)
    e = einordnen(ohne_endung(name), ziel, ext=ext)
    if e.sicher or not ext:
        return e
    for kat in kategorien(ziel):
        for unter, endungen in kat.endungen.items():
            if ext in endungen:
                return Einordnung(kat.key, unter, ENDUNG, ("." + ext,))
    return e


def mail_domain(absender: str) -> str:
    m = re.search(r"@([A-Za-z0-9.\-]+)", str(absender or ""))
    return m.group(1).lower().strip(".") if m else ""


def mail_einordnen(absender: str, betreff: str, abmeldelink: bool = False) -> Einordnung:
    """Mail nach Absenderdomain und Betreff einordnen; Newsletter erkennt der Abmeldelink ohne Belegwörter."""
    domain = mail_domain(absender)
    name = re.sub(r"<[^>]*>", " ", str(absender or ""))
    text = norm(f"{betreff} {name}")
    punkte = bewerten(text, GMAIL, domain=domain)
    betreff_n = norm(betreff)
    if abmeldelink and not TRANSAKTION.search(betreff_n):
        p, w = punkte.get("newsletter", (0.0, set()))
        punkte["newsletter"] = (p + 3.5, w | {"abmeldelink"})
    elif NEWSLETTER_BETREFF.search(betreff_n) and abmeldelink:
        p, w = punkte.get("newsletter", (0.0, set()))
        punkte["newsletter"] = (p + 1.0, w | {"werbung"})
    key, p = beste(punkte)
    if key is None and domain and any(domain == d or domain.endswith("." + d) for d in PRIVATE_POSTFAECHER):
        return Einordnung("persoenlich", None, 1.0, ("@" + domain,))
    if key is None:
        return Einordnung(None, punkte=p)
    kat = KAT[key]
    unter = unter_bewerten(text, kat, GMAIL, domain=domain)
    return Einordnung(key, unter, p, tuple(sorted(punkte[key][1])))


# ---------------------------------------------------------------- Namen vergleichen (zusammenführen oder Unterordner?)

_FUELLWOERTER = {"und", "u", "the", "der", "die", "das", "meine", "mein", "unsere", "unser", "von", "fuer", "zu",
                 "ordner", "folder", "dateien", "files", "neu", "neuer"}


def namens_tokens(name: str) -> list[str]:
    return [t for t in norm(ohne_endung(name) if "." in name[-6:] else name).split()
            if t not in _FUELLWOERTER and not (t.isdigit() and len(t) <= 2)]


def _erklaert(token: str, erklaerer: set[str]) -> bool:
    for e in erklaerer:
        if token == e:
            return True
        if min(len(token), len(e)) >= 4 and (token.startswith(e) or e.startswith(token)):
            return True
    return False


def gleichbedeutend(name: str, erklaerer: set[str]) -> bool:
    """Sagt der Name nichts, was das Ziel nicht schon sagt? („Versicherung“ → „02 Versicherungen“: ja)."""
    tokens = namens_tokens(name)
    if not tokens:
        return True
    return all(_erklaert(t, erklaerer) for t in tokens)


def erklaerer_fuer(kat_key: str, unter_key: str | None, leaf_name: str) -> set[str]:
    aus = set(namens_tokens(leaf_name))
    kat = KAT.get(kat_key)
    if kat:
        aus |= {t for n in kat.namen for t in n.split()}
        if unter_key:
            for u in kat.unter:
                if u.key == unter_key:
                    aus |= {t for n in u.namen for t in n.split()}
    return aus


# ---------------------------------------------------------------- Namen säubern

_UNGUELTIG = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def sauberer_name(name: str, ziel: str = DRIVE) -> str:
    """Ordner- bzw. Labelname ohne Zeichen, die Windows, Synology Drive oder Gmail nicht mögen."""
    n = _UNGUELTIG.sub(" ", str(name or ""))
    n = re.sub(r"\s+", " ", n).strip().strip(".")
    if ziel == GMAIL:
        n = n.replace("[", "(").replace("]", ")")
    return n[:120]


def sauberer_pfad(pfad: str, ziel: str = DRIVE) -> str:
    teile = [sauberer_name(t, ziel) for t in str(pfad or "").replace("\\", "/").split("/")]
    return "/".join(t for t in teile if t)
