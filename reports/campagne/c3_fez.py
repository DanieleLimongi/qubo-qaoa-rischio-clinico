"""C3 con il rumore di ibm_fez: baseline con permutazioni ed errori, a 5 e 10 qubit, 3 strati, lambda tarato.

Le 9 permutazioni sono quelle di C3 del 04/11 (ripetizione 0): dal registro si prendono il QUBO
permutato e le variabili per qubit. I qubit fisici restano quelli della prova senza permutazioni
(strati_lambda_fez_20261106.txt), quindi una permutazione sposta le variabili da un qubit fisico
all'altro. Gli angoli senza errori non dipendono dalla permutazione: sono quelli della baseline a 3
strati (baseline_p3_20261106.json) per ogni lam candidato. Per ogni permutazione, e per il
riferimento senza permutazione, lam si tara come nel servizio: 9 candidati, misure con il rumore di
ibm_fez, criterio = energia media del gruppo restituito (taratura_lambda_errori.py). KPI al lam scelto.

La domanda di C3 e' se la scelta segue le variabili o i qubit. Al lam scelto per il riferimento si
confrontano le distribuzioni fra i gruppi validi di ogni permutazione e del riferimento, con la
distanza in variazione totale: V_var sui gruppi di variabili, V_qub sui gruppi di qubit. Se la scelta
segue le variabili, V_var e' piccola e V_qub grande; se segue i qubit, il contrario.

Dalla radice del progetto, con il servizio di valutazione acceso:
    .venv/bin/python -u reports/campagne/c3_fez.py
"""

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore")
S = Path(__file__).resolve().parent
sys.path.insert(0, str(S))
import mixer_xy as X  # noqa: E402
import taratura_lambda_auto as T  # noqa: E402
import taratura_lambda_errori as E  # noqa: E402
from analisi_campagne import REGISTRO  # noqa: E402
from strati_lambda_fez import Fez, logico  # noqa: E402
from circuito import ising  # noqa: E402

DISPOSIZIONE = {5: [125, 124, 126, 117, 123], 10: [126, 125, 127, 124, 123, 117, 136, 143, 144, 145]}
BASE = S / "baseline_p3_20261106.json"
USCITA = S / "c3_fez_20261106.json"


def permutazioni(n):
    """Le permutazioni di C3 del 04/11 (ripetizione 0) dal registro, in ordine di ampiezza e replica."""
    out = []
    for r in open(REGISTRO):
        e = json.loads(r)
        c = e["configurazione"]
        if (e.get("campagna") or "").startswith("C3-20261104") and c["ripetizione"] == 0 and c["n"] == n:
            out.append(((c["ampiezza"], c["replica"]), f"{c['ampiezza']}% rep.{c['replica']}", e["qubo"]))
    return [(nome, q) for _, nome, q in sorted(out, key=lambda t: t[0])]


def distanza(p, q):
    return 0.5 * sum(abs(p.get(s, 0.0) - q.get(s, 0.0)) for s in set(p) | set(q))


def main():
    fez = Fez()
    base = {(r["n"], r["lam"]): r for r in json.loads(BASE.read_text())}
    uscita = []
    for n in (5, 10):
        t0 = time.time()
        ist = X.istanze([n])[n]
        lam0, alfa = ist["qubo"]["peso_vincolo"], ist["conf"]["alfa"]
        QP = np.diag(np.full(n, 1.0 - 2 * X.K)) + 2 * np.triu(np.ones((n, n)), 1)
        fez.disposizione = DISPOSIZIONE[n]
        val, rif = None, None
        print(f"\nn = {n}: qubit fisici {fez.disposizione}", flush=True)
        print(f"{'permutazione':>14} {'lam scelto':>10} {'criterio':>9} {'A1':>6} {'P(S*)':>8} {'posto':>5} {'A3':>6} "
              f"{'gruppi':>6} {'AUC att.':>8} {'V_var':>6} {'V_qub':>6} {'s':>4}", flush=True)
        for nome, q in [("riferimento", ist["qubo"])] + permutazioni(n):
            t = time.time()
            Q, c = np.array(q["matrice"]), q["costante"]
            interi, dv, qb = X.gruppi_validi(Q, c, n)
            nomi = [tuple(q["variabili_per_qubit"][i] for i in riga) for riga in qb]
            j = int(np.argmin(dv))
            if val is None:          # l'AUC di un gruppo di variabili non dipende dalla permutazione
                val = X.Valutazione(ist, list(nomi[j]))
            passi = {}
            for d in range(T.MAX_DIMEZZAMENTI + 1):
                lam = lam0 / 2 ** d
                h, J = ising(Q + (lam - lam0) * QP)
                pr, cz = fez.prob(logico(h, J, np.array(base[(n, lam)]["angoli"])))
                crit, _, vuote = E.energia_attesa(pr, interi, dv, alfa, X.SEME + 1)
                passi[lam] = (crit, pr, vuote)
            lam_s = min(passi, key=lambda x: passi[x][0])
            crit, pr, vuote = passi[lam_s]
            cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, interi]
            r = X.indicatori(pr[interi], pr[interi].sum(), cont, j, nomi, val)
            lam_r = lam_s if rif is None else rif["lam"]       # le distanze al lam del riferimento
            pv = passi[lam_r][1][interi] / passi[lam_r][1][interi].sum()
            dvar = {frozenset(nomi[t]): float(pv[t]) for t in range(len(interi))}
            dqub = {frozenset(int(x) for x in qb[t]): float(pv[t]) for t in range(len(interi))}
            if rif is None:
                rif = dict(lam=lam_s, var=dvar, qub=dqub)
            v_var, v_qub = distanza(dvar, rif["var"]), distanza(dqub, rif["qub"])
            uscita.append(dict(n=n, permutazione=nome, variabili_per_qubit=q["variabili_per_qubit"], lam=lam_s,
                               criterio=crit, esecuzioni_senza_valide=vuote, V_var=v_var, V_qub=v_qub,
                               criteri={str(k): v[0] for k, v in passi.items()}, secondi=time.time() - t, **r))
            print(f"{nome:>14} {lam_s:10.5f} {crit:9.5f} {r['A1']:6.3f} {100 * r['p_ottimo']:7.3f}% {r['posto']:5d} "
                  f"{100 * r['A3']:5.1f}% {r['gruppi_scelti']:6d} {r['auc_attesa']:8.4f} {v_var:6.3f} {v_qub:6.3f} "
                  f"{time.time() - t:4.0f}", flush=True)
            USCITA.write_text(json.dumps(uscita, indent=1))
        perm = [x for x in uscita if x["n"] == n and x["permutazione"] != "riferimento"]
        print(f"n = {n}: A3 nelle 9 permutazioni da {100 * min(x['A3'] for x in perm):.1f}% a "
              f"{100 * max(x['A3'] for x in perm):.1f}% (media {100 * np.mean([x['A3'] for x in perm]):.1f}%); "
              f"S* primo in {sum(x['posto'] == 1 for x in perm)}/9; V_var > V_qub in "
              f"{sum(x['V_var'] > x['V_qub'] for x in perm)}/9; {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
