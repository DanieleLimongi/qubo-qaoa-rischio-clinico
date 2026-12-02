"""Verifica dei risultati pubblicati.

Ricalcola dal registro delle esecuzioni e dalle uscite degli esperimenti i numeri delle tabelle del Capitolo 6
della tesi e li confronta con quelli stampati nella tesi. Non servono MIMIC-IV né librerie esterne: basta Python 3.8
o successivo.

    python3 verifica_risultati.py            # un riassunto per tabella
    python3 verifica_risultati.py --tutti    # ogni valore, con il file da cui viene

Un valore è coerente se coincide con quello della tesi a meno dell'arrotondamento con cui la tesi lo scrive:
0,7107 vale per ogni numero fra 0,71065 e 0,71075; 0 e 100% devono essere esatti. A3 e gli intervalli di Wilson
si ricalcolano dai conteggi (successi su 2.000 ripetizioni), le medie e i minimi di C3 dalle nove permutazioni,
i valori del caso uniforme dalle formule. Le AUC non si possono ricalcolare senza le predizioni dei singoli
pazienti, che non si possono pubblicare: per quelle si controlla che le uscite salvate e la tesi coincidano,
e che la differenza sul test torni con i valori a piena precisione.
"""

from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent
REGISTRO = RADICE / "data/esecuzioni_storetime"
ESPERIMENTI = RADICE / "reports/esperimenti_tesi"
Z = statistics.NormalDist().inv_cdf(0.975)            # 1,96: intervalli di Wilson al 95%
DIMENSIONI = (5, 10, 12)
K = 3                                                 # variabili da scegliere

controlli: list[tuple[str, str, str, float, str, bool]] = []


def leggi(percorso: Path):
    testo = percorso.read_text(encoding="utf-8")
    if percorso.suffix == ".jsonl":
        return [json.loads(riga) for riga in testo.splitlines() if riga.strip()]
    return json.loads(testo)


def numero(tesi: str) -> tuple[float, int | None]:
    """Valore e decimali di un numero scritto all'italiana ("0,7107", "2.000", "3,6e-4"); None se è esatto."""
    if "e" in tesi:                                   # notazione scientifica: tolleranza sull'ultima cifra
        mantissa, esponente = tesi.split("e")
        decimali = len(mantissa.split(",")[1]) if "," in mantissa else 0
        return float(mantissa.replace(",", ".")) * 10 ** int(esponente), decimali - int(esponente)
    if "," in tesi:
        intera, decimale = tesi.split(",")
        return float(intera.replace(".", "") + "." + decimale), len(decimale)
    valore = float(tesi.replace(".", ""))
    return valore, (None if valore in (0, 100) else 0)


def controlla(tabella: str, voce: str, tesi: str, calcolato: float, fonte: str, decimali: int | None = -1) -> None:
    valore, d = numero(tesi)
    if decimali != -1:
        d = decimali
    tolleranza = 1e-9 if d is None else 0.5 * 10 ** -d * (1 + 1e-9) + 1e-12
    controlli.append((tabella, voce, tesi, calcolato, fonte, abs(calcolato - valore) <= tolleranza))


def wilson(successi: int, prove: int) -> tuple[float, float]:
    p = successi / prove
    d = 1 + Z * Z / prove
    centro = (p + Z * Z / (2 * prove)) / d
    meta = Z * math.sqrt(p * (1 - p) / prove + Z * Z / (4 * prove * prove)) / d
    return max(0.0, centro - meta), min(1.0, centro + meta)


def main() -> None:
    registro = leggi(REGISTRO / "registro.jsonl")
    tarature = leggi(REGISTRO / "tarature.jsonl")
    esecuzione = {r["id"]: r for r in registro}
    taratura = {t["id"]: t for t in tarature}
    candidati_misure = leggi(ESPERIMENTI / "fase5/candidati_misure.json")["dimensioni"]
    rumore = leggi(ESPERIMENTI / "fase5/rumore_isolato.json")["dimensioni"]
    test = leggi(ESPERIMENTI / "fase6/test_finale.json")
    f_reg, f_tar = "registro.jsonl", "tarature.jsonl"

    def ris(n: int, nome: str) -> dict:
        return esecuzione[f"regia-n{n}-{nome}"]["risultati"]

    def c3(n: int) -> list[dict]:
        return [r["risultati"] for r in registro if r["campagna"] == "C3" and r["configurazione"]["n"] == n]

    def scelta(n: int) -> dict:                       # coppia (strati, peso) scelta sul modello completo
        t = taratura[f"regia-n{n}"]
        return next(c for c in t["coppie"] if c["strati"] == t["strati"] and c["peso"] == t["peso_modello_completo"])

    # ------------------------------------------------------------------ registro
    tab = "Registro"
    controlla(tab, "esecuzioni della regia", "48", sum(r["origine"] == "regia" for r in registro), f_reg)
    controlla(tab, "esecuzioni in tutto", "48", len(registro), f_reg)
    controlla(tab, "tarature della regia, una per dimensione", "3", sum(t["id"].startswith("regia-") for t in tarature), f_tar)
    controlla(tab, "tarature in tutto", "3", len(tarature), f_tar)
    for r in registro:
        x = r["risultati"]
        controlla(tab, f"{r['id']}: A3 = successi / ripetizioni", f"{x['A3']:.6f}".replace(".", ","),
                  x["successi"] / x["ripetizioni"], f_reg, decimali=None)
        basso, alto = wilson(x["successi"], x["ripetizioni"])
        controlla(tab, f"{r['id']}: Wilson, estremo basso", f"{x['wilson_A3'][0]:.9f}".replace(".", ","), basso, f_reg, 9)
        controlla(tab, f"{r['id']}: Wilson, estremo alto", f"{x['wilson_A3'][1]:.9f}".replace(".", ","), alto, f_reg, 9)

    # ------------------------------------------------------------------ Tabella 6.2: parametri scelti
    tab = "Tabella 6.2"
    attesi = {5: ("0,35", "3", "0,04375", "0,04375", "0,04375"),
              10: ("0,425", "4", "0,02656", "0,02656", "0,01328"),
              12: ("0,40", "4", "0,00625", "0,02500", "0,01250")}
    for n, (alfa, strati, completo, peso1, peso2) in attesi.items():
        t = taratura[f"regia-n{n}"]
        controlla(tab, f"n={n}: alfa", alfa, t["alfa"], f_tar)
        controlla(tab, f"n={n}: strati", strati, t["strati"], f_tar, decimali=None)
        controlla(tab, f"n={n}: peso sul modello completo", completo, t["peso_modello_completo"], f_tar)
        controlla(tab, f"n={n}: peso in C1", peso1, ris(n, "c1")["peso"], f_reg)
        for r in registro:
            if r["configurazione"]["n"] == n and r["campagna"] in ("C2", "C3", "C4"):
                controlla(tab, f"n={n}: peso in {r['id']}", peso2, r["risultati"]["peso"], f_reg)

    # ------------------------------------------------------------------ Tabella 6.3: indicatori
    tab = "Tabella 6.3"
    attesi = {  # A1, A2 %, P(S*) %, posto, A3 %, successi, Wilson %, distacco
        (5, "C1"): ("0,565", "20,62", "11,66", "1", "100", "2.000", "99,8", "100", "0"),
        (5, "C2"): ("0,534", "20,18", "10,77", "1", "100", "2.000", "99,8", "100", "0"),
        (5, "completo"): ("0,506", "18,10", "9,15", "1", "100", "2.000", "99,8", "100", None),
        (10, "C1"): ("0,229", "3,99", "0,913", "1", "100", "2.000", "99,8", "100", "0"),
        (10, "C2"): ("0,112", "3,11", "0,349", "2", "99,95", "1.999", "99,7", "100", "4e-6"),
        (10, "completo"): ("0,239", "1,41", "0,337", "1", "95,7", "1.914", "94,7", "96,5", None),
        (12, "C1"): ("0,137", "3,10", "0,425", "1", "100", "2.000", "99,8", "100", "0"),
        (12, "C2"): ("0,073", "2,10", "0,154", "2", "98,75", "1.975", "98,2", "99,2", "8,9e-5"),
        (12, "completo"): ("0,071", "0,96", "0,069", "1", "73,8", "1.476", "71,8", "75,7", None),
    }
    for (n, riga), (a1, a2, p, posto, a3, succ, w_basso, w_alto, distacco) in attesi.items():
        if riga == "completo":
            x, fonte = scelta(n), f_tar
            x = dict(x, P_ottimo=x["A1"] * x["A2"])
        else:
            x, fonte = ris(n, riga.lower()), f_reg
        voce = f"n={n}, {riga}"
        controlla(tab, f"{voce}: A1", a1, x["A1"], fonte)
        controlla(tab, f"{voce}: A2 %", a2, 100 * x["A2"], fonte)
        controlla(tab, f"{voce}: P(S*) % = A1 · A2", p, 100 * x["P_ottimo"], fonte)
        controlla(tab, f"{voce}: posto dell'ottimo", posto, x["posto_ottimo"], fonte, decimali=None)
        controlla(tab, f"{voce}: A3 %", a3, 100 * x["A3"], fonte)
        controlla(tab, f"{voce}: successi su 2.000", succ, x["successi"], fonte, decimali=None)
        basso, alto = wilson(x["successi"], 2000)
        controlla(tab, f"{voce}: Wilson 95%, estremo basso", w_basso, 100 * basso, "ricalcolato dai successi", 1)
        controlla(tab, f"{voce}: Wilson 95%, estremo alto", w_alto, 100 * alto, "ricalcolato dai successi", 1)
        if distacco is not None:
            controlla(tab, f"{voce}: distacco medio", distacco, x["distacco_medio"], fonte)
        if riga == "C1":                              # caso uniforme: formule, con m gruppi confrontati
            gruppi, m = math.comb(n, K), candidati_misure[str(n)]["regola"]
            caso = {5: ("0,313", "10", "3,13", "10"), 10: ("0,117", "0,83", "0,098", "2,5"),
                    12: ("0,054", "0,45", "0,024", "1,36")}[n]
            controlla(tab, f"n={n}, caso: A1 = C(n,3)/2^n", caso[0], gruppi / 2 ** n, "formula")
            controlla(tab, f"n={n}, caso: A2 % = 1/C(n,3)", caso[1], 100 / gruppi, "formula", 2 if n > 5 else None)
            controlla(tab, f"n={n}, caso: P(S*) % = 1/2^n", caso[2], 100 / 2 ** n, "formula")
            controlla(tab, f"n={n}, caso: A3 % = m/C(n,3), m={m}", caso[3], 100 * m / gruppi, "formula",
                      None if n == 5 else -1)

    # ------------------------------------------------------------------ Tabella 6.4: errori e peso separati
    tab = "Tabella 6.4"
    attesi = {10: {(False, "c1"): ("100", "99,4"), (False, "c2"): ("100", "84,5"),
                   (True, "c1"): ("99,2", "33,6"), (True, "c2"): ("99,95", "40,0")},
              12: {(False, "c1"): ("100", "98,65"), (False, "c2"): ("100", "89,8"),
                   (True, "c1"): ("89,45", "4,1"), (True, "c2"): ("98,75", "24,45")}}
    for n, celle in attesi.items():
        for (errori, peso_di), (a3, a3_m1) in celle.items():
            peso = ris(n, peso_di)["peso"]
            cella = next(v for v in rumore[str(n)]["celle"].values() if v["errori"] == errori and abs(v["lam"] - peso) < 1e-12)
            voce = f"n={n}, errori {'sì' if errori else 'no'}, peso di {peso_di.upper()}"
            controlla(tab, f"{voce}: A3 %", a3, 100 * cella["A3"], "fase5/rumore_isolato.json")
            controlla(tab, f"{voce}: A3 % con m = 1", a3_m1, 100 * cella["A3_stretto"], "fase5/rumore_isolato.json")
        controlla(tab, f"n={n}: con errori e peso di C2 = C2 del registro", f"{100 * ris(n, 'c2')['A3']:.2f}".replace(".", ","),
                  100 * next(v for v in rumore[str(n)]["celle"].values()
                             if v["errori"] and abs(v["lam"] - ris(n, "c2")["peso"]) < 1e-12)["A3"], f_reg, None)

    # ------------------------------------------------------------------ Figura 6.2: C4
    tab = "Figura 6.2"
    attesi = {5: ("100", "100", "100", "100", "100"), 10: ("100", "100", "99,95", "99,95", "99,60"),
              12: ("99,85", "99,45", "99,05", "98,95", "97,50")}
    for n, valori in attesi.items():
        for livello, a3 in enumerate(valori, start=1):
            controlla(tab, f"n={n}, errore CZ 0,{livello}%: A3 %", a3, 100 * ris(n, f"c4-{livello}")["A3"], f_reg)

    # ------------------------------------------------------------------ Tabella 6.5: C3
    tab = "Tabella 6.5"
    attesi = {5: ("100", "93,78", "45,95", "100", "17,95", "0,7060", "0,019", "0,255"),
              10: ("99,95", "99,39", "97,15", "99,95", "0,88", "0,7108", "0,047", "0,230"),
              12: ("98,75", "97,37", "91,15", "99,60", "2,84", "0,7104", "0,053", "0,234")}
    for n, (a3_c2, media, minimo, massimo, ds, r1, v_var, v_qub) in attesi.items():
        a3 = [100 * x["A3"] for x in c3(n)]
        controlla(tab, f"n={n}: permutazioni nel registro", "9", len(a3), f_reg, decimali=None)
        controlla(tab, f"n={n}: A3 % in C2", a3_c2, 100 * ris(n, "c2")["A3"], f_reg)
        controlla(tab, f"n={n}: A3 % medio", media, statistics.mean(a3), f_reg)
        controlla(tab, f"n={n}: A3 % più basso", minimo, min(a3), f_reg)
        controlla(tab, f"n={n}: A3 % più alto", massimo, max(a3), f_reg)
        controlla(tab, f"n={n}: deviazione standard campionaria", ds, statistics.stdev(a3), f_reg)
        controlla(tab, f"n={n}: R1 più basso", r1, min(x["R1"] for x in c3(n)), f_reg)
        controlla(tab, f"n={n}: V_var medio", v_var, statistics.mean(r["V"]["V_var"] for r in registro
                                                                   if r["campagna"] == "C3" and r["configurazione"]["n"] == n), f_reg)
        controlla(tab, f"n={n}: V_qub medio", v_qub, statistics.mean(r["V"]["V_qub"] for r in registro
                                                                   if r["campagna"] == "C3" and r["configurazione"]["n"] == n), f_reg)

    # ------------------------------------------------------------------ Tabella 6.6: numero di misure
    tab = "Tabella 6.6"
    misure = ("4096", "8192", "16384", "32768", "65536", "100000")
    attesi = {(5, "C1"): ("83,40", "92,30", "97,95", "99,75", "100", "100"),
              (5, "C2"): ("88,35", "96,20", "99,00", "99,95", "100", "100"),
              (10, "C1"): ("88,10", "94,30", "98,45", "99,95", "100", "100"),
              (10, "C2"): ("73,55", "84,55", "92,05", "96,30", "98,85", "99,95"),
              (12, "C1"): ("79,90", "89,90", "96,70", "99,65", "99,95", "100"),
              (12, "C2"): ("54,50", "68,00", "80,15", "89,15", "95,80", "98,75")}
    for (n, riga), valori in attesi.items():
        dati = next(r for r in candidati_misure[str(n)]["righe"] if r["nome"] == riga)
        for s, a3 in zip(misure, valori):
            controlla(tab, f"n={n}, {riga}, {int(s):,} misure: A3 %".replace(",", "."), a3, 100 * dati["misure"][s],
                      "fase5/candidati_misure.json")
        controlla(tab, f"n={n}, {riga}, 100.000 misure = registro", f"{100 * ris(n, riga.lower())['A3']:.2f}".replace(".", ","),
                  100 * dati["misure"]["100000"], "fase5/candidati_misure.json", None)

    # ------------------------------------------------------------------ Tabella 6.7: gruppi confrontati
    tab = "Tabella 6.7"
    attesi = {10: {"C2": ("39,95", "99,95", "100", "100"), "C3": ("41,67", "99,39", "100", "100"),
                   "C3 min": ("20,55", "97,15", "100", "100"), "caso": ("0,83", "2,5", "4,17", "8,33")},
              12: {"C2": ("24,45", "98,75", "100", "100"), "C3": ("44,46", "97,37", "99,93", "100"),
                   "C3 min": ("7,95", "91,15", "99,45", "100"), "caso": ("0,45", "1,36", "2,27", "4,55")}}
    for n, righe in attesi.items():
        dati = candidati_misure[str(n)]["righe"]
        c2 = next(r for r in dati if r["nome"] == "C2")["candidati"]
        perm = [r["candidati"] for r in dati if r["nome"].startswith("C3")]
        controlla(tab, f"n={n}: permutazioni", "9", len(perm), "fase5/candidati_misure.json", None)
        for i, m in enumerate(("1", "3", "5", "10")):
            controlla(tab, f"n={n}, C2, m={m}: A3 %", righe["C2"][i], 100 * c2[m], "fase5/candidati_misure.json")
            controlla(tab, f"n={n}, C3, m={m}: A3 % medio", righe["C3"][i], statistics.mean(100 * p[m] for p in perm),
                      "fase5/candidati_misure.json")
            controlla(tab, f"n={n}, C3, m={m}: A3 % più basso", righe["C3 min"][i], min(100 * p[m] for p in perm),
                      "fase5/candidati_misure.json")
            controlla(tab, f"n={n}, caso, m={m}: m/C(n,3) %", righe["caso"][i], 100 * int(m) / math.comb(n, K), "formula")

    # ------------------------------------------------------------------ Tabella 6.8: AUC sullo sviluppo
    tab = "Tabella 6.8"
    attesi = {"tutte": ("0,7933", "0,7933", "0,7933"), "L1": ("0,7231", "0,7410", "0,7588"),
              "Q1": ("0,7110", "0,7110", "0,7110"), "TLk": ("0,6938", "0,6938", "0,6938"),
              "R1 C1": ("0,7110", "0,7110", "0,7110"), "R1 C2": ("0,7110", "0,7110", "0,7109"),
              "R1 completo": ("0,7110", "0,7106", "0,7085"), "R1 min C3": ("0,7060", "0,7108", "0,7104")}
    for i, n in enumerate(DIMENSIONI):
        v = leggi(ESPERIMENTI / f"riferimenti_n{n}.json")["valuta"]
        fonte = f"riferimenti_n{n}.json"
        controlla(tab, f"n={n}: tutte le 327 colonne", attesi["tutte"][i], v["lasso"]["auc_tutte"]["media"], fonte)
        controlla(tab, f"n={n}: le n variabili del LASSO (L1)", attesi["L1"][i], v["lasso"]["auc_n"]["media"], fonte)
        controlla(tab, f"n={n}: ottimo esatto S* (Q1)", attesi["Q1"][i], v["qubo"]["auc_ottimo"]["media"], fonte)
        controlla(tab, f"n={n}: Q1 nel registro = riferimenti", attesi["Q1"][i], ris(n, "c1")["Q1"], f_reg)
        controlla(tab, f"n={n}: prime tre del LASSO", attesi["TLk"][i], v["qubo"]["auc_prime_lasso"]["media"], fonte)
        controlla(tab, f"n={n}: R1 in C1", attesi["R1 C1"][i], ris(n, "c1")["R1"], f_reg)
        controlla(tab, f"n={n}: R1 in C2", attesi["R1 C2"][i], ris(n, "c2")["R1"], f_reg)
        controlla(tab, f"n={n}: R1 sul modello completo", attesi["R1 completo"][i], scelta(n)["R1"], f_tar)
        controlla(tab, f"n={n}: R1 più basso in C3", attesi["R1 min C3"][i], min(x["R1"] for x in c3(n)), f_reg)

    # ------------------------------------------------------------------ Tabella 6.9: test finale
    tab = "Tabella 6.9"
    f_test = "fase6/test_finale.json"
    insiemi, calibrazione = test["insiemi"], test["calibrazione"]
    controlla(tab, "permanenze del test", "15.164", test["righe_test"], f_test, None)
    controlla(tab, "pazienti del test", "10.974", test["pazienti_test"], f_test, None)
    for nome, auc in (("tutte", "0,7961"), ("lasso_5", "0,7234"), ("lasso_10", "0,7433"), ("lasso_12", "0,7605")):
        controlla(tab, f"{nome}: AUC", auc, insiemi[nome]["puntuali"]["auc"], f_test)
    for nome, (auc, basso, alto, brier, pendenza, richiamo) in {
            "S_pref": ("0,7107", "0,7025", "0,7192", "0,2097", "1,005", "0,454"),
            "T_L": ("0,6951", "0,6869", "0,7034", "0,2124", "1,003", "0,426")}.items():
        voce = "S*" if nome == "S_pref" else "prime tre del LASSO"
        controlla(tab, f"{voce}: AUC", auc, insiemi[nome]["puntuali"]["auc"], f_test)
        controlla(tab, f"{voce}: IC 95%, estremo basso", basso, insiemi[nome]["intervalli_95"]["auc"][0], f_test)
        controlla(tab, f"{voce}: IC 95%, estremo alto", alto, insiemi[nome]["intervalli_95"]["auc"][1], f_test)
        controlla(tab, f"{voce}: Brier", brier, calibrazione[nome]["puntuali"]["brier"], f_test)
        controlla(tab, f"{voce}: pendenza", pendenza, calibrazione[nome]["puntuali"]["pendenza"], f_test)
        controlla(tab, f"{voce}: richiamo alla soglia 0,5", richiamo, insiemi[nome]["puntuali"]["richiamo"], f_test)
    differenza = test["confronto_principale"]
    controlla(tab, "differenza S* - prime tre (testo del Cap. 6 e 7)", "0,0157", differenza["differenza_auc"], f_test)
    controlla(tab, "differenza = AUC di S* - AUC delle prime tre, a piena precisione",
              f"{differenza['differenza_auc']:.12f}".replace(".", ","),
              insiemi["S_pref"]["puntuali"]["auc"] - insiemi["T_L"]["puntuali"]["auc"], f_test, 12)
    controlla(tab, "differenza, IC 95%, estremo basso", "0,0100", differenza["intervallo"][0], f_test)
    controlla(tab, "differenza, IC 95%, estremo alto", "0,0212", differenza["intervallo"][1], f_test)

    # ------------------------------------------------------------------ stampa
    tutti = "--tutti" in sys.argv
    print("Verifica dei risultati pubblicati: numeri del Capitolo 6 ricalcolati da")
    print("  data/esecuzioni_storetime/ (registro e tarature) e reports/esperimenti_tesi/ (uscite degli esperimenti)\n")
    sbagliati = 0
    for tabella in dict.fromkeys(t for t, *_ in controlli):
        righe = [c for c in controlli if c[0] == tabella]
        diversi = [c for c in righe if not c[5]]
        sbagliati += len(diversi)
        print(f"{tabella:<12} {len(righe):>4} controlli   " + ("tutti coerenti" if not diversi else f"{len(diversi)} DIVERSI"))
        for _, voce, tesi, calcolato, fonte, giusto in righe:
            if tutti or not giusto:
                esito = "ok     " if giusto else "DIVERSO"
                origine = "salvato" if tabella == "Registro" else "tesi"
                print(f"    {esito} {voce}: {origine} {tesi}, ricalcolato {calcolato:.6g}  [{fonte}]")
    print(f"\nTotale: {len(controlli)} controlli, " + ("tutti coerenti con la tesi." if not sbagliati
                                                     else f"{sbagliati} diversi dalla tesi."))
    print("Le AUC si confrontano con le uscite salvate: ricalcolarle richiede le predizioni dei pazienti, non pubblicabili.")
    sys.exit(1 if sbagliati else 0)


if __name__ == "__main__":
    main()
