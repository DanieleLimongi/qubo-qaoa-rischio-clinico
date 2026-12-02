"""Prova esplorativa: QAOA con due angoli di costo per strato, uno per la penalita' e uno per l'obiettivo.

Il servizio applica in ogni strato exp(-i gamma E(x)), con E = E_F + E_P: obiettivo e
penalita' lam (m - k)^2 hanno lo stesso angolo. Qui ogni strato ha gamma_P sulla penalita'
e gamma_F sull'obiettivo, cioe' exp(-i (gamma_P E_P(x) + gamma_F E_F(x))): le porte sono le
stesse, cambiano solo gli angoli delle RZ e RZZ. E' il caso a due gruppi del multi-angle
QAOA (Herrman et al. 2022).

Stesse istanze di C1 (n = 5, 10, 12; k = 3; 4 strati), senza errori. Ricerca come nel
servizio: griglia sul primo strato, tre percorsi fino a 4 strati, BFGS con differenze
centrali, energia media dell'intero QUBO da minimizzare. La griglia a due angoli usa per
gamma_F gli stessi 96 valori di gamma_P in [0, 2pi/lam): contiene quindi i punti della
griglia standard (gamma_P = gamma_F). Una seconda ricerca parte dagli angoli del servizio con
gamma_P = gamma_F e libera i 12 angoli. Fra le due si tiene quella di energia minore.

Il vettore di stato si simula in numpy e si verifica contro Qiskit sugli angoli del
registro. Dalla radice del progetto, con il servizio di valutazione acceso:
    .venv/bin/python reports/campagne/due_angoli.py
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

S = Path(__file__).resolve().parent
sys.path.insert(0, str(S))
from analisi_campagne import RADICE, tabella_auc  # noqa: E402
from circuito import Simulatore, energie  # noqa: E402

FONTI = [(RADICE / "data/esecuzioni/esecuzioni.jsonl", "C1-20261104"),
         (RADICE / "data/esecuzioni/esperimento_senza_rifinitura_20261104.jsonl", "C1-senzarif20261104")]
STRATI, N_GAMMA, N_BETA = 4, 96, 8
TOL, PASSO, ITERAZIONI = 1e-5, 1e-6, 200
MISURE, B, SEME = 8192, 2000, 2026


class Circuito:
    """Probabilita' esatte del QAOA senza errori, con uno o due angoli di costo per strato."""

    def __init__(self, d, EP, EF, n):
        self.d, self.EP, self.EF, self.n = d, EP, EF, n

    def prob(self, a, due):
        p = strati_di(a, due)
        gp, gf, b = (a[:p], a[p:2 * p], a[2 * p:]) if due else (a[:p], a[:p], a[p:])
        psi = np.full(1 << self.n, (1 << self.n) ** -0.5, dtype=complex)
        for l in range(p):
            psi = psi * np.exp(-1j * (gp[l] * self.EP + gf[l] * self.EF))
            c, s = np.cos(b[l]), -1j * np.sin(b[l])
            for q in range(self.n):              # RX(2 beta) = exp(-i beta X) sul qubit q
                v = psi.reshape(-1, 2, 1 << q)
                a0, a1 = v[:, 0, :].copy(), v[:, 1, :]
                v[:, 0, :] = c * a0 + s * a1
                v[:, 1, :] = s * a0 + c * a1
        return np.abs(psi) ** 2

    def energia(self, a, due):
        return float(self.prob(a, due) @ self.d)

    def energia_gradiente(self, a, due):
        e = self.energia(a, due)
        g = np.empty(len(a))
        for j in range(len(a)):
            su, giu = a.copy(), a.copy()
            su[j] += PASSO
            giu[j] -= PASSO
            g[j] = (self.energia(su, due) - self.energia(giu, due)) / (2 * PASSO)
        return e, g


def strati_di(a, due):
    """Strati di un vettore di angoli: 2 angoli per strato, 3 con due angoli di costo."""
    return len(a) // (3 if due else 2)


def bfgs(c, partenze, due):
    """Come nel servizio: BFGS da ogni partenza, gradiente massimo <= TOL, si tiene il migliore."""
    migliore, valore, conv = None, np.inf, False
    for x0 in partenze:
        x0 = np.asarray(x0, float)
        v0 = c.energia(x0, due)
        r = minimize(lambda a: c.energia_gradiente(a, due), x0, jac=True, method="BFGS",
                     options=dict(maxiter=ITERAZIONI, gtol=TOL, norm=np.inf))
        x, e = (r.x, float(r.fun)) if r.fun <= v0 + 1e-12 else (x0, v0)
        if e < valore:
            migliore, valore = x, e
            conv = float(np.max(np.abs(r.jac))) <= TOL
    return migliore, valore, conv


def blocchi(a, due):
    p = strati_di(a, due)
    return [a[i * p:(i + 1) * p] for i in range(3 if due else 2)]


def avanza(a, due):
    """Le due partenze del servizio: ultimo strato ripetuto e nuovo strato nullo."""
    bl = blocchi(a, due)
    return [np.concatenate([np.append(x, x[-1]) for x in bl]),
            np.concatenate([np.append(x, 0.0) for x in bl])]


def ricerca(c, periodo, due):
    """Griglia sul primo strato, tre percorsi fino a STRATI, il percorso di energia minima."""
    gam = np.linspace(0, periodo, N_GAMMA, endpoint=False)
    bet = np.linspace(0, np.pi, N_BETA, endpoint=False)
    punti = ([np.array([gp, gf, b]) for gp in gam for gf in gam for b in bet] if due
             else [np.array([g, b]) for g in gam for b in bet])
    punti.sort(key=lambda a: c.energia(a, due))
    percorsi = []
    for x in punti[:3]:
        a, e, conv = bfgs(c, [x], due)
        for _ in range(2, STRATI + 1):
            a, e, conv = bfgs(c, avanza(a, due), due)
        percorsi.append((e, a, conv))
    e, a, conv = min(percorsi, key=lambda t: t[0])
    return a, e, conv


def indicatori(c, prob, n, k, auc, nomi):
    st = np.arange(1 << n)
    valide = np.flatnonzero(np.array([bin(i).count("1") for i in st]) == k)
    v = prob[valide].sum()
    pv = prob[valide] / v
    j = int(np.argmin(c.d[valide]))
    p = np.clip(prob, 0, None)
    cont = np.random.default_rng(SEME).multinomial(MISURE, p / p.sum(), size=B)[:, valide]
    scelte = np.argmax(cont, axis=1)            # a parita' l'indice piu' basso, come nel servizio
    gruppi = [frozenset(nomi[i] for i in range(n) if valide[s] >> i & 1) for s in scelte]
    return dict(energia=float(prob @ c.d), penalita=float(prob @ c.EP), obiettivo=float(prob @ c.EF),
                A1=float(v), p_ottimo=float(pv[j]), A2xG=float(len(valide) * pv[j]),
                posto=1 + int((pv > pv[j]).sum()), A3=float(np.mean(scelte == j)),
                gruppi_scelti=len(set(gruppi)), auc_attesa=float(np.mean([auc[g] for g in gruppi])))


def main():
    righe = []
    for f, camp in FONTI:
        for r in open(f):
            e = json.loads(r)
            if e.get("campagna") == camp and e["configurazione"]["ripetizione"] == 0:
                righe.append(e)
    uscita = []
    for e in sorted(righe, key=lambda e: e["configurazione"]["n"]):
        t0 = time.time()
        q, a = e["qubo"], e["qaoa"]
        n, k, lam = e["configurazione"]["n"], e["configurazione"]["k"], q["peso_vincolo"]
        Q = np.array(q["matrice"])
        d = energie(Q, q["costante"])
        m = np.array([bin(i).count("1") for i in range(1 << n)])
        EP = lam * (m - k) ** 2
        c = Circuito(d, EP, d - EP, n)
        servizio = np.array(a["angoli_gamma"] + a["angoli_beta"])
        # verifica del simulatore contro Qiskit, sugli angoli del registro
        scarto = np.abs(c.prob(servizio, False) - Simulatore(Q, a["errori"]).probabilita(servizio, errori=False)).max()
        assert scarto < 1e-9, scarto
        periodo = 2 * np.pi / lam
        a1, e1, cv1 = ricerca(c, periodo, False)               # replica della ricerca del servizio
        a2, e2, cv2 = ricerca(c, periodo, True)                # due angoli, ricerca completa
        p = len(a["angoli_gamma"])
        da_serv = np.concatenate([servizio[:p], servizio[:p], servizio[p:]])
        a3, e3, cv3 = bfgs(c, [da_serv], True)                 # due angoli dagli angoli del servizio
        due, edue, cdue, origine = ((a2, e2, cv2, "ricerca completa") if e2 <= e3
                                    else (a3, e3, cv3, "dagli angoli del servizio"))
        auc = tabella_auc(e)
        nomi = q["variabili_per_qubit"]
        varianti = [("servizio (un angolo)", servizio, False, True),
                    ("replica un angolo", a1, False, cv1),
                    ("due angoli", due, True, cdue)]
        print(f"\nn = {n}: energia servizio {c.energia(servizio, False):.6f}, replica {e1:.6f}; "
              f"due angoli: ricerca completa {e2:.6f}, dagli angoli del servizio {e3:.6f} -> {origine}; "
              f"scarto numpy-Qiskit {scarto:.1e}; {time.time() - t0:.0f} s")
        print(f"{'variante':22} {'energia':>9} {'penal.':>7} {'obiet.':>8} {'A1':>6} {'P(S*)':>8} {'A2xG':>5} "
              f"{'posto':>5} {'A3':>6} {'gruppi':>6} {'AUC att.':>8} conv.")
        for nome, ang, d2, conv in varianti:
            r = indicatori(c, c.prob(ang, d2), n, k, auc, nomi)
            print(f"{nome:22} {r['energia']:9.5f} {r['penalita']:7.4f} {r['obiettivo']:8.5f} {r['A1']:6.3f} "
                  f"{100 * r['p_ottimo']:7.3f}% {r['A2xG']:5.2f} {r['posto']:5d} {100 * r['A3']:5.1f}% "
                  f"{r['gruppi_scelti']:6d} {r['auc_attesa']:8.4f} {conv}")
            uscita.append(dict(n=n, variante=nome, angoli=np.asarray(ang).tolist(), convergente=bool(conv), **r))
        print("angoli a due: gamma_P", np.round(blocchi(due, True)[0], 3), "gamma_F",
              np.round(blocchi(due, True)[1], 3), "beta", np.round(blocchi(due, True)[2], 3))
    (S / "due_angoli_20261105.json").write_text(json.dumps(uscita, indent=1))


if __name__ == "__main__":
    main()
