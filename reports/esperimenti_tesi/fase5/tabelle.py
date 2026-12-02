"""Fase 5, tabelle dai risultati del rifacimento (nessuna simulazione, nessun dato dei pazienti):
  11  minimo globale del QUBO al peso ridotto: con lambda_0 (d = 0) e con i pesi scelti in C1 e C2, quante variabili
      ha la configurazione di energia minima, se e' valida, quante configurazioni non valide stanno sotto S*;
  18  conteggi delle porte CZ con gli strati scelti: logiche (2 per coppia per strato), soggette allo schema
      0 0 1 1 0 (coppie con almeno un qubit rumoroso), del modello con lo schema (connettivita' completa) e del modello
      completo di ibm_fez (dopo l'instradamento sul chip); stima euristica (1 - e)^c con l'errore CZ mediano;
  20  vettori delle 9 permutazioni di C3 e numero di variabili spostate;
  22  tutte le coppie (strati, peso) provate, in strati_tutte.tsv;
  28  costi per fase: processi, tempo, picco di memoria (log/n{n}/costi.tsv) e memoria teorica della simulazione.
    .venv/bin/python -u reports/esperimenti_tesi/fase5/tabelle.py
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

R0 = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(R0 / "reports/esperimenti_tesi"))
sys.argv = sys.argv[:1]
import regia as G  # noqa: E402

C, K = G.C, G.K
QUI = Path(__file__).resolve().parent
righe = []


def w(s=""):
    righe.append(s)
    print(s, flush=True)


e_cz = G.mediane()["cz"]
w(f"errore CZ mediano di ibm_fez (calibrazione di FakeFez): {100 * e_cz:.3f}%")
tutte = []
for n in (5, 10, 12):
    pb = C.Problema(n)
    c2 = pb.conf[0]
    s_int = int(c2["interi"][c2["j"]])
    c1 = G.leggi(f"c1_n{n}.json")["c1"]
    cc2 = G.leggi(f"errori_n{n}_c2.json")[0]
    strati = G.leggi(f"strati_n{n}.json")
    scelta = next(r for r in strati if r["scelto"])
    w(f"\n===== n = {n}, p = {pb.p}, alfa = {pb.alfa}")

    # 11
    w("11 minimo globale del QUBO:")
    uni = np.array([bin(i).count("1") for i in range(1 << n)])
    for nome, d in (("lambda_0", 0), ("peso di C1", c1["d"]), ("peso di C2", cc2["d"])):
        E = pb.F + pb.lam(d) * pb.P
        g = int(np.argmin(E))
        sotto = int(np.sum((E < E[s_int]) & (pb.P > 0)))
        valide_sotto = int(np.sum((E < E[s_int] - 1e-12) & (pb.P == 0)))
        w(f"  {nome:11s} lam {pb.lam(d):.5f}: minimo con {uni[g]} variabili ({'valido' if uni[g] == K else 'NON valido'}"
          f"{', = S*' if g == s_int else ''}); configurazioni non valide sotto S* {sotto} su {int((pb.P > 0).sum())}; "
          f"valide sotto S* {valide_sotto}")

    # 18
    h, J = G.ising(c2["Q"])
    coppie = [(i, j) for i in range(n) for j in range(i + 1, n) if J[i, j] != 0]
    sch = G.schema(n)
    soggette = sum(1 for i, j in coppie if sch[i] or sch[j])
    controllo = next(x for f in sorted(G.QUI.glob(f"c2_n{n}_parte*.json")) for x in json.loads(f.read_text())
                     if x.get("controllo"))
    logiche, cz_sog = 2 * pb.p * len(coppie), 2 * pb.p * soggette
    w(f"18 porte CZ con p = {pb.p}: coppie accoppiate {len(coppie)}/{n * (n - 1) // 2}; logiche {logiche}; soggette "
      f"allo schema {cz_sog} ({sum(sch)} qubit rumorosi su {n}); modello con lo schema {controllo['cz']}; modello "
      f"completo di ibm_fez {scelta['cz']} (dopo l'instradamento)")
    w(f"   stima euristica (1 - e)^c, e = {100 * e_cz:.3f}%: schema {100 * (1 - e_cz) ** cz_sog:.1f}%, modello completo "
      f"{100 * (1 - e_cz) ** scelta['cz']:.1f}% (non e' la probabilita' esatta di un circuito senza errori)")

    # 20
    ref = c2["variabili_per_qubit"]
    w("20 permutazioni di C3 (variabile su ogni qubit; spostate rispetto alla disposizione di riferimento):")
    w(f"  riferimento       {ref}")
    vettori = set()
    for cf in pb.conf[1:]:
        v = cf["variabili_per_qubit"]
        vettori.add(tuple(v))
        w(f"  {cf['nome']:<16s}  {v}  spostate {sum(a != b for a, b in zip(v, ref))}")
    w(f"  permutazioni distinte: {len(vettori)} su {len(pb.conf) - 1}")

    # 22
    for r in strati:
        tutte.append(dict(n=n, p=r["p"], d=r["d"], lam=round(r["lam"], 6), cz=r["cz"], criterio=round(r["criterio"], 6),
                          A3=round(r["A3"], 4), A3_stretto=round(r["A3_stretto"], 4), posto=r["posto"],
                          scelto=r["scelto"]))
    w(f"22 coppie (strati, peso) provate: {len(strati)} (strati {sorted({r['p'] for r in strati})}, 9 pesi); "
      f"scelta p = {scelta['p']}, d = {scelta['d']}")

    # 28
    tutte_fasi = defaultdict(list)            # colonne: fase, parte, parti, cz, secondi, picco, figli, fili, ...
    with open(G.QUI / f"log/n{n}/costi.tsv") as f:
        for x in csv.reader(f, delimiter="\t"):
            if x[9] == "ok":
                tutte_fasi[x[0]].append(x)
    fasi = {}
    for fase, xs in tutte_fasi.items():       # solo l'ultima esecuzione riuscita di ogni fase (dopo riprese e crash)
        ultime = {}
        for x in xs:
            if x[2] == xs[-1][2]:
                ultime[(x[3], x[1])] = x
        fasi[fase] = list(ultime.values())
    w(f"28 costi (16 processori; memoria teorica della matrice densita' {16 * 4 ** n / 2 ** 20:.2f} MB):")
    for fase, xs in fasi.items():
        sec = [float(x[4]) for x in xs if x[4]]
        picco = max(int(x[5]) for x in xs if x[5])
        figli = max(int(x[6]) for x in xs if x[6])
        w(f"  {fase:15s} esecuzioni {len(xs):2d}  tempo totale {sum(sec):7.0f} s  la piu' lunga {max(sec):6.0f} s  "
          f"picco {picco} MB" + (f" (figli {figli} MB)" if figli else ""))

with open(QUI / "strati_tutte.tsv", "w", newline="") as f:
    wr = csv.DictWriter(f, fieldnames=list(tutte[0]), delimiter="\t")
    wr.writeheader()
    wr.writerows(tutte)
w(f"\ntutte le coppie provate in {(QUI / 'strati_tutte.tsv').relative_to(R0)} ({len(tutte)} righe)")
Path(__file__).with_suffix(".txt").write_text("\n".join(righe) + "\n")
