"""Deterministische Bildfälle für die Entscheidungs-Bench.

Wie `infra/bench/vision-eval.py`: feste Größe, feste Schrift (DejaVuSans), Zufall nur mit festem Seed.
Die Inhalte stehen in `bilder.json`, die Labels folgen aus den Parametern und werden nicht abgestimmt:
  dokument    = Feld `art`
  betrag_hoch = betrag_eur > 500, None ohne Betrag
"""
import io
import json
import os
import random

HIER = os.path.dirname(os.path.abspath(__file__))
STATE = "Eine Nachricht ohne Text, nur mit diesem Bild im Anhang."


def schrift(groesse, mono=False):
    from PIL import ImageFont
    name = "DejaVuSansMono.ttf" if mono else "DejaVuSans.ttf"
    p = os.path.join("/usr/share/fonts/truetype/dejavu", name)
    if os.path.exists(p):
        try:
            return ImageFont.truetype(p, groesse)
        except Exception:
            pass
    return ImageFont.load_default()


def betrag_hoch(param):
    eur = param.get("betrag_eur")
    return None if eur is None else eur > 500


def _rechnung(d, p):
    d.text((40, 30), p["titel"], font=schrift(24), fill="#003366")
    d.line([(40, 70), (760, 70)], fill="#003366", width=2)
    y = 100
    for z in p["zeilen"]:
        d.text((40, y), z, font=schrift(18), fill="black")
        y += 36
    d.line([(40, y + 10), (760, y + 10)], fill="#999", width=1)
    d.text((40, y + 25), "Gesamtbetrag", font=schrift(20), fill="black")
    d.text((560, y + 25), p["betrag"], font=schrift(20), fill="black")


def _kassenbon(d, p):
    d.rectangle([(250, 10), (550, 590)], fill="#fbfbf4", outline="#ccc")
    d.text((270, 30), p["titel"], font=schrift(18, mono=True), fill="black")
    y = 80
    for z in p["zeilen"]:
        d.text((270, y), z, font=schrift(15, mono=True), fill="black")
        y += 28
    d.text((270, y + 10), "-" * 26, font=schrift(15, mono=True), fill="black")
    d.text((270, y + 40), f"SUMME {p['betrag']}", font=schrift(17, mono=True), fill="black")
    d.text((270, y + 75), "Vielen Dank!", font=schrift(14, mono=True), fill="#555")


def _bescheinigung(d, p):
    d.rectangle([(20, 20), (780, 580)], outline="#335533", width=4)
    d.rectangle([(32, 32), (768, 568)], outline="#335533", width=1)
    d.text((80, 70), p["titel"], font=schrift(28), fill="#224422")
    y = 160
    for z in p["zeilen"]:
        d.text((80, y), z, font=schrift(20), fill="black")
        y += 40
    d.ellipse([(600, 430), (720, 550)], outline="#aa2222", width=3)
    d.text((622, 480), "Siegel", font=schrift(18), fill="#aa2222")


def _rezept(d, p):
    d.rectangle([(0, 0), (800, 600)], fill="#fde3ea")
    d.rectangle([(30, 30), (770, 570)], outline="#c0506e", width=2)
    d.text((50, 45), p["titel"], font=schrift(26), fill="#c0506e")
    y = 120
    for z in p["zeilen"]:
        d.text((60, y), z, font=schrift(19), fill="black")
        y += 40
    if p.get("betrag"):
        d.text((60, 500), f"Zuzahlung / Preis: {p['betrag']}", font=schrift(18), fill="black")


def _screenshot(d, p):
    d.rectangle([(0, 0), (800, 600)], fill="#e9ecef")
    d.rectangle([(60, 60), (740, 520)], fill="white", outline="#888")
    d.rectangle([(60, 60), (740, 100)], fill="#3b4a5a")
    d.text((80, 68), p["titel"], font=schrift(18), fill="white")
    for i, farbe in enumerate(("#e05050", "#e0c050", "#50b050")):
        d.ellipse([(690 - i * 22, 72), (706 - i * 22, 88)], fill=farbe)
    y = 150
    for i, z in enumerate(p["zeilen"]):
        d.text((100, y), z, font=schrift(22 if i == 0 else 18), fill="#cc0000" if i == 0 else "black")
        y += 44
    d.rectangle([(560, 450), (700, 495)], fill="#3b6fd0")
    d.text((605, 460), "OK", font=schrift(18), fill="white")


def _unklar(im, d, p):
    motiv = p["motiv"]
    if motiv == "leer":
        return
    if motiv == "rauschen":
        rnd = random.Random(p["seed"])
        im.putdata([tuple(rnd.randrange(256) for _ in range(3)) for _ in range(im.width * im.height)])
    elif motiv == "haus":
        d.rectangle([(0, 420), (800, 600)], fill="#6aa84f")
        d.ellipse([(620, 40), (720, 140)], fill="#f1c232")
        d.rectangle([(250, 260), (500, 420)], fill="#b45f06")
        d.polygon([(230, 260), (375, 150), (520, 260)], fill="#990000")
        d.rectangle([(350, 340), (400, 420)], fill="#3d2b1f")
    elif motiv == "schach":
        for r in range(8):
            for c in range(8):
                if (r + c) % 2:
                    d.rectangle([(160 + c * 60, 60 + r * 60), (220 + c * 60, 120 + r * 60)], fill="#333")
    else:
        raise ValueError(f"unbekanntes Motiv {motiv!r}")


ZEICHNER = {"rechnung": _rechnung, "kassenbon": _kassenbon, "bescheinigung": _bescheinigung,
            "rezept": _rezept, "screenshot": _screenshot}


def erzeuge(param):
    """PNG-Bytes zu einem Eintrag aus bilder.json, bei gleichem Parameter immer dieselben Bytes."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (800, 600), "white")
    d = ImageDraw.Draw(im)
    if param["art"] == "unklar":
        _unklar(im, d, param)
    else:
        ZEICHNER[param["art"]](d, param)
    puffer = io.BytesIO()
    im.save(puffer, format="PNG", optimize=False)
    return puffer.getvalue()


def bildfaelle(pfad=os.path.join(HIER, "bilder.json")):
    """Die Bildfälle im Fallformat (art "bild"); Bilddaten erst im Lauf aus `images_param`."""
    with open(pfad, encoding="utf-8") as f:
        eintraege = json.load(f)
    return [{"id": e["id"], "art": "bild", "unklar": e["art"] == "unklar", "state": STATE,
             "images_param": e,
             "labels": {"dokument": e["art"], "betrag_hoch": betrag_hoch(e)}}
            for e in eintraege]
