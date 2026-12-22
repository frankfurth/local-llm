#!/usr/bin/env python3
"""Kennzahlen und Wechselregel der Entscheidungs-Bench.

Eingabe: Rohdaten von `lauf.py` ({"meta", "zeilen"}), eine Zeile je Frage:
  {"lauf", "fall", "art", "frage", "typ", "label", "wahl", "konfidenz", "server_konfidenz", "p",
   "sekunden", "status", "kalt"}
`status` ist der HTTP-Status (0 = keine Antwort) oder "format" (HTTP 200, Antwort ungültig).
Gültig ist nur status == 200. Ein Label null wird nicht gewertet.

Qualität nur aus Lauf 1, Tempo aus beiden Läufen (je Anfrage einmal), Vergleiche nur über Fälle,
die Referenz und Kandidat in Lauf 1 beide gültig beantwortet haben.

Aufruf:
  auswerten.py <ref.json> [<kand.json>...] --md <out.md> --json <out.json> [--nur-text]
"""
import argparse
import json
import math
import os
import random
import statistics
import sys

GRENZE_FEHLER = 0.02
GRENZE_TEMPO_S = 2.0
ABSTAND_TREFFER80 = 0.05
UNKLAR_FRAGEN = ("thema", "dokument")
GENAU = 9  # Rundung gegen Gleitkomma-Rauschen in den Schwellen
REFERENZ_UNGUELTIG = "Referenz ungültig, Wiederholung"
BILD_NICHT_PRUEFBAR = "Bildbedingung nicht prüfbar"


def ece(paare, bins=10):
    """Expected Calibration Error mit gleich breiten Bins über (konfidenz, richtig)."""
    if not paare:
        return None
    toepfe = [[] for _ in range(bins)]
    for k, r in paare:
        toepfe[min(int(k * bins), bins - 1)].append((k, r))
    summe = 0.0
    for t in toepfe:
        if t:
            summe += abs(sum(r for _, r in t) / len(t) - sum(k for k, _ in t) / len(t)) * len(t)
    return round(summe / len(paare), 12)


def treffer_bei_abdeckung(zeilen, anteil=0.8):
    """Trefferquote der sichersten floor(anteil·n + 0,5) Fragen; Gleichstand nach (fall, frage)."""
    if not zeilen:
        return None
    sortiert = sorted(zeilen, key=lambda z: (-z["konfidenz"], z["fall"], z["frage"]))
    k = max(1, math.floor(anteil * len(sortiert) + 0.5))
    return sum(bool(z["richtig"]) for z in sortiert[:k]) / k


def _gueltige_faelle(zeilen, lauf):
    status = {}
    for z in zeilen:
        if z["lauf"] == lauf:
            status.setdefault(z["fall"], True)
            if z["status"] != 200:
                status[z["fall"]] = False
    return {f for f, ok in status.items() if ok}


def gemeinsam(ref, kand, art):
    """Lauf-1-Zeilen beider Modelle, nur Fälle, die beide gültig beantwortet haben, nur Labels ≠ null."""
    faelle = _gueltige_faelle(ref, 1) & _gueltige_faelle(kand, 1)

    def auswahl(zeilen):
        return [z for z in zeilen if z["lauf"] == 1 and z["fall"] in faelle and z["label"] is not None
                and (art is None or z["art"] == art)]
    return auswahl(ref), auswahl(kand)


def _bewertet(zeilen):
    """Gültige Lauf-1-Zeilen mit Label, ergänzt um `richtig`."""
    return [dict(z, richtig=z["wahl"] == z["label"]) for z in zeilen
            if z["lauf"] == 1 and z["status"] == 200 and z["label"] is not None]


def _anteil(werte):
    werte = list(werte)
    return sum(werte) / len(werte) if werte else None


def kennzahlen(zeilen):
    b = _bewertet(zeilen)
    noul = [z for z in b if z["typ"] == "noul"]
    unklar = [z for z in b if z["frage"] in UNKLAR_FRAGEN and z["label"] == "unklar"]
    eindeutig = [z for z in b if z["frage"] in UNKLAR_FRAGEN and z["label"] != "unklar"]
    return {
        "n": len(b),
        "treffer": _anteil(z["richtig"] for z in b),
        "treffer80": treffer_bei_abdeckung(b),
        "ece": ece([(z["konfidenz"], z["richtig"]) for z in b]),
        "brier_noul": _anteil((z["p"] - float(z["label"])) ** 2 for z in noul),
        "unklar_recall": _anteil(z["wahl"] == "unklar" for z in unklar),
        "unklar_fehlalarm": _anteil(z["wahl"] == "unklar" for z in eindeutig),
    }


def referenz_ece(zeilen):
    """ECE über alle gültigen Antworten aus Lauf 1 (Text und Bild)."""
    return kennzahlen(zeilen)["ece"]


def _anfragen(zeilen):
    """Je (lauf, fall) eine Anfrage: (sekunden, status, kalt, art)."""
    anfragen = {}
    for z in zeilen:
        a = anfragen.setdefault((z["lauf"], z["fall"]), {"sekunden": z["sekunden"], "status": z["status"],
                                                         "kalt": z["kalt"], "art": z["art"]})
        if z["status"] != 200:
            a["status"] = z["status"]
    return anfragen


def _p95(werte):
    s = sorted(werte)
    return s[max(0, math.ceil(0.95 * len(s)) - 1)]


def tempo(zeilen, art):
    anfragen = [a for a in _anfragen(zeilen).values() if a["status"] == 200 and (art is None or a["art"] == art)]
    warm = [a["sekunden"] for a in anfragen if not a["kalt"]]
    kalt = [a["sekunden"] for a in anfragen if a["kalt"]]
    return {"warm_median": statistics.median(warm) if warm else None,
            "warm_p95": _p95(warm) if warm else None,
            "kalt": kalt[0] if kalt else None,
            "n_warm": len(warm)}


def _dp(p1, p2):
    if isinstance(p1, dict):
        return max(abs(float(p1.get(k, 0.0)) - float(p2.get(k, 0.0))) for k in set(p1) | set(p2))
    return abs(float(p1) - float(p2))


def stabilitaet(zeilen):
    faelle = _gueltige_faelle(zeilen, 1) & _gueltige_faelle(zeilen, 2)
    je = {}
    for z in zeilen:
        if z["fall"] in faelle and z["lauf"] in (1, 2):
            je.setdefault((z["fall"], z["frage"]), {})[z["lauf"]] = z
    paare = [(v[1], v[2]) for v in je.values() if 1 in v and 2 in v]
    if not paare:
        return {"stabil_gleich": None, "stabil_max_dp": None}
    return {"stabil_gleich": sum(a["wahl"] == b["wahl"] for a, b in paare) / len(paare),
            "stabil_max_dp": max(_dp(a["p"], b["p"]) for a, b in paare)}


def fehlerquoten(zeilen):
    """Je Lauf der Anteil der Anfragen mit Status ≠ 200 ("format" eingeschlossen)."""
    je_lauf = {}
    for (lauf, _), a in _anfragen(zeilen).items():
        je_lauf.setdefault(lauf, []).append(a["status"] != 200)
    return {lauf: sum(f) / len(f) for lauf, f in sorted(je_lauf.items())}


def _qualitaet(zeilen, kennzahl):
    b = [dict(z, richtig=z["wahl"] == z["label"]) for z in zeilen]
    if kennzahl == "treffer":
        return _anteil(z["richtig"] for z in b)
    if kennzahl == "treffer80":
        return treffer_bei_abdeckung(b)
    raise ValueError(kennzahl)


def bootstrap(ref, kand, kennzahl, n=1000, seed=429):
    """95-%-Spanne der Differenz Kandidat − Referenz, gepaartes Bootstrap über Fall-IDs (Lauf 1)."""
    ref = [z for z in ref if z["lauf"] == 1 and z["status"] == 200 and z["label"] is not None]
    kand = [z for z in kand if z["lauf"] == 1 and z["status"] == 200 and z["label"] is not None]
    je_ref, je_kand = {}, {}
    for z in ref:
        je_ref.setdefault(z["fall"], []).append(z)
    for z in kand:
        je_kand.setdefault(z["fall"], []).append(z)
    ids = sorted(set(je_ref) & set(je_kand))
    if not ids:
        return (None, None)
    rnd = random.Random(seed)
    diffs = []
    for _ in range(n):
        zug = [rnd.choice(ids) for _ in ids]
        r = [z for i in zug for z in je_ref[i]]
        k = [z for i in zug for z in je_kand[i]]
        diffs.append(_qualitaet(k, kennzahl) - _qualitaet(r, kennzahl))
    diffs.sort()
    return (round(diffs[round(0.025 * (n - 1))], GENAU), round(diffs[round(0.975 * (n - 1))], GENAU))


def wechselregel(kand, ref, tempo_text_kand, fehler_kand, fehler_ref, bild_kand, bild_ref):
    """(empfohlen, Gründe je verfehltem Punkt). Punkt 5 nur mit Bildwerten von Kandidat und Referenz."""
    gruende = []
    if any(q > GRENZE_FEHLER for q in fehler_ref.values()):
        gruende.append(REFERENZ_UNGUELTIG)
    for lauf, q in sorted(fehler_kand.items()):
        if q > GRENZE_FEHLER:
            gruende.append(f"Kandidat ungültig: Fehlerquote {q:.1%} in Lauf {lauf} (über 2 %)")
    if gruende:
        return False, gruende

    def wert(d, k):
        return None if d is None or d.get(k) is None else round(d[k], GENAU)

    k80, r80 = wert(kand, "treffer80"), wert(ref, "treffer80")
    if k80 is None or r80 is None or round(k80 - r80, GENAU) < ABSTAND_TREFFER80:
        gruende.append("Treffer bei 80 % Abdeckung nicht mindestens 5 Prozentpunkte über der Referenz")
    kt, rt = wert(kand, "treffer"), wert(ref, "treffer")
    if kt is None or rt is None or kt < rt:
        gruende.append("Treffer gesamt unter der Referenz")
    median = tempo_text_kand.get("warm_median")
    if median is None or median >= GRENZE_TEMPO_S:
        gruende.append(f"warm Median Text nicht unter 2 s ({median})")
    ke, re_ = wert(kand, "ece"), wert(ref, "ece")
    if ke is None or re_ is None or ke > re_:
        gruende.append("ECE höher als bei der Referenz")
    if bild_kand is not None and bild_ref is not None:
        kb, rb = wert(bild_kand, "treffer"), wert(bild_ref, "treffer")
        if kb is None or rb is None or kb < rb:
            gruende.append("Treffer auf Bildfragen unter der Referenz")
    return not gruende, gruende


def urteil(empfohlen, bild_geprueft, gruende=()):
    """„ausgesetzt“ bei ungültiger Referenz; „Ersatz“ nur, wenn die Bildbedingung geprüft wurde."""
    if REFERENZ_UNGUELTIG in gruende:
        return "ausgesetzt"
    if not empfohlen:
        return "kein Wechsel"
    return "Ersatz empfohlen" if bild_geprueft else "zweites Modell für Text"


# --- CLI --------------------------------------------------------------------

def _lade(pfad):
    with open(pfad, encoding="utf-8") as f:
        daten = json.load(f)
    meta = daten.get("meta", {})
    return meta.get("name") or os.path.splitext(os.path.basename(pfad))[0], meta, daten["zeilen"]


def modell_block(name, meta, zeilen):
    return {
        "name": name, "model": meta.get("model"),
        "gesamt": kennzahlen(zeilen),
        "text": kennzahlen([z for z in zeilen if z["art"] == "text"]),
        "bild": kennzahlen([z for z in zeilen if z["art"] == "bild"]) if any(z["art"] == "bild" for z in zeilen)
        else None,
        "tempo_text": tempo(zeilen, "text"), "tempo_bild": tempo(zeilen, "bild"),
        "stabilitaet": stabilitaet(zeilen), "fehlerquoten": fehlerquoten(zeilen),
        "ollama_ps_vor": meta.get("ollama_ps_vor"), "ollama_ps_nach": meta.get("ollama_ps_nach"),
        "ladezeit_s": meta.get("ladezeit_s"),
    }


def vergleich(ref_z, kand_name, kand_z, nur_text):
    kand_bild = not nur_text and any(z["art"] == "bild" for z in kand_z)
    mit_bild = kand_bild and any(z["art"] == "bild" for z in ref_z)
    hinweise = [BILD_NICHT_PRUEFBAR] if kand_bild and not mit_bild else []
    art = None if mit_bild else "text"
    r, k = gemeinsam(ref_z, kand_z, art)
    kz, rz = kennzahlen(k), kennzahlen(r)
    bild_k = bild_r = None
    if mit_bild:
        rb, kb = gemeinsam(ref_z, kand_z, "bild")
        bild_k, bild_r = kennzahlen(kb), kennzahlen(rb)
    ok, gruende = wechselregel(kz, rz, tempo(kand_z, "text"), fehlerquoten(kand_z), fehlerquoten(ref_z),
                               bild_k, bild_r)
    spanne = {kn: bootstrap(r, k, kn) for kn in ("treffer", "treffer80")}
    return {"name": kand_name, "art": art or "gesamt", "kandidat": kz, "referenz": rz,
            "bild_kandidat": bild_k, "bild_referenz": bild_r, "spanne": spanne,
            "nicht_gesichert": {kn: s[0] is None or s[0] <= 0.0 <= s[1] for kn, s in spanne.items()},
            "empfohlen": ok, "urteil": urteil(ok, mit_bild, gruende), "gruende": gruende, "hinweise": hinweise}


def _f(x, prozent=True):
    if x is None:
        return "–"
    return f"{x * 100:.1f} %" if prozent else f"{x:.3f}"


def markdown(erg):
    zeilen = ["# Entscheidungs-Bench: Auswertung", "",
              f"ECE der Referenz ({erg['referenz']['name']}, an erfundenen Fällen gemessen): "
              f"{_f(erg['referenz_ece'], False)}", "",
              "| Modell | Teil | n | Treffer | Treffer 80 % | ECE | Brier noul | unklar Recall | Fehlalarm |",
              "|---|---|---|---|---|---|---|---|---|"]
    for m in [erg["referenz"]] + erg["kandidaten"]:
        for teil in ("text", "bild", "gesamt"):
            k = m[teil]
            if k is None:
                zeilen.append(f"| {m['name']} | {teil} | nicht anwendbar | | | | | | |")
                continue
            zeilen.append(f"| {m['name']} | {teil} | {k['n']} | {_f(k['treffer'])} | {_f(k['treffer80'])} | "
                          f"{_f(k['ece'], False)} | {_f(k['brier_noul'], False)} | {_f(k['unklar_recall'])} | "
                          f"{_f(k['unklar_fehlalarm'])} |")
    zeilen += ["", "| Modell | warm Median Text | p95 Text | kalt | warm Median Bild | stabil gleich | max Δp | "
               "Fehler je Lauf |", "|---|---|---|---|---|---|---|---|"]
    for m in [erg["referenz"]] + erg["kandidaten"]:
        t, b, s = m["tempo_text"], m["tempo_bild"], m["stabilitaet"]
        fehler = ", ".join(f"L{lauf}: {q * 100:.1f} %" for lauf, q in m["fehlerquoten"].items())
        kalt = t["kalt"] if t["kalt"] is not None else b["kalt"]
        zeilen.append(f"| {m['name']} | {_f(t['warm_median'], False)} s | {_f(t['warm_p95'], False)} s | "
                      f"{_f(kalt, False)} s | {_f(b['warm_median'], False)} s | {_f(s['stabil_gleich'])} | "
                      f"{_f(s['stabil_max_dp'], False)} | {fehler} |")
    zeilen.append("")
    if not erg["vergleiche"]:
        zeilen.append("kein Vergleich möglich (nur Referenz)")
    for v in erg["vergleiche"]:
        zeilen += [f"## {v['name']} gegen {erg['referenz']['name']} ({v['art']})", ""]
        for kn in ("treffer", "treffer80"):
            d = None if v["kandidat"][kn] is None or v["referenz"][kn] is None \
                else v["kandidat"][kn] - v["referenz"][kn]
            lo, hi = v["spanne"][kn]
            zusatz = " (nicht gesichert)" if v["nicht_gesichert"][kn] else ""
            zeilen.append(f"- {kn}: Δ {_f(d)}, 95-%-Spanne [{_f(lo)}, {_f(hi)}]{zusatz}")
        zeilen.append(f"- Urteil: **{v['urteil']}**")
        zeilen += [f"  - {g}" for g in v["gruende"]]
        zeilen += [f"- Hinweis: {h}" for h in v["hinweise"]]
        zeilen.append("")
    return "\n".join(zeilen) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("referenz")
    ap.add_argument("kandidaten", nargs="*")
    ap.add_argument("--md", required=True)
    ap.add_argument("--json", required=True)
    ap.add_argument("--nur-text", action="store_true")
    a = ap.parse_args(argv)
    ref_name, ref_meta, ref_z = _lade(a.referenz)
    erg = {"referenz": modell_block(ref_name, ref_meta, ref_z), "referenz_ece": referenz_ece(ref_z),
           "kandidaten": [], "vergleiche": []}
    for pfad in a.kandidaten:
        name, meta, z = _lade(pfad)
        erg["kandidaten"].append(modell_block(name, meta, z))
        erg["vergleiche"].append(vergleich(ref_z, name, z, a.nur_text))
    md = markdown(erg)
    with open(a.md, "w", encoding="utf-8") as f:
        f.write(md)
    with open(a.json, "w", encoding="utf-8") as f:
        json.dump(erg, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
