"""Taratura automatica di lambda con gli errori dei qubit, a 5 e 10 qubit.

Stessa regola della v2 (taratura_lambda_auto.py), con le due correzioni della revisione esterna:
- un'esecuzione senza misure valide vale alfa, il limite superiore dell'energia di un gruppo
  valido (il servizio QUBO divide rilevanza e ridondanza per il massimo), invece del peggiore
  gruppo valido, che richiedeva di enumerarli tutti;
- il criterio si stima da 2.000 esecuzioni da 8.192 misure invece di 20.
Per ogni lambda candidato gli angoli sono quelli trovati senza errori dalla versione veloce
(taratura_lambda_veloce_20261105.json), come nell'esperimento senza rifinitura del 04/11; le
misure vengono dal circuito con gli errori, con le quattro impostazioni di C2 (vettori per qubit
presi dal registro, ripetizione 0, senza permutazione). Il circuito e' quello del servizio QAOA
(Qiskit Aer, matrice densita') sulla matrice QUBO con il peso lambda al posto di 0,5. La
taratura sceglie lambda solo da queste misure; A3 e gli altri KPI si calcolano dopo, su 2.000
estrazioni con un altro seme. La riga senza errori e' il riferimento, con la stessa regola.

Dalla radice del progetto, con il servizio di valutazione acceso:
    .venv/bin/python reports/campagne/taratura_lambda_errori.py
"""

import json
import sys
import time
from pathlib import Path

import numpy as np

S = Path(__file__).resolve().parent
sys.path.insert(0, str(S))
import mixer_xy as X  # noqa: E402
import due_angoli as D  # noqa: E402
import taratura_lambda_auto as T  # noqa: E402
from analisi_campagne import ORDINE_ERRORI, REGISTRO  # noqa: E402
from circuito import Simulatore, energie  # noqa: E402

VELOCE = S / "taratura_lambda_veloce_20261105.json"
R_ESECUZIONI = 2000


def vettori_errori(n):
    """Gli errori per qubit delle configurazioni di C2 (ripetizione 0), dal registro."""
    out = {"nessuno": [0.0] * n}
    for r in open(REGISTRO):
        e = json.loads(r)
        c = e["configurazione"]
        if (e.get("campagna") or "").startswith("C2-20261104") and c["ripetizione"] == 0 and c["n"] == n:
            out[c["errori"]] = e["qaoa"]["errori"]
    return out


def energia_attesa(p, interi, dv, alfa, seme):
    """Energia media del gruppo valido piu' frequente in R_ESECUZIONI esecuzioni da 8.192 misure;
    un'esecuzione senza misure valide vale alfa."""
    c = np.random.default_rng(seme).multinomial(X.MISURE, p, size=R_ESECUZIONI)[:, interi]
    vuote = c.sum(axis=1) == 0
    e = np.where(vuote, alfa, dv[np.argmax(c, axis=1)])
    return float(e.mean()), float(e.std()), int(vuote.sum())


def main():
    veloce = {(r["n"], r["lam"]): r for r in json.loads(VELOCE.read_text())}
    uscita, sintesi = [], []
    for n, ist in sorted(X.istanze([5, 10]).items()):
        q = ist["qubo"]
        Q, c, lam0, alfa = np.array(q["matrice"]), q["costante"], q["peso_vincolo"], ist["conf"]["alfa"]
        interi, dv, qb = X.gruppi_validi(Q, c, n)
        nomi = [tuple(q["variabili_per_qubit"][i] for i in riga) for riga in qb]
        j = int(np.argmin(dv))
        val = X.Valutazione(ist, list(nomi[j]))
        m = np.array([bin(i).count("1") for i in range(1 << n)])
        P = (m - X.K) ** 2
        F = energie(Q, c) - lam0 * P
        # penalita' (m - k)^2 come nel servizio QUBO: diagonale 1 - 2k, sopra la diagonale 2, costante k^2
        QP = np.diag(np.full(n, 1.0 - 2 * X.K)) + 2 * np.triu(np.ones((n, n)), 1)
        vettori = vettori_errori(n)
        print(f"\nn = {n}: {len(interi)} gruppi validi, A3 a caso {100 / len(interi):.2f}%; energia di S* {dv[j]:.5f}")
        for nome in ORDINE_ERRORI:
            t = time.time()
            print(f"errori {nome}: {[round(e, 4) for e in vettori[nome]]}")
            print(f"{'lam':>9} {'criterio':>9} {'dev.st.':>7} {'vuote':>5} {'A1':>6} {'P(S*)':>8} {'A2xG':>5} "
                  f"{'posto':>5} {'A3':>6} {'gruppi':>6} {'AUC att.':>8}")
            passi = []
            for d in range(T.MAX_DIMEZZAMENTI + 1):
                lam = lam0 / 2 ** d
                a = np.array(veloce[(n, lam)]["angoli"])
                Ql, cl = Q + (lam - lam0) * QP, c + (lam - lam0) * X.K ** 2
                assert np.abs(energie(Ql, cl) - (F + lam * P)).max() < 1e-9
                sim = Simulatore(Ql, vettori[nome])
                if nome == "nessuno":   # il circuito del servizio coincide con quello delle prove senza errori
                    scarto = np.abs(sim.probabilita(a, errori=False)
                                    - D.Circuito(F + lam * P, lam * P, F, n).prob(a, False)).max()
                    assert scarto < 1e-9, scarto
                p = np.clip(sim.probabilita(a), 0, None)
                p = p / p.sum()
                crit, dev, vuote = energia_attesa(p, interi, dv, alfa, X.SEME + 1)
                cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, p, size=X.B)[:, interi]
                r = X.indicatori(p[interi], p[interi].sum(), cont, j, nomi, val)
                passi.append(dict(n=n, errori=nome, vettore=list(vettori[nome]), lam=lam, criterio=crit,
                                  deviazione=dev, esecuzioni_senza_valide=vuote, **r))
                print(f"{lam:9.5f} {crit:9.5f} {dev:7.4f} {vuote:5d} {r['A1']:6.3f} {100 * r['p_ottimo']:7.3f}% "
                      f"{r['A2xG']:5.2f} {r['posto']:5d} {100 * r['A3']:5.1f}% {r['gruppi_scelti']:6d} "
                      f"{r['auc_attesa']:8.4f}")
            s = min(passi, key=lambda x: x["criterio"])
            for x in passi:
                x["scelto"] = x is s
            uscita.extend(passi)
            sintesi.append((n, nome, s, passi[0], max(passi, key=lambda x: x["A3"])))
            print(f"lam scelto: {s['lam']:.5f}; {time.time() - t:.0f} s")
            (S / "taratura_lambda_errori_20261105.json").write_text(json.dumps(uscita, indent=1))
    print("\nRiepilogo: A3, A1, posto di S* e AUC attesa con lam 0,5 e con il lam scelto dalle misure; "
          "il miglior A3 fra i candidati")
    print(f"{'n':>3} {'errori':16} {'lam scelto':>10} {'A3 0,5':>7} {'A3 scelto':>9} {'A3 migliore':>14} "
          f"{'A1 0,5':>6} {'A1 sc.':>6} {'posto':>7} {'AUC 0,5':>7} {'AUC sc.':>7}")
    for n, nome, s, z, b in sintesi:
        print(f"{n:3d} {nome:16} {s['lam']:10.5f} {100 * z['A3']:6.1f}% {100 * s['A3']:8.1f}% "
              f"{100 * b['A3']:6.1f}% ({b['lam']:.4f}) {z['A1']:6.3f} {s['A1']:6.3f} {z['posto']:3d}->{s['posto']:<3d} "
              f"{z['auc_attesa']:7.4f} {s['auc_attesa']:7.4f}")


if __name__ == "__main__":
    main()
