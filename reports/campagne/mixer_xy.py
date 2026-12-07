"""Prova esplorativa: QAOA con il mixer XY, senza errori, a confronto con il QAOA attuale.

Varianti, ciascuna con una sola modifica rispetto al servizio:
- attuale: gli angoli del registro (C1: un angolo di costo, mescolamento RX, lam = 0,5);
- lambda di Brandhofer: come il servizio, con la penalita' piu' piccola che soddisfa il criterio
  di Brandhofer et al. (2023): la migliore configurazione non valida resta sopra la meta' fra
  l'ottimo e la media dei gruppi validi. La griglia di gamma ha il passo del servizio (4pi/96)
  e copre il periodo della penalita', [0, 2pi/lam);
- XY ad anello e XY completo: si parte dallo stato di Dicke (tutti e soli i gruppi validi, con
  la stessa ampiezza) e il mescolamento applica exp(-i beta (XX + YY)/2) a ogni coppia del
  mixer, che scambia una variabile scelta con una non scelta (Hadfield et al. 2019). Il numero
  di variabili non cambia e la penalita' non serve. Anello: coppie vicine, prima le pari e poi
  le dispari, come a ottobre (src/qaoa_xy.py). Completo: tutte le coppie, in n-1 turni di
  coppie disgiunte (girone all'italiana). Senza penalita' l'energia non ha periodo: gamma copre
  [0, 4pi/B), con B la fascia delle energie dei gruppi validi, cioe' la griglia del servizio
  sulle energie riscalate a fascia 1. beta copre [0, 2pi) con 16 valori, lo stesso passo del
  servizio, perche' il mescolamento XY non ha periodo pi.

Ricerca come nel servizio: griglia sul primo strato, i tre punti migliori, tre percorsi fino a
4 strati con le due partenze (ultimo strato ripetuto e strato nullo), BFGS con differenze
centrali fino a gradiente 1e-5, il percorso di energia minima. Indicatori come nell'analisi
delle campagne: 8.192 misure, 2.000 estrazioni con seme 2026, AUC dal servizio di valutazione
sullo sviluppo (non il test).

Istanze: C1 a 5, 10 e 12 variabili dal registro; a 20, 30 e 40 variabili LASSO e QUBO dei
servizi, con le stesse impostazioni (k = 3, alfa = 0,5). Oltre 12 variabili solo l'XY,
simulato sui soli gruppi validi (C(n,3) ampiezze invece di 2^n), verificato contro Qiskit.

Dalla radice del progetto, con i servizi accesi:
    .venv/bin/python reports/campagne/mixer_xy.py --dimensioni 5 10 12 20 30 40
"""

import argparse
import itertools
import json
import sys
import time
from math import comb
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

S = Path(__file__).resolve().parent
sys.path.insert(0, str(S))
from analisi_campagne import VALUTAZIONE, chiama  # noqa: E402
from circuito import energie, ising  # noqa: E402
from pipeline import Configurazione, lasso, qubo  # noqa: E402
import due_angoli as D  # noqa: E402

URL_LASSO, URL_QUBO = "http://localhost:8001", "http://localhost:8002"
ISTANZE = S / "mixer_xy_istanze.json"
STRATI, N_GAMMA, N_BETA = 4, 96, 8
TOL, PASSO, ITERAZIONI = 1e-5, 1e-6, 200
MISURE, B, SEME = 8192, 2000, 2026
K, LAM_SERVIZIO = 3, 0.5


# ------------------------------------------------------------------ istanze

def istanze(dimensioni):
    """Variabili del LASSO e QUBO per ogni n: dal registro (C1) fino a 12, dai servizi oltre."""
    salvate = json.loads(ISTANZE.read_text()) if ISTANZE.exists() else {}
    out, base = {}, None
    for f, camp in D.FONTI:
        for r in open(f):
            e = json.loads(r)
            c = e["configurazione"]
            if e.get("campagna") != camp or c["ripetizione"] != 0:
                continue
            base = base or c
            if c["n"] in dimensioni:
                out[c["n"]] = dict(conf=c, variabili=e["lasso"]["variabili"], qubo=e["qubo"],
                                   angoli=e["qaoa"]["angoli_gamma"] + e["qaoa"]["angoli_beta"])
    for n in dimensioni:
        if n in out:
            continue
        if str(n) not in salvate:
            c = Configurazione(dataset=base["dataset"], impronta=None, colonna_esito=base["colonna_esito"],
                               colonna_gruppo=base["colonna_gruppo"], n=n, k=K, alfa=base["alfa"], strati=STRATI)
            rl, _ = lasso(URL_LASSO, c)
            salvate[str(n)] = dict(conf=dict(base, n=n), variabili=rl["variabili"], lasso_esatto=rl["esatto"],
                                   qubo=qubo(URL_QUBO, c, rl["variabili"]))
            ISTANZE.write_text(json.dumps(salvate))
        out[n] = salvate[str(n)]
    return out


def gruppi_validi(Q, c, n):
    """I gruppi di K variabili come interi crescenti (il bit q e' il qubit q), con energia e qubit."""
    qb = np.array(list(itertools.combinations(range(n), K)), dtype=np.int64)
    interi = np.left_shift(np.int64(1), qb).sum(axis=1)
    E = c + Q[qb, qb].sum(axis=1)
    for a, b in itertools.combinations(range(K), 2):
        E = E + Q[qb[:, a], qb[:, b]]
    o = np.argsort(interi)
    return interi[o], E[o], qb[o]


# --------------------------------------------------------------- mixer XY

def coppie_anello(n):
    """(0,1), (2,3), ... poi (1,2), (3,4), ... e (0,n-1), come in src/qaoa_xy.py."""
    pari = [(q, q + 1) for q in range(0, n - 1, 2)]
    return pari + [(q, q + 1) for q in range(1, n - 1, 2)] + [(0, n - 1)]


def coppie_complete(n):
    """Tutte le coppie in n-1 turni di coppie disgiunte (metodo del cerchio)."""
    m = n + n % 2
    giro, coppie = list(range(m)), []
    for _ in range(m - 1):
        for i in range(m // 2):
            a, b = sorted((giro[i], giro[m - 1 - i]))
            if b < n:
                coppie.append((a, b))
        giro = [giro[0], giro[-1]] + giro[1:-1]
    assert len(set(coppie)) == n * (n - 1) // 2
    return coppie


class XY:
    """QAOA con mixer XY sui soli gruppi validi: stato di Dicke, costo e scambi."""

    def __init__(self, interi, dv, coppie):
        self.dv, self.perm = dv, []
        for q, r in coppie:
            diversi = np.flatnonzero(((interi >> q) & 1) != ((interi >> r) & 1))
            bersaglio = interi[diversi] ^ ((1 << q) | (1 << r))
            partner = np.searchsorted(interi, bersaglio)
            assert (interi[partner] == bersaglio).all(), "lo scambio e' uscito dai gruppi validi"
            self.perm.append((diversi, partner))

    def prob(self, a):
        p = len(a) // 2
        psi = np.full(len(self.dv), len(self.dv) ** -0.5, dtype=complex)
        for g, b in zip(a[:p], a[p:]):
            psi *= np.exp(-1j * g * self.dv)
            c, s = np.cos(b), -1j * np.sin(b)
            for sub, part in self.perm:          # exp(-i b (XX+YY)/2) sulla coppia
                psi[sub] = c * psi[sub] + s * psi[part]
        return np.abs(psi) ** 2

    def energia(self, a):
        return float(self.prob(a) @ self.dv)


def verifica_qiskit(Q, n, interi, dv, rng):
    """Il mixer XY sui soli gruppi validi contro la simulazione completa di Qiskit."""
    from qiskit import QuantumCircuit
    from qiskit_aer import AerSimulator
    h, J = ising(Q)
    dicke = np.zeros(1 << n, dtype=complex)
    dicke[interi] = len(interi) ** -0.5
    scarti = []
    for coppie in (coppie_anello(n), coppie_complete(n)):
        a = rng.uniform(0, 2, 4)
        qc = QuantumCircuit(n)
        qc.initialize(dicke, range(n))
        for g, b in zip(a[:2], a[2:]):
            for i in range(n):
                qc.rz(2 * g * h[i], i)
            for i, j in itertools.combinations(range(n), 2):
                if J[i, j]:
                    qc.rzz(2 * g * J[i, j], i, j)
            for q, r in coppie:
                qc.rxx(b, q, r)
                qc.ryy(b, q, r)
        qc.save_probabilities()
        pq = np.asarray(AerSimulator(method="statevector").run(qc).result().data()["probabilities"])
        scarti.append(max(np.abs(pq[interi] - XY(interi, dv, coppie).prob(a)).max(), 1 - pq[interi].sum()))
    return max(scarti)


# ---------------------------------------------------------------- ricerca

def bfgs(f, partenze):
    """Come nel servizio: BFGS con differenze centrali da ogni partenza, si tiene il migliore."""
    def fg(a):
        g = np.empty(len(a))
        for j in range(len(a)):
            su, giu = a.copy(), a.copy()
            su[j] += PASSO
            giu[j] -= PASSO
            g[j] = (f(su) - f(giu)) / (2 * PASSO)
        return f(a), g

    migliore, valore, conv = None, np.inf, False
    for x0 in partenze:
        x0 = np.asarray(x0, float)
        v0 = f(x0)
        r = minimize(fg, x0, jac=True, method="BFGS", options=dict(maxiter=ITERAZIONI, gtol=TOL, norm=np.inf))
        x, e = (r.x, float(r.fun)) if r.fun <= v0 + 1e-12 else (x0, v0)
        if e < valore:
            migliore, valore, conv = x, e, bool(np.max(np.abs(r.jac)) <= TOL)
    return migliore, valore, conv


def ricerca(f, gamma, beta):
    """Griglia sul primo strato, tre percorsi fino a STRATI, il percorso di energia minima."""
    punti = sorted((np.array([g, b]) for g in gamma for b in beta), key=f)
    percorsi = []
    for x in punti[:3]:
        a, e, conv = bfgs(f, [x])
        for _ in range(2, STRATI + 1):
            p = len(a) // 2
            a, e, conv = bfgs(f, [np.concatenate([a[:p], a[p - 1:p], a[p:], a[-1:]]),
                                  np.concatenate([a[:p], [0.0], a[p:], [0.0]])])
        percorsi.append((e, a, conv))
    e, a, conv = min(percorsi, key=lambda t: t[0])
    return a, conv


# ------------------------------------------------------------- indicatori

class Valutazione:
    """AUC dei gruppi dal servizio di valutazione, una chiamata per gruppo."""

    def __init__(self, ist, ottimo):
        self.c, self.var, self.ottimo, self.cache = ist["conf"], ist["variabili"], ottimo, {}

    def auc(self, gruppo):
        g = frozenset(gruppo)
        if g not in self.cache:
            v = chiama(VALUTAZIONE, "/valuta", dict(
                dataset=self.c["dataset"], colonna_esito=self.c["colonna_esito"],
                colonna_gruppo=self.c["colonna_gruppo"], variabili=self.var, k=K,
                ottimo=self.ottimo, selezione=sorted(g)))
            self.cache[g] = v["selezione"]["auc"]["media"]
        return self.cache[g]


def indicatori(prob_valide, A1, conteggi, j, nomi, val):
    """KPI dalle probabilita' esatte dei gruppi validi e dalle 2.000 estrazioni di 8.192 misure."""
    pv = prob_valide / A1
    scelte = np.argmax(conteggi, axis=1)          # a parita' l'indice piu' basso, come nel servizio
    uniche = np.unique(scelte)
    auc = {s: val.auc(nomi[s]) for s in uniche}
    return dict(A1=float(A1), p_ottimo=float(pv[j]), A2xG=float(len(pv) * pv[j]),
                posto=1 + int((pv > pv[j]).sum()), A3=float(np.mean(scelte == j)),
                gruppi_scelti=len(uniche), auc_attesa=float(np.mean([auc[s] for s in scelte])))


# ------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dimensioni", type=int, nargs="+", default=[5, 10, 12, 20, 30, 40])
    args = ap.parse_args()
    rng = np.random.default_rng(SEME)
    due = {(r["n"], r["variante"]): r for r in json.loads((S / "due_angoli_20261105.json").read_text())}
    uscita = json.loads((S / "mixer_xy_20261105.json").read_text()) if (S / "mixer_xy_20261105.json").exists() else []
    for n, ist in sorted(istanze(args.dimensioni).items()):
        t0 = time.time()
        q = ist["qubo"]
        Q, c, lam = np.array(q["matrice"]), q["costante"], q["peso_vincolo"]
        interi, dv, qb = gruppi_validi(Q, c, n)
        G = len(interi)
        nomi = [tuple(q["variabili_per_qubit"][i] for i in riga) for riga in qb]
        j = int(np.argmin(dv))
        val = Valutazione(ist, list(nomi[j]))
        prime = tuple(ist["variabili"][:K])
        if n <= 12:
            d = energie(Q, c)
            assert np.allclose(d[interi], dv), "energie dei gruppi diverse dal servizio"
            auc_caso = float(np.mean([val.auc(g) for g in nomi]))
            scarto = verifica_qiskit(Q, n, interi, dv, rng) if n <= 10 else None
        else:
            auc_caso = float(np.mean([val.auc(nomi[i]) for i in rng.choice(G, 200, replace=False)]))
            scarto = None
        print(f"\nn = {n}: {G} gruppi validi; a caso A2 = 1, A3 = {100 / G:.3f}%, AUC media {auc_caso:.4f}; "
              f"AUC(S*) {val.auc(nomi[j]):.4f}, AUC(prime 3 LASSO) {val.auc(prime):.4f}; "
              f"lam del servizio {lam}" + (f"; XY contro Qiskit {scarto:.1e}" if scarto is not None else ""))
        print(f"{'variante':22} {'A1':>6} {'P(S*)':>9} {'A2xG':>5} {'posto':>5} {'A3':>6} {'gruppi':>6} "
              f"{'AUC att.':>8} conv.  secondi")
        righe = []
        estrai = np.random.default_rng
        if n <= 12:
            m = np.array([bin(i).count("1") for i in range(1 << n)])
            P = (m - K) ** 2
            # attuale: angoli del registro
            circ = D.Circuito(d, lam * P, d - lam * P, n)
            p = circ.prob(np.array(ist["angoli"]), False)
            cont = estrai(SEME).multinomial(MISURE, p / p.sum(), size=B)[:, interi]
            righe.append(("attuale (registro)", p[interi], p[interi].sum(), cont, True, 0.0, None))
            # lambda di Brandhofer, stessa ricerca con la griglia estesa
            t = time.time()
            F = d - lam * P
            inv = m != K
            soglia = (dv.min() + dv.mean()) / 2
            lam_b = float(max(((soglia - F[inv]) / P[inv]).max(), 0.0))
            d_b = F + lam_b * P
            circ_b = D.Circuito(d_b, lam_b * P, F, n)
            n_g = int(round(N_GAMMA * LAM_SERVIZIO / lam_b))
            a, conv = ricerca(lambda x: circ_b.energia(x, False),
                              np.linspace(0, 2 * np.pi / lam_b, n_g, endpoint=False),
                              np.linspace(0, np.pi, N_BETA, endpoint=False))
            p = circ_b.prob(a, False)
            cont = estrai(SEME).multinomial(MISURE, p / p.sum(), size=B)[:, interi]
            righe.append((f"lambda Brandhofer {lam_b:.4f}", p[interi], p[interi].sum(), cont, conv,
                          time.time() - t, a))
        for nome, coppie in (("XY anello", coppie_anello(n)), ("XY completo", coppie_complete(n))):
            t = time.time()
            xy = XY(interi, dv, coppie)
            fascia = dv.max() - dv.min()
            a, conv = ricerca(xy.energia, np.linspace(0, 4 * np.pi / fascia, N_GAMMA, endpoint=False),
                              np.linspace(0, 2 * np.pi, 2 * N_BETA, endpoint=False))
            pv = xy.prob(a)
            cont = estrai(SEME).multinomial(MISURE, pv / pv.sum(), size=B)
            righe.append((nome, pv, pv.sum(), cont, conv, time.time() - t, a))
        for nome, pv, A1, cont, conv, sec, a in righe:
            r = indicatori(pv, A1, cont, j, nomi, val)
            print(f"{nome:22} {r['A1']:6.3f} {100 * r['p_ottimo']:8.4f}% {r['A2xG']:5.2f} {r['posto']:5d} "
                  f"{100 * r['A3']:5.1f}% {r['gruppi_scelti']:6d} {r['auc_attesa']:8.4f} {str(conv):5} {sec:7.0f}")
            uscita = [u for u in uscita if not (u["n"] == n and u["variante"] == nome)]
            uscita.append(dict(n=n, variante=nome, convergente=bool(conv), secondi=sec,
                               angoli=None if a is None else np.asarray(a).tolist(), **r))
        if (n, "due angoli") in due:
            r = due[(n, "due angoli")]
            print(f"{'due angoli (05/11)':22} {r['A1']:6.3f} {100 * r['p_ottimo']:8.4f}% {r['A2xG']:5.2f} "
                  f"{r['posto']:5d} {100 * r['A3']:5.1f}% {r['gruppi_scelti']:6d} {r['auc_attesa']:8.4f}")
        uscita = [u for u in uscita if not (u["n"] == n and u["variante"] == "riferimenti")]
        uscita.append(dict(n=n, variante="riferimenti", gruppi=G, auc_caso=auc_caso, auc_ottimo=val.auc(nomi[j]),
                           auc_prime_lasso=val.auc(prime), ottimo=list(nomi[j]), prime_lasso=list(prime),
                           scarto_qiskit=scarto))
        (S / "mixer_xy_20261105.json").write_text(json.dumps(uscita, indent=1))
        print(f"({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
