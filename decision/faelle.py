"""Fallformat, Fragen und Prüfung für die Entscheidungs-Bench.

Ein Fall (eine Zeile JSONL): {"id", "art": "text"|"bild", "unklar": bool, "state", "labels"}.
`questions` wird nicht gespeichert: `lade` setzt sie aus `fragen_text()` bzw. `fragen_bild()`,
damit alle Fälle dieselben Fragen tragen. Ein Label `null` heißt: Die Frage wird nicht gewertet.
"""
import json

THEMEN = ["kuendigung", "erstattung", "angebot", "vertragsaenderung", "notfall",
          "beschwerde", "dokumente", "sonstiges", "unklar"]
TON_STUFEN = ["freundlich", "neutral", "verärgert", "droht mit Folgen (Anwalt, Aufsicht, Kündigung)"]
DOKUMENTE = ["rechnung", "kassenbon", "bescheinigung", "rezept", "screenshot", "unklar"]

THEMA_BESCHREIBUNG = {
    "kuendigung": "Will den bestehenden Vertrag ganz beenden",
    "erstattung": "Reicht Rechnungen oder Belege ein oder fragt nach einer Erstattung von Kosten",
    "angebot": "Möchte ein Angebot für einen neuen Vertrag (für sich oder andere)",
    "vertragsaenderung": "Will einen bestehenden Vertrag ändern (Adresse, Name, Konto, Zahlweise, Leistungen, "
                         "Personen, Laufzeit)",
    "notfall": "Akute Erkrankung oder Unfall, Behandlung oder Krankenhaus jetzt, braucht sofort Hilfe oder Zusage",
    "beschwerde": "Beschwert sich über Service, Bearbeitung, Erreichbarkeit oder eine Entscheidung",
    "dokumente": "Braucht eine Bescheinigung, einen Nachweis, eine Kopie oder ein anderes Dokument",
    "sonstiges": "Gehört zum Vertrag oder zur Betreuung, passt aber zu keinem der anderen Themen",
    "unklar": "Zwei Themen sind gleich stark, oder die Nachricht gehört gar nicht hierher",
}
DOKUMENT_BESCHREIBUNG = {
    "rechnung": "Rechnung eines Arztes, einer Klinik oder Praxis",
    "kassenbon": "Kassenbon, etwa aus Apotheke oder Geschäft",
    "bescheinigung": "Bescheinigung oder Bestätigung über einen Vertrag oder Schutz",
    "rezept": "Ärztliches Rezept oder Verordnung",
    "screenshot": "Bildschirmfoto, etwa einer Fehlermeldung",
    "unklar": "Leer, unlesbar oder keines der anderen Dokumente",
}


def fragen_text():
    return {
        "thema": {"type": "choice",
                  "instructions": "Worum geht es in dieser Nachricht an ein Maklerbüro für Krankenschutz im Ausland?",
                  "criteria": dict(THEMA_BESCHREIBUNG)},
        "dringend": {"type": "noul", "instructions": "Muss heute jemand reagieren?"},
        "ton": {"type": "score", "instructions": "Wie ist der Ton der Nachricht?", "criteria": list(TON_STUFEN)},
    }


def fragen_bild():
    return {
        "dokument": {"type": "choice", "instructions": "Was für ein Dokument zeigt das Bild?",
                     "criteria": dict(DOKUMENT_BESCHREIBUNG)},
        "betrag_hoch": {"type": "noul", "instructions": "Ist ein Betrag über 500 EUR ausgewiesen?"},
    }


def lade(pfad):
    """Liest eine JSONL-Datei und setzt die Fragen je Fallart."""
    alle = []
    with open(pfad, encoding="utf-8") as f:
        for zeile in f:
            if zeile.strip():
                fall = json.loads(zeile)
                fall["questions"] = fragen_bild() if fall.get("art") == "bild" else fragen_text()
                alle.append(fall)
    return alle


def _ist_bool_oder_none(x):
    return x is None or isinstance(x, bool)


def pruefe(fall):
    """Gibt eine Liste von Fehlern zurück; leer heißt gültig."""
    fehler = []
    if not str(fall.get("id", "")).strip():
        fehler.append("id fehlt")
    if not isinstance(fall.get("state"), str) or not fall["state"].strip():
        fehler.append("state leer")
    art = fall.get("art")
    if art not in ("text", "bild"):
        return fehler + [f"art {art!r} unbekannt"]
    fragen = fall.get("questions") or (fragen_text() if art == "text" else fragen_bild())
    for name, q in fragen.items():
        if q.get("type") == "choice" and "unklar" not in q.get("criteria", {}):
            fehler.append(f"Frage {name}: Option unklar fehlt")
    labels = fall.get("labels") or {}
    if art == "text":
        haupt, erlaubt = labels.get("thema"), THEMEN
        if not _ist_bool_oder_none(labels.get("dringend")):
            fehler.append("dringend muss true, false oder null sein")
        ton = labels.get("ton")
        if ton is not None and (isinstance(ton, bool) or not isinstance(ton, int) or not 0 <= ton < len(TON_STUFEN)):
            fehler.append(f"ton {ton!r} außerhalb 0–{len(TON_STUFEN) - 1}")
        fehlend = {"thema", "dringend", "ton"} - set(labels)
    else:
        haupt, erlaubt = labels.get("dokument"), DOKUMENTE
        if not _ist_bool_oder_none(labels.get("betrag_hoch")):
            fehler.append("betrag_hoch muss true, false oder null sein")
        fehlend = {"dokument", "betrag_hoch"} - set(labels)
    if fehlend:
        fehler.append(f"Labels fehlen: {sorted(fehlend)}")
    if haupt not in erlaubt:
        fehler.append(f"Label {haupt!r} unbekannt")
    if not isinstance(fall.get("unklar"), bool):
        fehler.append("unklar muss true oder false sein")
    elif fall["unklar"] != (haupt == "unklar"):
        fehler.append("unklar passt nicht zum Label")
    return fehler
