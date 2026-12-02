"""Prima lettura delle campagne 20261104, con gli indicatori del capitolo 4.

Dal registro: A1 e A2 esatti, S_Q, S_pref, AUC. Rifatti qui: le probabilita' esatte dagli
angoli registrati (per A3 e V, con verifica contro A1 e A2 del registro) e le AUC di tutti
i gruppi dal servizio di valutazione, sullo sviluppo (per l'AUC attesa). Il test non si usa.
Dalla radice del progetto, con i servizi accesi:
    .venv/bin/python reports/campagne/analisi_campagne.py --dimensioni 5 10 --uscita reports/campagne/analisi_20261104_n5_n10.json
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from collections import Counter, defaultdict
from math import comb, sqrt
from pathlib import Path

import numpy as np

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "servizi/qaoa"))
sys.path.insert(0, str(RADICE / "servizi/portale"))
from circuito import risolvi  # noqa: E402
from pipeline import MISURE, chiama  # noqa: E402

REGISTRO = RADICE / "data/esecuzioni/esecuzioni.jsonl"
ETICHETTA = "20261104"
B, SEME_SEL = 2000, 2026
VALUTAZIONE = "http://localhost:8004"
ORDINE_ERRORI = ("nessuno", "schema", "uniforme-schema", "uniforme-1", "uniforme-2")


def kuncheva(a, b, n: int) -> float:
    k = len(a)
    return (len(set(a) & set(b)) - k * k / n) / (k - k * k / n)


def distanza(p: dict, q: dict) -> float:
    return 0.5 * sum(abs(p.get(s, 0.0) - q.get(s, 0.0)) for s in set(p) | set(q))


def tabella_auc(r: dict) -> dict[frozenset, float]:
    """L'AUC di tutti i gruppi di k fra le n variabili del LASSO (dalla tabella del servizio)."""
    c, variabili = r["configurazione"], r["lasso"]["variabili"]
    tab = {}
    for g in itertools.combinations(variabili, c["k"]):
        v = chiama(VALUTAZIONE, "/valuta", dict(
            dataset=c["dataset"], colonna_esito=c["colonna_esito"], colonna_gruppo=c["colonna_gruppo"],
            variabili=variabili, k=c["k"], ottimo=r["qaoa"]["variabili_ottimo"], selezione=list(g)))
        tab[frozenset(g)] = v["selezione"]["auc"]["media"]
    return tab


def configurazione(righe: list[dict], auc: dict) -> dict:
    """Indicatori di una configurazione: le probabilita' esatte sono le stesse in tutte le ripetizioni."""
    righe = sorted(righe, key=lambda e: e["configurazione"]["ripetizione"])
    r0 = righe[0]
    c, q, a = r0["configurazione"], r0["qubo"], r0["qaoa"]
    n, k = c["n"], c["k"]
    angoli = a["angoli_gamma"] + a["angoli_beta"]
    out = risolvi(np.array(q["matrice"]), q["costante"], a["errori"], a["strati"], q["peso_vincolo"],
                  angoli=angoli)
    prob, d = out["prob"], out["energie"]
    stati = np.arange(1 << n)
    valide = np.flatnonzero(sum((stati >> i) & 1 for i in range(n)) == k)
    nomi = q["variabili_per_qubit"]
    per_nomi = {int(x): frozenset(nomi[i] for i in range(n) if x >> i & 1) for x in valide}
    per_qubit = {int(x): frozenset(i for i in range(n) if x >> i & 1) for x in valide}
    ottimo = int(valide[np.argmin(d[valide])])
    v = float(prob[valide].sum())
    G = len(valide)
    # le probabilita' rifatte devono ridare A1, A2 e l'ottimo del registro
    assert sorted(per_qubit[ottimo]) == a["ottimo"], "ottimo diverso dal registro"
    assert abs(v - a["esatto"]["valide"]) < 1e-9, (v, a["esatto"]["valide"])
    assert abs(G * prob[ottimo] / v - a["esatto"]["eccesso"]) < 1e-7, "A2 diverso dal registro"

    p = np.clip(prob, 0.0, None)
    conteggi = np.random.default_rng(SEME_SEL).multinomial(MISURE, p / p.sum(), size=B)[:, valide]
    con_scelta = conteggi.sum(axis=1) > 0
    scelte = valide[np.argmax(conteggi, axis=1)][con_scelta]       # stessa regola del servizio
    psel = Counter(per_nomi[int(x)] for x in scelte)
    ottimo_nomi = per_nomi[ottimo]
    a3 = psel[ottimo_nomi] / B
    sq = [frozenset(e["qaoa"]["variabili_scelte"] or ()) for e in righe]
    coppie = list(itertools.combinations(sq, 2))
    return dict(
        campagna=r0["campagna"].split("-")[0], n=n, k=k, ampiezza=c["ampiezza"], replica=c["replica"],
        errori=c["errori"], ripetizioni=len(righe), angoli=np.array(angoli),
        A1=v, A1_caso=G / (1 << n), A2=prob[ottimo] / v, A2_volte_caso=G * prob[ottimo] / v,
        A3=a3, A3_es=sqrt(a3 * (1 - a3) / B), senza_scelta=int((~con_scelta).sum()),
        psel_supporto=len(psel),
        auc_sel=sum(m * auc[s] for s, m in psel.items()) / max(len(scelte), 1),
        pref_ottimo=frozenset(a["variabili_preferite"]) == ottimo_nomi,
        pos_pref=a["esatto"]["posizione_preferito"],
        pos_ottimo=1 + int((prob[valide] > prob[ottimo]).sum()),   # 1 = l'ottimo e' il piu' probabile
        auc_pref=r0["valutazione"]["preferito"]["auc"]["media"],
        sq_ottimo=sum(s == ottimo_nomi for s in sq),
        auc_sq=[e["valutazione"]["selezione"]["auc"]["media"] for e in righe],
        auc_ottimo=r0["valutazione"]["qubo"]["auc_ottimo"]["media"],
        auc_prime=r0["valutazione"]["qubo"]["auc_prime_lasso"]["media"],
        kappa_rip=float(np.mean([kuncheva(x, y, n) for x, y in coppie])) if coppie else None,
        sq=sq, ottimo_nomi=ottimo_nomi,
        p_var={per_nomi[int(x)]: prob[x] / v for x in valide},
        p_qub={per_qubit[int(x)]: prob[x] / v for x in valide},
        passi=a["passi_con_errori"], arresto=a["arresto_con_errori"], angoli_dati=a["angoli_dati"])


def riferimento(c: dict, tutte: dict) -> dict | None:
    """C2 e C4 si confrontano con C1, C3 con lo schema senza permutazione di C2."""
    n = c["n"]
    if c["campagna"] == "C1":
        return None
    if c["campagna"] == "C3":
        return tutte.get(("C2", n, 0, 0, "schema"))
    return tutte.get(("C1", n, 0, 0, "nessuno"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dimensioni", type=int, nargs="+", default=[5, 10])
    ap.add_argument("--uscita", type=Path)
    ap.add_argument("--registro", type=Path, default=REGISTRO)
    ap.add_argument("--etichetta", default=ETICHETTA)
    args = ap.parse_args()

    gruppi = defaultdict(list)
    for riga in open(args.registro):
        e = json.loads(riga)
        c = e["configurazione"]
        if (e.get("campagna") or "").endswith(f"-{args.etichetta}") and c["n"] in args.dimensioni:
            gruppi[(e["campagna"].split("-")[0], c["n"], c["ampiezza"], c["replica"], c["errori"])].append(e)

    auc = {}
    for chiave, righe in gruppi.items():
        if chiave[0] == "C1":
            auc[chiave[1]] = tabella_auc(righe[0])
    tutte = {chiave: configurazione(righe, auc[chiave[1]]) for chiave, righe in sorted(gruppi.items())}

    for c in tutte.values():
        rif = riferimento(c, tutte)
        c["V_var"] = c["V_qub"] = c["kappa_rif"] = c["angoli_diff"] = None
        if rif is not None:
            c["V_var"], c["V_qub"] = distanza(c["p_var"], rif["p_var"]), distanza(c["p_qub"], rif["p_qub"])
            c["kappa_rif"] = float(np.mean([kuncheva(x, y, c["n"]) for x in c["sq"] for y in rif["sq"]]))
            c["angoli_diff"] = float(np.abs(c["angoli"] - rif["angoli"]).max())
            c["dA1"], c["dA2"] = c["A1"] - rif["A1"], c["A2"] - rif["A2"]
            c["stesso_ottimo"] = c["ottimo_nomi"] == rif["ottimo_nomi"]

    righe_uscita = []
    for n in args.dimensioni:
        sel = [c for c in tutte.values() if c["n"] == n]
        if not sel:
            continue
        c1 = next(c for c in sel if c["campagna"] == "C1")
        G = comb(n, c1["k"])
        print(f"\nn = {n}: AUC(S*) {c1['auc_ottimo']:.4f}, AUC(prime 3 LASSO) {c1['auc_prime']:.4f}, "
              f"AUC(S_pref di C1) {c1['auc_pref']:.4f}, "
              f"gruppi validi {G}; a caso A1 = {c1['A1_caso']:.3f}, A2 = 1 volta, A3 circa {1 / G:.3f}")
        print(f"{'camp':4} {'K2':10} {'K3':15} {'A1':>6} {'A2xG':>5} {'A3':>11} {'rS*':>3} {'rPr':>3} {'SQ=S*':>5} "
              f"{'AUC(SQ)':>7} {'AUCsel':>6} {'k_rip':>5} {'V_var':>6} {'V_qub':>6} {'k_rif':>5}")
        ordine = {"C1": 0, "C2": 1, "C3": 2, "C4": 3}
        for c in sorted(sel, key=lambda c: (ordine[c["campagna"]], ORDINE_ERRORI.index(c["errori"]),
                                            c["ampiezza"], c["replica"])):
            k2 = f"{c['ampiezza']}% n.{c['replica'] + 1}" if c["ampiezza"] else "-"
            fmt = lambda x, f: "" if x is None else format(x, f)  # noqa: E731
            print(f"{c['campagna']:4} {k2:10} {c['errori']:15} {c['A1']:6.3f} {c['A2_volte_caso']:5.2f} "
                  f"{c['A3']:5.3f}±{c['A3_es']:.3f} {c['pos_ottimo']:3d} {c['pos_pref']:3d} "
                  f"{c['sq_ottimo']}/{c['ripetizioni']:<3} {np.mean(c['auc_sq']):7.4f} {c['auc_sel']:6.4f} "
                  f"{fmt(c['kappa_rip'], '5.2f'):>5} {fmt(c['V_var'], '6.3f'):>6} {fmt(c['V_qub'], '6.3f'):>6} "
                  f"{fmt(c['kappa_rif'], '5.2f'):>5}")
        c4 = [c for c in sel if c["campagna"] == "C4"]
        if c4:
            print(f"controllo C4 ({len(c4)} config.): max |dA1| {max(abs(c['dA1']) for c in c4):.1e}, "
                  f"max |dA2| {max(abs(c['dA2']) for c in c4):.1e}, max V_var {max(c['V_var'] for c in c4):.1e}, "
                  f"max diff. angoli {max(c['angoli_diff'] for c in c4):.1e}, "
                  f"stesso ottimo {sum(c['stesso_ottimo'] for c in c4)}/{len(c4)}")
        for c in sel:
            righe_uscita.append({k: (sorted(v) if isinstance(v, frozenset) else v) for k, v in c.items()
                                 if k not in ("p_var", "p_qub", "sq", "angoli")}
                                | dict(sq=[sorted(s) for s in c["sq"]], angoli=c["angoli"].tolist()))
    if args.uscita:
        args.uscita.write_text(json.dumps(dict(etichetta=args.etichetta, B=B, seme_estrazioni=SEME_SEL,
                                               configurazioni=righe_uscita), indent=1, default=float))
        print(f"\nsalvato {args.uscita}")


if __name__ == "__main__":
    main()
