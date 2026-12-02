"""Rilancio delle campagne a 5 e 10 qubit con l'alfa tarato per ogni n (12/11/2026).

Rispetto al 06/11 e all'11/11 cambia la matrice QUBO: alfa e' quello scelto dalla regola di
servizi/qubo/taratura_alfa.py per ogni n (letto dai riepiloghi: 0,35 a n = 5, 0,425 a n = 10), e quindi
lambda0 = alfa. Il numero di strati si sceglie a ogni dimensione con il modello completo di ibm_fez
(p da 1 a 6 per i 9 candidati di lambda) e tutte le campagne usano la profondita' scelta. Il resto e' il
codice gia' usato, importato e non copiato: modello completo e circuito logico da strati_lambda_fez.py,
schema e mediane di ibm_fez da c2c3_schema.py, intensita' da intensita_errori.py, criterio di lambda da
taratura_lambda_errori.py, gruppi validi e indicatori da mixer_xy.py. Due differenze, tutte e due dal
capitolo 4: la griglia del primo strato ha sempre 96 valori di gamma su [0, 2pi/lambda0) (prima il passo
era quello di lambda = 0,5) e per ogni ricerca BFGS si registrano motivo dell'arresto e gradiente finale.

Fasi, una dimensione per processo (--n):
  istanze   riferimento e 9 permutazioni dal codice del servizio QUBO chiamato in locale, sul dataset di
            sviluppo, con le variabili del LASSO del registro del 04/11 e le stesse ampiezze e repliche
            di C3 del 04/11 (permutazioni dal seme registrato). Controllo: con alfa 0,5 il codice rifa'
            la matrice del registro;
  strati    angoli senza errori per p da 1 a 6 e i 9 candidati, criterio con il modello completo di
            ibm_fez; coppia (p, lambda) con il criterio minimo, a parita' meno strati e poi peso maggiore;
  c1        C1 senza errori alla profondita' scelta, lambda scelto con il criterio sul circuito ideale;
            verifica della Proposizione 3 sul circuito tradotto senza rumore, per ogni candidato;
  errori    C2 e C3 con uno schema (--schema 00110 o 10011) e i valori misurati, oppure un'intensita'
            della CZ (--cz 0.001 ... 0.005, C4);
  riassunto le tabelle di tutte le fasi e il controllo di alfa con le altre divisioni dei pazienti.
Uscite in reports/campagne/rilancio_20261112/. Dalla radice del progetto, con il servizio di valutazione
acceso (AUC sullo sviluppo con /valuta, mai il test):
    .venv/bin/python -u reports/campagne/rilancio_20261112.py --n 10 --fase strati
La variabile d'ambiente FILI limita i fili di Aer per processo (0 o assente: tutti).
"""

import argparse
import csv
import importlib.util
import json
import os
import sys
import time
import warnings
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

warnings.filterwarnings("ignore")
S = Path(__file__).resolve().parent
RADICE = S.parents[1]
sys.path.insert(0, str(S))
import mixer_xy as X  # noqa: E402
import due_angoli as D  # noqa: E402
import taratura_lambda_errori as E  # noqa: E402
from analisi_campagne import REGISTRO  # noqa: E402
from c2c3_schema import Schema, mediane  # noqa: E402
from c3_fez import distanza  # noqa: E402
from intensita_errori import controllo_modello, scalate  # noqa: E402
from strati_lambda_fez import Fez, logico  # noqa: E402
from circuito import energie, ising  # noqa: E402

CARTELLA = S / "rilancio_20261112"
TARATURA = RADICE / "reports/qubo"
STRATI_MASSIMI, DIMEZZAMENTI = 6, 8
N_GAMMA, N_BETA = 96, 8
SCHEMI = {"00110": (0, 0, 1, 1, 0), "10011": (1, 0, 0, 1, 1)}
INTENSITA = (0.001, 0.002, 0.003, 0.004, 0.005)
SEMI_PARTI = (2026, 2027, 2028, 2029, 2030)
FILI = int(os.environ.get("FILI", "0"))


def leggi(nome):
    return json.loads((CARTELLA / nome).read_text())


def scrivi(nome, dati):
    CARTELLA.mkdir(exist_ok=True)
    (CARTELLA / nome).write_text(json.dumps(dati, indent=1))


def fili(sim):
    if FILI:
        sim.set_options(max_parallel_threads=FILI)


def taratura(n):
    return TARATURA / f"taratura_alfa_20261112_n{n}"


# ------------------------------------------------------------------ istanze

def servizio_qubo():
    """Il codice del servizio QUBO (servizi/qubo/app.py), chiamato in locale sui dati preparati."""
    os.environ["CARTELLA_DATI"] = str(RADICE / "data/processed/preparato")
    sys.path.insert(0, str(RADICE / "servizi/qubo"))
    spec = importlib.util.spec_from_file_location("servizio_qubo", RADICE / "servizi/qubo/app.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def fase_istanze(n):
    alfa = json.loads((taratura(n) / "riepilogo.json").read_text())["alfa_scelto"]
    rif, perm = None, []
    for riga in open(REGISTRO):
        e = json.loads(riga)
        c, camp = e["configurazione"], e.get("campagna") or ""
        if c["ripetizione"] != 0 or c["n"] != n:
            continue
        if camp.startswith("C1-20261104"):
            rif = e
        elif camp.startswith("C3-20261104"):
            perm.append((c["ampiezza"], c["replica"]))
    perm.sort()
    c, variabili = rif["configurazione"], rif["lasso"]["variabili"]
    if c["dataset"] != "sviluppo":
        sys.exit("le matrici si costruiscono solo sullo sviluppo")
    Q = servizio_qubo()

    def chiedi(a, ampiezza, replica):
        r = Q.costruisci_matrice(Q.Richiesta(dataset=c["dataset"], colonna_esito=c["colonna_esito"], variabili=variabili,
                                             k=c["k"], alfa=a, ampiezza=ampiezza, replica=replica)).model_dump()
        r.pop("secondi")
        return r

    vecchia = chiedi(c["alfa"], 0, 0)
    scarto = float(np.abs(np.array(vecchia["matrice"]) - np.array(rif["qubo"]["matrice"])).max())
    print(f"n = {n}: controllo, con alfa {c['alfa']} il codice del servizio rifa' la matrice del 04/11: scarto {scarto:.1e}",
          flush=True)
    if scarto > 1e-12:
        sys.exit("controllo non superato")
    configurazioni = [dict(nome=nome, ampiezza=a, replica=r, qubo=chiedi(alfa, a, r))
                      for nome, a, r in [("C2", 0, 0)] + [(f"{a}% rep.{r}", a, r) for a, r in perm]]
    lam0 = configurazioni[0]["qubo"]["peso_vincolo"]
    atteso = 1.5 * max((1 - alfa) / c["k"], 2 * alfa / c["k"])
    ottimi = set()
    for cf in configurazioni:
        q = cf["qubo"]
        interi, dv, qb = X.gruppi_validi(np.array(q["matrice"]), q["costante"], n)
        j = int(np.argmin(dv))
        ottimi.add(frozenset(q["variabili_per_qubit"][i] for i in qb[j]))
        cf["energia_ottimo"] = float(dv[j])
    print(f"n = {n}: alfa {alfa} (dalla taratura), lambda0 {lam0:.6f} (atteso {atteso:.6f}); {len(configurazioni)} "
          f"configurazioni; S* uguale in tutte: {len(ottimi) == 1}; S* = {sorted(next(iter(ottimi)))}", flush=True)
    if abs(lam0 - atteso) > 1e-12 or len(ottimi) != 1:
        sys.exit("controllo non superato")
    scrivi(f"istanze_n{n}.json", dict(n=n, alfa=alfa, conf=dict(c, alfa=alfa), variabili=variabili,
                                      ottimo=sorted(next(iter(ottimi))), configurazioni=configurazioni))


# ----------------------------------------------------------------- problema

class Problema:
    """Le 10 configurazioni di una dimensione (C2 e le 9 permutazioni) con gruppi validi e, se c'e', p scelto."""

    def __init__(self, n, con_angoli=True):
        ist = leggi(f"istanze_n{n}.json")
        self.n, self.alfa = n, ist["alfa"]
        self.conf = []
        for cf in ist["configurazioni"]:
            q = cf["qubo"]
            Q, c = np.array(q["matrice"]), q["costante"]
            interi, dv, qb = X.gruppi_validi(Q, c, n)
            nomi = [tuple(q["variabili_per_qubit"][i] for i in riga) for riga in qb]
            self.conf.append(dict(nome=cf["nome"], Q=Q, c=c, interi=interi, dv=dv, qb=qb, nomi=nomi,
                                  j=int(np.argmin(dv)), variabili_per_qubit=q["variabili_per_qubit"]))
        c2 = self.conf[0]
        self.lam0 = ist["configurazioni"][0]["qubo"]["peso_vincolo"]
        self.QP = np.diag(np.full(n, 1.0 - 2 * X.K)) + 2 * np.triu(np.ones((n, n)), 1)
        self.P = (np.array([bin(i).count("1") for i in range(1 << n)]) - X.K) ** 2
        self.F = energie(c2["Q"], c2["c"]) - self.lam0 * self.P
        # l'AUC di un gruppo non dipende da permutazione ne' errori: una sola cache per processo
        self.val = X.Valutazione(dict(conf=ist["conf"], variabili=ist["variabili"]), list(c2["nomi"][c2["j"]]))
        if con_angoli:
            st = leggi(f"strati_n{n}.json")
            self.p = next(r for r in st if r["scelto"])["p"]
            self.angoli = {r["d"]: np.array(r["angoli"]) for r in st if r["p"] == self.p}

    def lam(self, d):
        return self.lam0 / 2 ** d

    def ideale(self, d, a):
        pr = D.Circuito(self.F + self.lam(d) * self.P, self.lam(d) * self.P, self.F, self.n).prob(a, False)
        return pr / pr.sum()

    def logico(self, cf, d, a):
        h, J = ising(cf["Q"] + (self.lam(d) - self.lam0) * self.QP)
        return logico(h, J, a)

    def scegli(self, cf, prob_di):
        """lam fra i 9 candidati con il criterio (seme SEME+1), indicatori al lam scelto (seme SEME)."""
        passi = {}
        for d in range(DIMEZZAMENTI + 1):
            pr = prob_di(d)
            crit, _, vuote = E.energia_attesa(pr, cf["interi"], cf["dv"], self.alfa, X.SEME + 1)
            passi[d] = (crit, pr, vuote)
        d_s = min(passi, key=lambda x: passi[x][0])          # a parita' il peso maggiore
        crit, pr, vuote = passi[d_s]
        it = cf["interi"]
        cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, it]
        r = X.indicatori(pr[it], pr[it].sum(), cont, cf["j"], cf["nomi"], self.val)
        return passi, dict(lam=self.lam(d_s), d=d_s, criterio=crit, esecuzioni_senza_valide=vuote,
                           criteri={str(self.lam(d)): v[0] for d, v in passi.items()}, **r)


# ------------------------------------------------------------------- strati

def gradiente(f):
    def fg(a):
        g = np.empty(len(a))
        for j in range(len(a)):
            su, giu = a.copy(), a.copy()
            su[j] += X.PASSO
            giu[j] -= X.PASSO
            g[j] = (f(su) - f(giu)) / (2 * X.PASSO)
        return f(a), g
    return fg


def bfgs(f, partenze):
    """Come mixer_xy.bfgs (stessa BFGS, stesse differenze centrali, si tiene il migliore), con in piu' motivo
    dell'arresto, iterazioni e gradiente finale della ricerca tenuta."""
    migliore, valore, info = None, np.inf, None
    for x0 in partenze:
        x0 = np.asarray(x0, float)
        v0 = f(x0)
        r = minimize(gradiente(f), x0, jac=True, method="BFGS",
                     options=dict(maxiter=X.ITERAZIONI, gtol=X.TOL, norm=np.inf))
        x, e = (r.x, float(r.fun)) if r.fun <= v0 + 1e-12 else (x0, v0)
        if e < valore:
            g = float(np.max(np.abs(r.jac)))
            migliore, valore = x, e
            info = dict(convergente=g <= X.TOL, gradiente=g, iterazioni=int(r.nit), arresto=str(r.message))
    return migliore, valore, info


def percorsi(f, gamma, beta):
    """Griglia sul primo strato, i tre punti migliori, tre percorsi fino a 6 strati con le due partenze
    (ultimo strato ripetuto e strato nullo); a ogni p il percorso di energia minima."""
    punti = sorted((np.array([g, b]) for g in gamma for b in beta), key=f)
    per_p = {p: [] for p in range(1, STRATI_MASSIMI + 1)}
    for x in punti[:3]:
        a, e, info = bfgs(f, [x])
        per_p[1].append((e, a, info))
        for p in range(2, STRATI_MASSIMI + 1):
            q = len(a) // 2
            a, e, info = bfgs(f, [np.concatenate([a[:q], a[q - 1:q], a[q:], a[-1:]]),
                                  np.concatenate([a[:q], [0.0], a[q:], [0.0]])])
            per_p[p].append((e, a, info))
    return {p: min(v, key=lambda t: t[0]) for p, v in per_p.items()}


def fase_strati(n):
    t0 = time.time()
    pb = Problema(n, con_angoli=False)
    c2 = pb.conf[0]
    print(f"n = {n}: alfa {pb.alfa}, lambda0 {pb.lam0:.5f}; {len(c2['interi'])} gruppi validi, A3 a caso "
          f"{100 / len(c2['interi']):.2f}%; energia di S* {c2['dv'][c2['j']]:.5f}", flush=True)
    angoli = {}
    for d in range(DIMEZZAMENTI + 1):
        lam = pb.lam(d)
        circ = D.Circuito(pb.F + lam * pb.P, lam * pb.P, pb.F, n)
        f = lambda x, circ=circ: circ.energia(x, False)  # noqa: E731
        if d == 0:
            migliori = percorsi(f, np.linspace(0, 2 * np.pi / lam, N_GAMMA, endpoint=False),
                                np.linspace(0, np.pi, N_BETA, endpoint=False))
            for p, (e, a, info) in migliori.items():
                angoli[(p, d)] = (a, e, info)
        else:
            for p in range(1, STRATI_MASSIMI + 1):
                angoli[(p, d)] = bfgs(f, [angoli[(p, d - 1)][0]])
    non_conv = [k for k, v in angoli.items() if not v[2]["convergente"]]
    print(f"angoli senza errori pronti in {time.time() - t0:.0f} s; ricerche non arrivate al gradiente 1e-5: "
          f"{len(non_conv)} su {len(angoli)} {non_conv}", flush=True)
    fez = Fez()
    fili(fez.sim)
    h, J = ising(c2["Q"])
    con, _ = fez.prob(logico(h, J, angoli[(1, 0)][0]), True)
    senza, _ = fez.prob(logico(h, J, angoli[(1, 0)][0]), False)
    print(f"controllo: scarto fra con e senza attese {np.abs(con - senza).max():.1e}; qubit fisici di ibm_fez "
          f"{fez.disposizione}", flush=True)
    print(f"{'p':>2} {'lam':>9} {'CZ':>5} {'crit. ideale':>12} {'crit. Fez':>9} {'A1':>6} {'P(S*)':>8} {'posto':>5} "
          f"{'A3':>6} {'gruppi':>6} {'AUC att.':>8} {'s':>4}", flush=True)
    passi = []
    for p in range(1, STRATI_MASSIMI + 1):
        for d in range(DIMEZZAMENTI + 1):
            t = time.time()
            a, e_id, info = angoli[(p, d)]
            crit_id, _, _ = E.energia_attesa(pb.ideale(d, a), c2["interi"], c2["dv"], pb.alfa, X.SEME + 1)
            pr, cz = fez.prob(pb.logico(c2, d, a))
            crit, dev, vuote = E.energia_attesa(pr, c2["interi"], c2["dv"], pb.alfa, X.SEME + 1)
            it = c2["interi"]
            cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, it]
            r = X.indicatori(pr[it], pr[it].sum(), cont, c2["j"], c2["nomi"], pb.val)
            passi.append(dict(n=n, alfa=pb.alfa, p=p, d=d, lam=pb.lam(d), cz=cz, energia_ideale=e_id,
                              criterio_ideale=crit_id, criterio=crit, deviazione=dev, esecuzioni_senza_valide=vuote,
                              ricerca=info, angoli=np.asarray(a).tolist(), qubit_fisici=list(fez.disposizione),
                              secondi=time.time() - t, **r))
            print(f"{p:2d} {pb.lam(d):9.5f} {cz:5d} {crit_id:12.5f} {crit:9.5f} {r['A1']:6.3f} {100 * r['p_ottimo']:7.3f}% "
                  f"{r['posto']:5d} {100 * r['A3']:5.1f}% {r['gruppi_scelti']:6d} {r['auc_attesa']:8.4f} "
                  f"{time.time() - t:4.0f}", flush=True)
            scrivi(f"strati_n{n}_parziale.json", passi)
    s = min(passi, key=lambda x: x["criterio"])   # in ordine di p e poi di d: a parita' meno strati, poi peso maggiore
    for x in passi:
        x["scelto"] = x is s
    scrivi(f"strati_n{n}.json", passi)
    (CARTELLA / f"strati_n{n}_parziale.json").unlink()
    print(f"\nn = {n}: scelti p = {s['p']}, lam = {s['lam']:.5f} (criterio {s['criterio']:.5f}); A3 {100 * s['A3']:.1f}%, "
          f"posto di S* {s['posto']}; {time.time() - t0:.0f} s", flush=True)
    for p in range(1, STRATI_MASSIMI + 1):
        b = min((x for x in passi if x["p"] == p), key=lambda x: x["criterio"])
        print(f"  p = {p}: miglior lam {b['lam']:.5f}, criterio {b['criterio']:.5f}, CZ {b['cz']}, A3 {100 * b['A3']:.1f}%",
              flush=True)


# ---------------------------------------------------------------- C1 e P3

def fase_c1(n):
    t0 = time.time()
    pb = Problema(n)
    c2 = pb.conf[0]
    _, r = pb.scegli(c2, lambda d: pb.ideale(d, pb.angoli[d]))
    c1 = dict(n=n, p=pb.p, alfa=pb.alfa, campagna="C1", permutazione="riferimento",
              variabili_per_qubit=c2["variabili_per_qubit"], **r)
    print(f"n = {n}, p = {pb.p}: C1 lam {r['lam']:.5f} A1 {r['A1']:.3f} P(S*) {100 * r['p_ottimo']:.3f}% posto {r['posto']} "
          f"A3 {100 * r['A3']:.1f}% gruppi {r['gruppi_scelti']} AUC att. {r['auc_attesa']:.4f}", flush=True)

    # Proposizione 3: il circuito tradotto senza rumore, letto per nomi, non dipende dalla permutazione
    zero = Schema((0,) * n, mediane())
    fili(zero.sim)
    rif = {d: zero.prob(pb.logico(c2, d, pb.angoli[d]))[0] for d in range(DIMEZZAMENTI + 1)}
    scarto_numpy = max(float(np.abs(rif[d] - pb.ideale(d, pb.angoli[d])).max()) for d in rif)
    pos = {v: q for q, v in enumerate(c2["variabili_per_qubit"])}
    stati = np.arange(1 << n)
    verifica = []
    for cf in pb.conf[1:]:
        mappa = np.zeros(1 << n, dtype=np.int64)
        for q, v in enumerate(cf["variabili_per_qubit"]):
            mappa += ((stati >> q) & 1) << pos[v]
        prob = {d: zero.prob(pb.logico(cf, d, pb.angoli[d]))[0] for d in range(DIMEZZAMENTI + 1)}
        scarto = max(float(np.abs(prob[d] - rif[d][mappa]).max()) for d in prob)
        _, rp = pb.scegli(cf, lambda d: prob[d])
        verifica.append(dict(permutazione=cf["nome"], variabili_per_qubit=cf["variabili_per_qubit"], scarto=scarto,
                             lam=rp["lam"], A3=rp["A3"], posto=rp["posto"], auc_attesa=rp["auc_attesa"]))
        print(f"  P3 {cf['nome']:>11}: scarto massimo per nomi {scarto:.1e}; lam {rp['lam']:.5f} A3 {100 * rp['A3']:.1f}% "
              f"(C1: {r['lam']:.5f}, {100 * r['A3']:.1f}%)", flush=True)
    massimo = max(v["scarto"] for v in verifica)
    uguali = sum(v["lam"] == r["lam"] and v["A3"] == r["A3"] for v in verifica)
    print(f"n = {n}: Proposizione 3, scarto massimo {massimo:.1e} su 9 permutazioni x 9 candidati; circuito tradotto "
          f"contro numpy {scarto_numpy:.1e}; lam e A3 uguali a C1 in {uguali}/9; {time.time() - t0:.0f} s", flush=True)
    scrivi(f"c1_n{n}.json", dict(c1=c1, verifica_p3=verifica, scarto_p3=massimo, scarto_tradotto_numpy=scarto_numpy))


# ------------------------------------------------------------- C2, C3, C4

def fase_errori(n, schema, cz):
    t0 = time.time()
    pb = Problema(n)
    m = mediane()
    mm = m if cz is None else scalate(m, cz)[0]
    porte, ok = controllo_modello(mm)
    uno = tuple(SCHEMI[schema][i % len(SCHEMI[schema])] for i in range(n))
    nome = f"errori_n{n}_schema{schema}_" + ("misurati" if cz is None else f"cz{cz:.3f}")
    print(f"{nome}: p = {pb.p}, schema {' '.join(map(str, uno))}; CZ {100 * mm['cz']:.3f}%, SX {100 * mm['sx']:.4f}%, "
          f"lettura {100 * mm['lettura']:.3f}%, T1 {mm['T1'] * 1e6:.0f} us, T2 {mm['T2'] * 1e6:.0f} us; errore medio del "
          f"modello SX {100 * porte['sx']:.4f}%, CZ fra due '1' {100 * porte['cz_11']:.4f}%, fra '1' e '0' "
          f"{100 * porte['cz_10']:.4f}%: {'ok' if ok else 'NON SUPERATO'}", flush=True)
    if not ok:
        sys.exit("controllo del modello non superato")
    c2 = pb.conf[0]
    zero = Schema((0,) * n, mm)
    fili(zero.sim)
    pulito, ncz = zero.prob(pb.logico(c2, 0, pb.angoli[0]))
    scarto = float(np.abs(pulito - pb.ideale(0, pb.angoli[0])).max())
    h, J = ising(c2["Q"])
    massimo_cz = 2 * pb.p * int(np.count_nonzero(np.triu(J, 1)))
    print(f"controlli: schema tutto a 0 contro numpy, scarto {scarto:.1e}; CZ {ncz} (al massimo {massimo_cz}, "
          f"cioe' niente SWAP)", flush=True)
    if scarto > 1e-8 or ncz > massimo_cz:
        sys.exit("controllo non superato")
    sch = Schema(uno, mm)
    fili(sch.sim)
    righe, rif = [], None
    for cf in pb.conf:
        t = time.time()
        passi, r = pb.scegli(cf, lambda d, cf=cf: sch.prob(pb.logico(cf, d, pb.angoli[d]))[0])
        d_r = r["d"] if rif is None else rif["d"]          # le distanze al lam di C2
        it = cf["interi"]
        pv = passi[d_r][1][it] / passi[d_r][1][it].sum()
        dvar = {frozenset(cf["nomi"][i]): float(pv[i]) for i in range(len(it))}
        dqub = {frozenset(int(x) for x in cf["qb"][i]): float(pv[i]) for i in range(len(it))}
        if rif is None:
            rif = dict(d=r["d"], var=dvar, qub=dqub)
        qs = [int(x) for x in cf["qb"][cf["j"]]]
        riga = dict(n=n, p=pb.p, alfa=pb.alfa, schema=list(uno), intensita_cz=mm["cz"], misurati=cz is None,
                    campagna="C2" if cf is c2 else "C3", permutazione=cf["nome"],
                    variabili_per_qubit=cf["variabili_per_qubit"], qubit_ottimo=qs,
                    ottimo_su_uno=sum(uno[x] for x in qs), V_var=distanza(dvar, rif["var"]),
                    V_qub=distanza(dqub, rif["qub"]), secondi=time.time() - t, **r)
        righe.append(riga)
        scrivi(nome + ".json", righe)
        print(f"  {cf['nome']:>11}: lam {r['lam']:8.5f} A1 {r['A1']:.3f} P(S*) {100 * r['p_ottimo']:6.3f}% posto "
              f"{r['posto']:3d} A3 {100 * r['A3']:5.1f}% gruppi {r['gruppi_scelti']:3d} AUC att. {r['auc_attesa']:.4f} "
              f"S* su {riga['ottimo_su_uno']} qubit '1' V_var {riga['V_var']:.3f} V_qub {riga['V_qub']:.3f} "
              f"{time.time() - t:4.0f} s", flush=True)
    c3 = np.array([x["A3"] for x in righe[1:]])
    print(f"{nome}: C2 A3 {100 * righe[0]['A3']:.1f}%; C3 A3 medio {100 * c3.mean():.1f}% (da {100 * c3.min():.1f} a "
          f"{100 * c3.max():.1f}%); S* primo {sum(x['posto'] == 1 for x in righe)}/10; V_var < V_qub in "
          f"{sum(x['V_var'] < x['V_qub'] for x in righe[1:])}/9; {time.time() - t0:.0f} s", flush=True)


# ---------------------------------------------------------------- riassunto

def stabilita(n):
    """La regola di alfa con le 5 divisioni dei pazienti: alfa, pari merito, distacco, confronto per parte."""
    righe = []
    for seme in SEMI_PARTI:
        cart = taratura(n) if seme == 2026 else taratura(n) / "stabilita" / f"seme_{seme}"
        if not (cart / "riepilogo.json").exists():
            righe.append(f"{seme}  mancante")
            continue
        rr = json.loads((cart / "riepilogo.json").read_text())
        curva = {round(float(x["alfa"]), 2): x for x in csv.DictReader(open(cart / "curva.csv"))}
        pari = [round(a, 2) for a in rr["alfa_a_pari_merito"]]
        fuori = [a for a in curva if a not in pari]
        seconda = max(float(curva[a]["auc_media"]) for a in fuori)
        scelto = [float(curva[pari[0]][f"auc_parte{i}"]) for i in range(5)]

        def confronto(a):
            if a not in curva or a in pari:
                return "  -  "
            altro = [float(curva[a][f"auc_parte{i}"]) for i in range(5)]
            v = sum(x > y + 1e-12 for x, y in zip(scelto, altro))
            p = sum(abs(x - y) <= 1e-12 for x, y in zip(scelto, altro))
            return f"{v}/{p}/{5 - v - p}"
        sin = max([a for a in fuori if a < min(pari)], default=None)
        des = min([a for a in fuori if a > max(pari)], default=None)
        gruppi = {curva[pari[0]][f"gruppo_parte{i}"] for i in range(5)}
        confronti = "  ".join(f"{a}: {confronto(a)}" for a in dict.fromkeys([sin, des, 0.5]) if a is not None)
        righe.append(f"{seme}  {rr['alfa_scelto']:<5}  [{pari[0]}, {pari[-1]}]  {rr['massimo']:.4f}  {seconda:.4f}  "
                     f"{rr['massimo'] - seconda:+.4f}  {confronti}  "
                     f"ottimo {rr['controllo_enumerazione']['ottimo_trovato_dalla_regola']}/"
                     f"{rr['controllo_enumerazione']['corse']}  gruppi diversi fra le parti {len(gruppi)}")
    return righe


def fase_riassunto():
    out = []
    w = out.append
    for n in (5, 10):
        w(f"\n===== n = {n}")
        ist = leggi(f"istanze_n{n}.json")
        w(f"alfa {ist['alfa']}, lambda0 {ist['configurazioni'][0]['qubo']['peso_vincolo']:.5f}, S* {ist['ottimo']}")
        w("Controllo di alfa con le 5 divisioni dei pazienti (vince/pari/perde per parte):")
        out.extend("  " + x for x in stabilita(n))
        if not (CARTELLA / f"strati_n{n}.json").exists():
            continue
        st = leggi(f"strati_n{n}.json")
        s = next(x for x in st if x["scelto"])
        w(f"Strati con il modello completo di ibm_fez: scelti p = {s['p']}, lam = {s['lam']:.5f}, A3 {100 * s['A3']:.1f}%, "
          f"posto {s['posto']}; ricerche non arrivate: {sum(not x['ricerca']['convergente'] for x in st)}/{len(st)}")
        for p in range(1, STRATI_MASSIMI + 1):
            b = min((x for x in st if x["p"] == p), key=lambda x: x["criterio"])
            w(f"  p = {p}: lam {b['lam']:.5f} criterio {b['criterio']:.5f} CZ {b['cz']} A1 {b['A1']:.3f} posto {b['posto']} "
              f"A3 {100 * b['A3']:.1f}% AUC att. {b['auc_attesa']:.4f}")
        if (CARTELLA / f"c1_n{n}.json").exists():
            c = leggi(f"c1_n{n}.json")
            r = c["c1"]
            w(f"C1: lam {r['lam']:.5f} A1 {r['A1']:.3f} P(S*) {100 * r['p_ottimo']:.3f}% posto {r['posto']} A3 "
              f"{100 * r['A3']:.1f}% gruppi {r['gruppi_scelti']} AUC att. {r['auc_attesa']:.4f}")
            w(f"Proposizione 3: scarto massimo {c['scarto_p3']:.1e}; tradotto contro numpy {c['scarto_tradotto_numpy']:.1e}")
        for nome in sorted(CARTELLA.glob(f"errori_n{n}_*.json")):
            rr = json.loads(nome.read_text())
            c3 = np.array([x["A3"] for x in rr[1:]])
            w(f"{nome.stem}: C2 lam {rr[0]['lam']:.5f} A3 {100 * rr[0]['A3']:.1f}% posto {rr[0]['posto']} AUC att. "
              f"{rr[0]['auc_attesa']:.4f}; C3 ({len(c3)}) A3 medio {100 * c3.mean():.1f}% da {100 * c3.min():.1f} a "
              f"{100 * c3.max():.1f}% ds {100 * c3.std(ddof=1):.1f}; S* primo {sum(x['posto'] == 1 for x in rr)}/{len(rr)}; "
              f"V_var < V_qub {sum(x['V_var'] < x['V_qub'] for x in rr[1:])}/{len(c3)}; esecuzioni senza valide "
              f"{sum(x['esecuzioni_senza_valide'] for x in rr)}")
    testo = "\n".join(out)
    print(testo)
    (CARTELLA / "riassunto.txt").write_text(testo + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--fase", required=True, choices=["istanze", "strati", "c1", "errori", "riassunto"])
    ap.add_argument("--n", type=int, choices=[5, 10])
    ap.add_argument("--schema", default="00110", choices=sorted(SCHEMI))
    ap.add_argument("--cz", type=float, choices=INTENSITA)
    a = ap.parse_args()
    if a.fase != "riassunto" and a.n is None:
        ap.error("--n serve per questa fase")
    if a.fase == "istanze":
        fase_istanze(a.n)
    elif a.fase == "strati":
        fase_strati(a.n)
    elif a.fase == "c1":
        fase_c1(a.n)
    elif a.fase == "errori":
        fase_errori(a.n, a.schema, a.cz)
    else:
        fase_riassunto()


if __name__ == "__main__":
    main()
