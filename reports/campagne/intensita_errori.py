"""Cinque campagne con intensita' crescente degli errori, a 5 e 10 qubit (indicazione del relatore del 09/11).

Stessa simulazione di c2c3_schema.py: schema 0 0 1 1 0 ripetuto (a 10 qubit 0 0 1 1 0 0 0 1 1 0), qubit tutti
collegati senza SWAP, porte native di IBM, 3 strati, angoli senza errori della baseline, lam tarato con lo stesso
criterio fra lam0/2^d (d da 0 a 8), KPI al lam scelto; C2 e le 9 permutazioni di C3. Cambia solo l'intensita'.

Intensita': un fattore f moltiplica tutti gli errori mediani di ibm_fez (SX, X, CZ, lettura) e divide T1 e T2; f e'
scelto perche' l'errore della CZ valga 0,1 / 0,2 / 0,3 / 0,4 / 0,5%. Le durate delle porte restano quelle di ibm_fez.
Anche T1 e T2 devono scalare: con T1 e T2 fermi, a 0,1% l'errore richiesto alla SX sarebbe meta' di quello del solo
rilassamento, quindi impossibile. Scalando tutto, la quota del rilassamento nell'errore di ogni porta resta la stessa.

Controlli:
- prima delle campagne, con f = 1 (i valori misurati, CZ 0,39%) C2 a 5 e 10 qubit deve ridare lam, criterio e A3 di
  c2c3_schema_20261106.json;
- a ogni intensita' l'errore medio delle porte del modello deve essere quello voluto.

Dalla radice del progetto, con il servizio di valutazione acceso:
    .venv/bin/python -u reports/campagne/intensita_errori.py
"""

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import qiskit.quantum_info as qi

warnings.filterwarnings("ignore")
S = Path(__file__).resolve().parent
sys.path.insert(0, str(S))
import mixer_xy as X  # noqa: E402
import taratura_lambda_auto as T  # noqa: E402
import taratura_lambda_errori as E  # noqa: E402
from c2c3_schema import BASE, SCHEMA, Schema, mediane  # noqa: E402
from c3_fez import distanza, permutazioni  # noqa: E402
from strati_lambda_fez import logico  # noqa: E402
from circuito import ising  # noqa: E402

INTENSITA = (0.001, 0.002, 0.003, 0.004, 0.005)
DIMENSIONI = (5, 10)
RIF = S / "c2c3_schema_20261106.json"
USCITA = S / "intensita_errori_20261111.json"


def scalate(m, cz):
    """Le mediane di ibm_fez con gli errori moltiplicati per f e T1, T2 divisi per f, in modo che la CZ valga cz."""
    f = cz / m["cz"]
    return dict(m, sx=m["sx"] * f, x=m["x"] * f, cz=cz, lettura=m["lettura"] * f, T1=m["T1"] / f, T2=m["T2"] / f), f


def controllo_modello(mm):
    """Errore medio delle porte del modello (SX, CZ fra due '1', CZ fra '1' e '0') e se coincide con quello voluto."""
    prova = Schema((1, 1, 0), mm)
    medio = lambda misurato, qubit, durata: 1 - qi.average_gate_fidelity(prova.errore(misurato, qubit, durata))  # noqa: E731
    out = dict(sx=medio(mm["sx"], [0], mm["d_sx"]), cz_11=medio(mm["cz"], [0, 1], mm["d_cz"]),
               cz_10=medio(mm["cz"], [0, 2], mm["d_cz"]))
    ok = all(abs(out[k] - v) < 1e-9 for k, v in (("sx", mm["sx"]), ("cz_11", mm["cz"]), ("cz_10", mm["cz"])))
    return out, ok


class Problema:
    """Istanza, permutazioni e gruppi validi per una dimensione: non dipendono dall'intensita' degli errori."""

    def __init__(self, n, base):
        self.n = n
        self.uno = tuple(SCHEMA[i % len(SCHEMA)] for i in range(n))
        ist = X.istanze([n])[n]
        self.lam0, self.alfa = ist["qubo"]["peso_vincolo"], ist["conf"]["alfa"]
        self.QP = np.diag(np.full(n, 1.0 - 2 * X.K)) + 2 * np.triu(np.ones((n, n)), 1)
        self.angoli = {d: np.array(base[(n, self.lam0 / 2 ** d)]["angoli"]) for d in range(T.MAX_DIMEZZAMENTI + 1)}
        self.conf = []
        for nome, q in [("C2", ist["qubo"])] + permutazioni(n):
            Q, c = np.array(q["matrice"]), q["costante"]
            interi, dv, qb = X.gruppi_validi(Q, c, n)
            nomi = [tuple(q["variabili_per_qubit"][i] for i in riga) for riga in qb]
            self.conf.append(dict(nome=nome, Q=Q, interi=interi, dv=dv, qb=qb, nomi=nomi, j=int(np.argmin(dv)),
                                  variabili_per_qubit=q["variabili_per_qubit"]))
        c2 = self.conf[0]
        # l'AUC di un gruppo di variabili non dipende dalla permutazione ne' dagli errori: una sola cache
        self.val = X.Valutazione(ist, list(c2["nomi"][c2["j"]]))

    def esegui(self, sch, intensita, solo_c2=False):
        """C2 e C3 con il modello di errori sch: lam tarato, KPI al lam scelto, distanze da C2 al lam di C2."""
        righe, rif = [], None
        for cf in self.conf[:1] if solo_c2 else self.conf:
            t = time.time()
            passi = {}
            for d in range(T.MAX_DIMEZZAMENTI + 1):
                lam = self.lam0 / 2 ** d
                h, J = ising(cf["Q"] + (lam - self.lam0) * self.QP)
                pr, _ = sch.prob(logico(h, J, self.angoli[d]))
                crit, _, vuote = E.energia_attesa(pr, cf["interi"], cf["dv"], self.alfa, X.SEME + 1)
                passi[lam] = (crit, pr, vuote)
            lam_s = min(passi, key=lambda x: passi[x][0])
            crit, pr, vuote = passi[lam_s]
            interi, j, nomi, qb = cf["interi"], cf["j"], cf["nomi"], cf["qb"]
            cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, interi]
            r = X.indicatori(pr[interi], pr[interi].sum(), cont, j, nomi, self.val)
            lam_r = lam_s if rif is None else rif["lam"]
            pv = passi[lam_r][1][interi] / passi[lam_r][1][interi].sum()
            dvar = {frozenset(nomi[t]): float(pv[t]) for t in range(len(interi))}
            dqub = {frozenset(int(x) for x in qb[t]): float(pv[t]) for t in range(len(interi))}
            if rif is None:
                rif = dict(lam=lam_s, var=dvar, qub=dqub)
            qs = [int(x) for x in qb[j]]
            riga = dict(intensita_cz=intensita, n=self.n, campagna="C2" if cf["nome"] == "C2" else "C3",
                        permutazione=cf["nome"], schema=list(self.uno), variabili_per_qubit=cf["variabili_per_qubit"],
                        lam=lam_s, criterio=crit, esecuzioni_senza_valide=vuote, qubit_ottimo=qs,
                        ottimo_su_uno=sum(self.uno[x] for x in qs), V_var=distanza(dvar, rif["var"]),
                        V_qub=distanza(dqub, rif["qub"]), criteri={str(k): v[0] for k, v in passi.items()},
                        secondi=time.time() - t, **r)
            righe.append(riga)
            print(f"  CZ {100 * intensita:.2f}% n={self.n:2d} {cf['nome']:>12}: lam {lam_s:8.5f} A1 {r['A1']:.3f} "
                  f"P(S*) {100 * r['p_ottimo']:6.3f}% posto {r['posto']:3d} A3 {100 * r['A3']:5.1f}% "
                  f"gruppi {r['gruppi_scelti']:3d} AUC att. {r['auc_attesa']:.4f} ottimo su {riga['ottimo_su_uno']} "
                  f"qubit '1' {time.time() - t:4.0f} s", flush=True)
        return righe


def main():
    t0 = time.time()
    m = mediane()
    base = {(r["n"], r["lam"]): r for r in json.loads(BASE.read_text())}
    problemi = {n: Problema(n, base) for n in DIMENSIONI}

    print("CONTROLLO con i valori misurati di ibm_fez (CZ 0,39%): C2 deve ridare i risultati del 06/11", flush=True)
    vecchi = json.loads(RIF.read_text())
    mm, _ = scalate(m, m["cz"])
    for n, p in problemi.items():
        r = p.esegui(Schema(p.uno, mm), m["cz"], solo_c2=True)[0]
        v = next(x for x in vecchi if x["n"] == n and x["campagna"] == "C2")
        ok = r["lam"] == v["lam"] and abs(r["criterio"] - v["criterio"]) < 1e-9 and abs(r["A3"] - v["A3"]) < 1e-9
        print(f"  n = {n}: lam {r['lam']:.5f} contro {v['lam']:.5f}, criterio scarto {abs(r['criterio'] - v['criterio']):.1e}, "
              f"A3 {100 * r['A3']:.1f}% contro {100 * v['A3']:.1f}%: {'ok' if ok else 'NON SUPERATO'}", flush=True)
        if not ok:
            sys.exit("controllo non superato")

    uscita = []
    for cz in INTENSITA:
        mm, f = scalate(m, cz)
        porte, ok = controllo_modello(mm)
        print(f"\nINTENSITA' CZ {100 * cz:.2f}% (fattore {f:.3f}): SX e X {100 * mm['sx']:.4f}%, lettura "
              f"{100 * mm['lettura']:.3f}%, T1 {mm['T1'] * 1e6:.0f} us, T2 {mm['T2'] * 1e6:.0f} us; errore medio del modello: "
              f"SX {100 * porte['sx']:.4f}%, CZ fra due '1' {100 * porte['cz_11']:.4f}%, CZ fra '1' e '0' "
              f"{100 * porte['cz_10']:.4f}%: {'ok' if ok else 'NON SUPERATO'}", flush=True)
        if not ok:
            sys.exit("controllo del modello non superato")
        for n, p in problemi.items():
            uscita += p.esegui(Schema(p.uno, mm), cz)
            USCITA.write_text(json.dumps(uscita, indent=1))

    print("\nRIASSUNTO: A3 al crescere dell'errore della CZ (C2; C3 = 9 permutazioni)", flush=True)
    for n in DIMENSIONI:
        c1 = next(r for r in base.values() if r["n"] == n and r.get("scelto"))
        print(f"n = {n}: senza errori (C1) A3 {100 * c1['A3']:.1f}% (lam {c1['lam']:.5f})", flush=True)
        punti = [(cz, [r for r in uscita if r["n"] == n and r["intensita_cz"] == cz]) for cz in INTENSITA]
        punti.append((m["cz"], [r for r in vecchi if r["n"] == n]))
        for cz, rr in sorted(punti, key=lambda t: t[0]):
            c2 = next(r for r in rr if r["campagna"] == "C2")
            c3 = np.array([r["A3"] for r in rr if r["campagna"] == "C3"])
            print(f"  CZ {100 * cz:.2f}%: C2 A3 {100 * c2['A3']:5.1f}% (lam {c2['lam']:.5f}, P(S*) {100 * c2['p_ottimo']:.2f}%); "
                  f"C3 A3 medio {100 * c3.mean():5.1f}%, da {100 * c3.min():5.1f}% a {100 * c3.max():5.1f}%, "
                  f"ds {100 * c3.std(ddof=1):4.1f} punti; S* primo {sum(r['posto'] == 1 for r in rr)}/{len(rr)}; "
                  f"AUC attesa da {min(r['auc_attesa'] for r in rr):.4f} a {max(r['auc_attesa'] for r in rr):.4f}"
                  + ("  [06/11, valori misurati]" if cz == m["cz"] else ""), flush=True)
    print(f"in tutto {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
