"""Taratura automatica di lambda, valida per qualunque dataset: prova senza errori a 5, 10 e 12.

Seconda versione. La prima (risultati in taratura_lambda_auto_20261105.txt) stimava il
criterio ricampionando le misure di una sola esecuzione e si fermava al primo passo senza
miglioramento: a 10 e 12 qubit, dove la distribuzione e' piatta, il ricampionamento ripete
soprattutto il gruppo piu' frequente di quell'esecuzione, la stima oscilla piu' delle
differenze fra un lam e il successivo e la regola si e' fermata a 0,5 e 0,25. Ora il
criterio si stima da R_ESECUZIONI esecuzioni indipendenti e si provano tutti i candidati.

Regola, che usa solo le misure:
1. candidati: il peso del QUBO, lam0 (0,5: Proposizione 1), dimezzato da 0 a
   MAX_DIMEZZAMENTI volte;
2. a ogni passo il QAOA si esegue come nel servizio (un angolo di costo, mescolamento RX,
   4 strati, stessa ricerca; griglia di gamma con il passo del servizio su [0, 2pi/lam)) e si
   fanno 8.192 misure;
3. criterio: l'energia attesa del gruppo che la pipeline restituisce, stimata con
   R_ESECUZIONI esecuzioni indipendenti da 8.192 misure: in ognuna S_Q e' il gruppo valido
   piu' frequente e se ne prende l'energia; il criterio e' la media. Contiene il compromesso: un
   lam piu' piccolo concentra le misure sui gruppi buoni ma ne lascia valide di meno, e con
   poche misure valide la scelta diventa instabile. Calcolare l'energia di un gruppo misurato
   non richiede di conoscere gli altri gruppi;
4. si sceglie il candidato con il criterio piu' basso.
Il controllo con l'ottimo (A3) si fa solo dopo la scelta. Il criterio esatto (estrazioni dalle
probabilita' esatte invece che dalle misure) e' riportato come confronto.

Dalla radice del progetto, con il servizio di valutazione acceso:
    .venv/bin/python reports/campagne/taratura_lambda_auto.py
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
from circuito import energie  # noqa: E402

MAX_DIMEZZAMENTI, R_ESECUZIONI = 8, 20


def energia_attesa(p, interi, dv, seme, esecuzioni):
    """Energia media del gruppo valido piu' frequente in `esecuzioni` esecuzioni da 8.192 misure."""
    c = np.random.default_rng(seme).multinomial(X.MISURE, p / p.sum(), size=esecuzioni)[:, interi]
    e = np.where(c.sum(axis=1) > 0, dv[np.argmax(c, axis=1)], dv.max())
    return float(e.mean()), float(e.std())


def main():
    uscita = []
    for n, ist in sorted(X.istanze([5, 10, 12]).items()):
        q = ist["qubo"]
        Q, c, lam0 = np.array(q["matrice"]), q["costante"], q["peso_vincolo"]
        interi, dv, qb = X.gruppi_validi(Q, c, n)
        nomi = [tuple(q["variabili_per_qubit"][i] for i in riga) for riga in qb]
        j = int(np.argmin(dv))
        val = X.Valutazione(ist, list(nomi[j]))
        m = np.array([bin(i).count("1") for i in range(1 << n)])
        P = (m - X.K) ** 2
        F = energie(Q, c) - lam0 * P
        print(f"\nn = {n}: {len(interi)} gruppi validi, A3 a caso {100 / len(interi):.2f}%; energia di S* {dv[j]:.5f}")
        print(f"{'lam':>9} {'criterio':>9} {'esatto':>9} {'dev.st.':>7} {'A1':>6} {'A2xG':>5} {'posto':>5} "
              f"{'A3':>6} {'gruppi':>6} {'AUC att.':>8} conv. secondi")
        passi = []
        for d in range(MAX_DIMEZZAMENTI + 1):
            t = time.time()
            lam = lam0 / 2 ** d
            circ = D.Circuito(F + lam * P, lam * P, F, n)
            n_g = int(round(X.N_GAMMA * X.LAM_SERVIZIO / lam))
            a, conv = X.ricerca(lambda x: circ.energia(x, False),
                                np.linspace(0, 2 * np.pi / lam, n_g, endpoint=False),
                                np.linspace(0, np.pi, X.N_BETA, endpoint=False))
            p = circ.prob(a, False)
            crit, _ = energia_attesa(p, interi, dv, X.SEME + 1, R_ESECUZIONI)
            esatto, dev = energia_attesa(p, interi, dv, X.SEME, X.B)
            cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, p / p.sum(), size=X.B)[:, interi]
            r = X.indicatori(p[interi], p[interi].sum(), cont, j, nomi, val)
            passi.append(dict(n=n, lam=lam, criterio=crit, criterio_esatto=esatto, deviazione=dev,
                              convergente=bool(conv), secondi=time.time() - t, angoli=np.asarray(a).tolist(), **r))
            print(f"{lam:9.5f} {crit:9.5f} {esatto:9.5f} {dev:7.4f} {r['A1']:6.3f} {r['A2xG']:5.2f} {r['posto']:5d} "
                  f"{100 * r['A3']:5.1f}% {r['gruppi_scelti']:6d} {r['auc_attesa']:8.4f} {str(conv):5} "
                  f"{passi[-1]['secondi']:5.0f}")
        scelto = min(passi, key=lambda s: s["criterio"])["lam"]
        scelto_esatto = min(passi, key=lambda s: s["criterio_esatto"])["lam"]
        for s in passi:
            s["scelto"] = s["lam"] == scelto
        print(f"lam scelto con {R_ESECUZIONI} esecuzioni: {scelto:.5f}; con le probabilita' esatte: {scelto_esatto:.5f}")
        uscita.extend(passi)
        (S / "taratura_lambda_auto_v2_20261105.json").write_text(json.dumps(uscita, indent=1))


if __name__ == "__main__":
    main()
