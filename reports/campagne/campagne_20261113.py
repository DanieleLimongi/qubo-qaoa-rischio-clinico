"""Campagne del 13/11/2026: C1, C2 e C3 a 5, 10 e 12 qubit con la regola dei primi tre e 100.000 misure.

Rispetto al rilancio del 12/11 (rilancio_20261112.py, che resta com'e') cambiano due cose:
- regola di restituzione: fra i 3 gruppi validi piu' frequenti (a parita' di conteggio l'indice piu' basso, come
  prima) si restituisce quello di energia QUBO piu' bassa; la stessa regola entra nel criterio di lambda e in quello
  degli strati. Accanto si registra anche la regola stretta (solo il piu' frequente, A3_stretto);
- misure per esecuzione: 100.000, il massimo di ibm_fez per circuito (prima 8.192). Esecuzioni 2.000, semi uguali.
Il resto e' il codice del 12/11, importato: istanze, angoli, circuiti, schema di errori, criterio con le sue
convenzioni. A 5 e 10 qubit istanze e angoli sono quelli del 12/11 (gli angoli non dipendono ne' dalla regola ne'
dalle misure); la scelta degli strati si rifa' con il modello completo di ibm_fez e la stessa disposizione sul chip.
A 12 qubit: istanze dal registro dell'esperimento del 04/11, alfa 0,425 dalla taratura, angoli cercati come nel
capitolo 4 fino a 3 strati, p fissato a 3 (prima occhiata: la scelta col modello completo e' a parte).
La verifica della Proposizione 3 non si ripete: il 12/11 e' passata (scarto 4e-15) e non dipende dalla regola.
Le AUC si calcolano alla fine, una volta per gruppo, con il codice del servizio di valutazione chiamato in locale
(solo /valuta sullo sviluppo, mai /test). Uscite in reports/campagne/campagne_20261113/.
    .venv/bin/python -u reports/campagne/campagne_20261113.py --fase strati --n 10 --parte 0 --parti 3
"""

import argparse
import importlib.util
import json
import os
import shutil
import sys
import time
import warnings
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore")
S = Path(__file__).resolve().parent
RADICE = S.parents[1]
sys.path.insert(0, str(S))
import rilancio_20261112 as RL  # noqa: E402
import mixer_xy as X  # noqa: E402
import due_angoli as D  # noqa: E402
import taratura_lambda_errori as E  # noqa: E402
from c2c3_schema import Schema, mediane  # noqa: E402
from c3_fez import distanza  # noqa: E402
from strati_lambda_fez import Fez  # noqa: E402
from circuito import ising  # noqa: E402

IERI = RL.CARTELLA
CARTELLA = S / "campagne_20261113"
RL.CARTELLA = CARTELLA                 # leggi, scrivi e Problema del 12/11 lavorano nella cartella di oggi
X.MISURE = 100_000
CANDIDATI = 3
ESPERIMENTO = RADICE / "data/esecuzioni/esperimento_senza_rifinitura_20261104.jsonl"
TARATURA_12 = RADICE / "reports/qubo/taratura_alfa_20261112/riepilogo.json"
leggi, scrivi = RL.leggi, RL.scrivi


# ------------------------------------------------------------------ regola

def scelta(cont, dv):
    """Per ogni esecuzione l'indice del gruppo restituito: fra i CANDIDATI piu' frequenti (con almeno una misura) quello
    di energia minima; -1 se l'esecuzione non ha misure valide."""
    m = min(CANDIDATI, cont.shape[1])
    ordine = np.argsort(-cont, axis=1, kind="stable")[:, :m]
    e = np.where(np.take_along_axis(cont, ordine, 1) > 0, dv[ordine], np.inf)
    s = ordine[np.arange(len(ordine)), np.argmin(e, 1)]
    return np.where(cont.sum(1) > 0, s, -1)


def energia_attesa(p, interi, dv, alfa, seme):
    """Il criterio di lambda e degli strati con la regola: energia media del gruppo restituito in 2.000 esecuzioni;
    un'esecuzione senza misure valide vale alfa."""
    c = np.random.default_rng(seme).multinomial(X.MISURE, p, size=E.R_ESECUZIONI)[:, interi]
    s = scelta(c, np.asarray(dv))
    e = np.where(s < 0, alfa, np.asarray(dv)[np.maximum(s, 0)])
    return float(e.mean()), float(e.std()), int((s < 0).sum())


def indicatori(prob_valide, A1, cont, j, nomi, dv):
    """KPI con la regola; le AUC si aggiungono alla fine (scelte = quante volte e' stato restituito ogni gruppo)."""
    pv = prob_valide / A1
    s = scelta(cont, np.asarray(dv))
    uniche, volte = np.unique(s, return_counts=True)
    return dict(A1=float(A1), p_ottimo=float(pv[j]), A2xG=float(len(pv) * pv[j]), posto=1 + int((pv > pv[j]).sum()),
                A3=float(np.mean(s == j)), A3_stretto=float(np.mean(np.argmax(cont, axis=1) == j)),
                gruppi_scelti=int((uniche >= 0).sum()), senza_valide=int((s < 0).sum()),
                scelte={("|".join(nomi[u]) if u >= 0 else "-"): int(v) for u, v in zip(uniche, volte)},
                candidati=CANDIDATI, misure=X.MISURE)


def pulisci(p):
    p = np.clip(np.asarray(p, float), 0, None)
    return p / p.sum()


class Problema(RL.Problema):
    def scegli(self, cf, prob_di):
        passi = {}
        for d in range(RL.DIMEZZAMENTI + 1):
            pr = pulisci(prob_di(d))
            crit, _, vuote = energia_attesa(pr, cf["interi"], cf["dv"], self.alfa, X.SEME + 1)
            passi[d] = (crit, pr, vuote)
        d_s = min(passi, key=lambda x: passi[x][0])          # a parita' il peso maggiore
        crit, pr, vuote = passi[d_s]
        it = cf["interi"]
        cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, it]
        r = indicatori(pr[it], pr[it].sum(), cont, cf["j"], cf["nomi"], cf["dv"])
        return passi, dict(lam=self.lam(d_s), d=d_s, criterio=crit, esecuzioni_senza_valide=vuote,
                           criteri={str(self.lam(d)): v[0] for d, v in passi.items()}, **r)


RL.Problema = Problema


# ----------------------------------------------------------------- istanze

def fase_istanze(n):
    CARTELLA.mkdir(exist_ok=True)
    if n in (5, 10):
        shutil.copy(IERI / f"istanze_n{n}.json", CARTELLA / f"istanze_n{n}.json")
        print(f"n = {n}: istanze del 12/11 copiate", flush=True)
        return
    alfa = json.loads(TARATURA_12.read_text())["alfa_scelto"]
    rif, perm = None, []
    for riga in open(ESPERIMENTO):
        e = json.loads(riga)
        c, camp = e["configurazione"], e.get("campagna") or ""
        if c["ripetizione"] != 0 or c["n"] != n:
            continue
        if camp.startswith("C1-"):
            rif = e
        elif camp.startswith("C3-"):
            perm.append((c["ampiezza"], c["replica"]))
    perm.sort()
    c, variabili = rif["configurazione"], rif["lasso"]["variabili"]
    if c["dataset"] != "sviluppo":
        sys.exit("le matrici si costruiscono solo sullo sviluppo")
    Q = RL.servizio_qubo()

    def chiedi(a, ampiezza, replica):
        r = Q.costruisci_matrice(Q.Richiesta(dataset=c["dataset"], colonna_esito=c["colonna_esito"], variabili=variabili,
                                             k=c["k"], alfa=a, ampiezza=ampiezza, replica=replica)).model_dump()
        r.pop("secondi")
        return r

    vecchia = chiedi(c["alfa"], 0, 0)
    scarto = float(np.abs(np.array(vecchia["matrice"]) - np.array(rif["qubo"]["matrice"])).max())
    print(f"n = {n}: controllo, con alfa {c['alfa']} il codice del servizio rifa' la matrice del 04/11: scarto {scarto:.1e}; "
          f"{len(perm)} permutazioni {perm}", flush=True)
    if scarto > 1e-12 or len(perm) != 9:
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
    print(f"n = {n}: alfa {alfa} (dalla taratura), lambda0 {lam0:.6f} (atteso {atteso:.6f}); S* uguale in tutte: "
          f"{len(ottimi) == 1}; S* = {sorted(next(iter(ottimi)))}", flush=True)
    if abs(lam0 - atteso) > 1e-12 or len(ottimi) != 1:
        sys.exit("controllo non superato")
    scrivi(f"istanze_n{n}.json", dict(n=n, alfa=alfa, conf=dict(c, alfa=alfa), variabili=variabili,
                                      ottimo=sorted(next(iter(ottimi))), configurazioni=configurazioni))


# ------------------------------------------------------------------ strati

def fase_strati(n, parte, parti):
    """5 e 10 qubit: angoli del 12/11, criterio con la regola sul modello completo di ibm_fez (stessa disposizione)."""
    t0 = time.time()
    pb = Problema(n, con_angoli=False)
    c2 = pb.conf[0]
    ieri = json.loads((IERI / f"strati_n{n}.json").read_text())
    fez = Fez()
    RL.fili(fez.sim)
    fez.disposizione = ieri[0]["qubit_fisici"]
    passi = []
    for x in ieri:
        if x["d"] % parti != parte:
            continue
        t = time.time()
        p, d, a = x["p"], x["d"], np.array(x["angoli"])
        crit_id, _, _ = energia_attesa(pb.ideale(d, a), c2["interi"], c2["dv"], pb.alfa, X.SEME + 1)
        pr, cz = fez.prob(pb.logico(c2, d, a))
        pr = pulisci(pr)
        crit, dev, vuote = energia_attesa(pr, c2["interi"], c2["dv"], pb.alfa, X.SEME + 1)
        it = c2["interi"]
        cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, it]
        r = indicatori(pr[it], pr[it].sum(), cont, c2["j"], c2["nomi"], c2["dv"])
        passi.append(dict(n=n, alfa=pb.alfa, p=p, d=d, lam=pb.lam(d), cz=cz, energia_ideale=x["energia_ideale"],
                          criterio_ideale=crit_id, criterio=crit, deviazione=dev, esecuzioni_senza_valide=vuote,
                          ricerca=x["ricerca"], angoli=x["angoli"], qubit_fisici=list(fez.disposizione),
                          secondi=time.time() - t, **r))
        print(f"p {p} d {d}: lam {pb.lam(d):.5f} CZ {cz} criterio {crit:.5f} A1 {r['A1']:.3f} posto {r['posto']} "
              f"A3 {100 * r['A3']:.1f}% (stretta {100 * r['A3_stretto']:.1f}%) {time.time() - t:.0f} s", flush=True)
        scrivi(f"strati_n{n}_parte{parte}.json", passi)
    print(f"parte {parte}/{parti} finita in {time.time() - t0:.0f} s", flush=True)


def fase_strati_unisci(n, parti):
    passi = []
    for i in range(parti):
        passi += leggi(f"strati_n{n}_parte{i}.json")
    if len(passi) != RL.STRATI_MASSIMI * (RL.DIMEZZAMENTI + 1):
        sys.exit(f"strati incompleti: {len(passi)}")
    passi.sort(key=lambda x: (x["p"], x["d"]))
    s = min(passi, key=lambda x: x["criterio"])   # in ordine di p e poi di d: a parita' meno strati, poi peso maggiore
    for x in passi:
        x["scelto"] = x is s
    scrivi(f"strati_n{n}.json", passi)
    print(f"n = {n}: scelti p = {s['p']}, lam = {s['lam']:.5f} (criterio {s['criterio']:.5f}); A3 {100 * s['A3']:.1f}% "
          f"(stretta {100 * s['A3_stretto']:.1f}%), posto di S* {s['posto']}", flush=True)
    for p in range(1, RL.STRATI_MASSIMI + 1):
        b = min((x for x in passi if x["p"] == p), key=lambda x: x["criterio"])
        print(f"  p = {p}: miglior lam {b['lam']:.5f}, criterio {b['criterio']:.5f}, CZ {b['cz']}, A3 {100 * b['A3']:.1f}% "
              f"(stretta {100 * b['A3_stretto']:.1f}%)", flush=True)


def fase_angoli(n, p_fisso=3):
    """12 qubit: angoli senza errori come nel capitolo 4 fino a p_fisso strati, per i 9 candidati; p fissato."""
    t0 = time.time()
    RL.STRATI_MASSIMI = p_fisso
    pb = Problema(n, con_angoli=False)
    angoli = {}
    for d in range(RL.DIMEZZAMENTI + 1):
        lam = pb.lam(d)
        circ = D.Circuito(pb.F + lam * pb.P, lam * pb.P, pb.F, n)
        f = lambda x, circ=circ: circ.energia(x, False)  # noqa: E731
        if d == 0:
            migliori = RL.percorsi(f, np.linspace(0, 2 * np.pi / lam, RL.N_GAMMA, endpoint=False),
                                   np.linspace(0, np.pi, RL.N_BETA, endpoint=False))
            for p, (e, a, info) in migliori.items():
                angoli[(p, d)] = (a, e, info)
        else:
            for p in range(1, p_fisso + 1):
                angoli[(p, d)] = RL.bfgs(f, [angoli[(p, d - 1)][0]])
        print(f"d = {d}: {time.time() - t0:.0f} s", flush=True)
    non_conv = [k for k, v in angoli.items() if not v[2]["convergente"]]
    righe = [dict(n=n, alfa=pb.alfa, p=p, d=d, lam=pb.lam(d), energia_ideale=e, ricerca=info,
                  angoli=np.asarray(a).tolist(), scelto=(p == p_fisso and d == 0), nota="p fissato, senza scelta "
                  "col modello completo") for (p, d), (a, e, info) in sorted(angoli.items())]
    scrivi(f"strati_n{n}.json", righe)
    print(f"n = {n}: angoli pronti in {time.time() - t0:.0f} s; ricerche non arrivate al gradiente 1e-5: "
          f"{len(non_conv)} su {len(angoli)} {non_conv}", flush=True)


# ------------------------------------------------------------- C1, C2, C3

def fase_c1(n):
    t0 = time.time()
    pb = Problema(n)
    c2 = pb.conf[0]
    _, r = pb.scegli(c2, lambda d: pb.ideale(d, pb.angoli[d]))
    scrivi(f"c1_n{n}.json", dict(c1=dict(n=n, p=pb.p, alfa=pb.alfa, campagna="C1", permutazione="riferimento",
                                         variabili_per_qubit=c2["variabili_per_qubit"], **r)))
    print(f"n = {n}, p = {pb.p}: C1 lam {r['lam']:.5f} A1 {r['A1']:.3f} P(S*) {100 * r['p_ottimo']:.3f}% posto {r['posto']} "
          f"A3 {100 * r['A3']:.1f}% (stretta {100 * r['A3_stretto']:.1f}%) gruppi {r['gruppi_scelti']}; "
          f"{time.time() - t0:.0f} s", flush=True)


def fase_errori(n, parte, parti, schema="00110"):
    t0 = time.time()
    pb = Problema(n)
    mm = mediane()
    uno = tuple(RL.SCHEMI[schema][i % 5] for i in range(n))
    c2 = pb.conf[0]
    if parte == 0:
        zero = Schema((0,) * n, mm)
        RL.fili(zero.sim)
        pulito, ncz = zero.prob(pb.logico(c2, 0, pb.angoli[0]))
        scarto = float(np.abs(pulito - pb.ideale(0, pb.angoli[0])).max())
        h, J = ising(c2["Q"])
        massimo_cz = 2 * pb.p * int(np.count_nonzero(np.triu(J, 1)))
        print(f"controlli: schema tutto a 0 contro numpy, scarto {scarto:.1e}; CZ {ncz} (al massimo {massimo_cz}, "
              f"cioe' niente SWAP)", flush=True)
        if scarto > 1e-8 or ncz > massimo_cz:
            sys.exit("controllo non superato")
    sch = Schema(uno, mm)
    RL.fili(sch.sim)
    righe = []
    for i, cf in enumerate(pb.conf):
        if i % parti != parte:
            continue
        t = time.time()
        passi, r = pb.scegli(cf, lambda d, cf=cf: sch.prob(pb.logico(cf, d, pb.angoli[d]))[0])
        it = cf["interi"]
        pv = {d: (v[1][it] / v[1][it].sum()).tolist() for d, v in passi.items()}
        righe.append(dict(indice=i, n=n, p=pb.p, alfa=pb.alfa, schema=list(uno), campagna="C2" if i == 0 else "C3",
                          permutazione=cf["nome"], variabili_per_qubit=cf["variabili_per_qubit"], valide=pv,
                          secondi=time.time() - t, **r))
        scrivi(f"errori_n{n}_parte{parte}.json", righe)
        print(f"  {cf['nome']:>11}: lam {r['lam']:8.5f} A1 {r['A1']:.3f} P(S*) {100 * r['p_ottimo']:6.3f}% posto "
              f"{r['posto']:3d} A3 {100 * r['A3']:5.1f}% (stretta {100 * r['A3_stretto']:5.1f}%) gruppi "
              f"{r['gruppi_scelti']:3d} {time.time() - t:4.0f} s", flush=True)
    print(f"parte {parte}/{parti} finita in {time.time() - t0:.0f} s", flush=True)


def fase_errori_unisci(n, parti):
    pb = Problema(n)
    righe = []
    for i in range(parti):
        righe += leggi(f"errori_n{n}_parte{i}.json")
    righe.sort(key=lambda x: x["indice"])
    if [x["indice"] for x in righe] != list(range(len(pb.conf))):
        sys.exit("configurazioni mancanti")
    d_r = righe[0]["d"]                                   # le distanze al lam di C2
    rif = None
    for x, cf in zip(righe, pb.conf):
        pv = x.pop("valide")[str(d_r)]
        dvar = {frozenset(cf["nomi"][i]): float(pv[i]) for i in range(len(pv))}
        dqub = {frozenset(int(q) for q in cf["qb"][i]): float(pv[i]) for i in range(len(pv))}
        if rif is None:
            rif = dict(var=dvar, qub=dqub)
        qs = [int(q) for q in cf["qb"][cf["j"]]]
        x.update(qubit_ottimo=qs, ottimo_su_uno=sum(x["schema"][q] for q in qs), V_var=distanza(dvar, rif["var"]),
                 V_qub=distanza(dqub, rif["qub"]))
    scrivi(f"errori_n{n}.json", righe)
    c3 = np.array([x["A3"] for x in righe[1:]])
    print(f"n = {n}: C2 A3 {100 * righe[0]['A3']:.1f}%; C3 medio {100 * c3.mean():.1f}% (da {100 * c3.min():.1f} a "
          f"{100 * c3.max():.1f}%); V_var < V_qub {sum(x['V_var'] < x['V_qub'] for x in righe[1:])}/9", flush=True)


# ------------------------------------------------------------- AUC e riassunto

def valutazione_locale():
    """Il codice del servizio di valutazione (servizi/valutazione/app.py) chiamato in locale: solo /valuta."""
    os.environ["CARTELLA_DATI"] = str(RADICE / "data/processed/preparato")
    sys.path.insert(0, str(RADICE / "servizi/valutazione"))
    spec = importlib.util.spec_from_file_location("servizio_valutazione", RADICE / "servizi/valutazione/app.py")
    V = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(V)

    def chiama(url, percorso, dati):
        if percorso != "/valuta":
            raise ValueError("solo /valuta sullo sviluppo, mai /test")
        return V.valuta_esecuzione(V.Richiesta(**dati))
    X.chiama = chiama


def auc_attesa(x, val):
    tot = sum(v for g, v in x["scelte"].items() if g != "-")
    return sum(v * val.auc(tuple(g.split("|"))) for g, v in x["scelte"].items() if g != "-") / tot


def fase_auc(n):
    t0 = time.time()
    valutazione_locale()
    pb = Problema(n)
    for nome in (f"strati_n{n}.json", f"c1_n{n}.json", f"errori_n{n}.json"):
        if not (CARTELLA / nome).exists():
            continue
        dati = leggi(nome)
        righe = dati if isinstance(dati, list) else [dati["c1"]]
        for x in righe:
            if "scelte" in x:
                x["auc_attesa"] = auc_attesa(x, pb.val)
        scrivi(nome, dati)
    c2 = pb.conf[0]
    print(f"n = {n}: AUC calcolate per {len(pb.val.cache)} gruppi in {time.time() - t0:.0f} s; AUC di S* "
          f"{pb.val.auc(c2['nomi'][c2['j']]):.4f}", flush=True)


def caso(n):
    """Lo stesso conteggio con misure uniformi sui gruppi validi (stessi semi, stessa regola)."""
    pb = Problema(n, con_angoli=False)
    c2 = pb.conf[0]
    G = len(c2["interi"])
    cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, np.full(G, 1 / G), size=X.B)
    s = scelta(cont, np.asarray(c2["dv"]))
    return float(np.mean(s == c2["j"])), float(np.mean(np.argmax(cont, 1) == c2["j"])), G


def fase_riassunto():
    out = []
    w = out.append
    for n in (5, 10, 12):
        if not (CARTELLA / f"c1_n{n}.json").exists():
            continue
        ist = leggi(f"istanze_n{n}.json")
        a3c, a3s, G = caso(n)
        w(f"\n===== n = {n}: alfa {ist['alfa']}, {G} gruppi validi, S* {ist['ottimo']}")
        w(f"regola: migliore energia QUBO fra i primi {CANDIDATI}; {X.MISURE} misure, {X.B} esecuzioni")
        w(f"a caso (misure uniformi sui gruppi validi): regola {100 * a3c:.1f}%, solo il piu' frequente {100 * a3s:.1f}%")
        st = leggi(f"strati_n{n}.json")
        s = next(x for x in st if x["scelto"])
        if "criterio" in s:
            w(f"strati col modello completo di ibm_fez: scelti p = {s['p']}, lam {s['lam']:.5f}, A3 {100 * s['A3']:.1f}% "
              f"(stretta {100 * s['A3_stretto']:.1f}%), posto {s['posto']}, AUC att. {s.get('auc_attesa', float('nan')):.4f}")
            for p in range(1, RL.STRATI_MASSIMI + 1):
                b = min((x for x in st if x["p"] == p), key=lambda x: x["criterio"])
                w(f"  p = {p}: lam {b['lam']:.5f} criterio {b['criterio']:.5f} CZ {b['cz']} A1 {b['A1']:.3f} posto "
                  f"{b['posto']} A3 {100 * b['A3']:.1f}% (stretta {100 * b['A3_stretto']:.1f}%)")
        else:
            w(f"strati: p = {s['p']} fissato (senza scelta col modello completo)")
        r = leggi(f"c1_n{n}.json")["c1"]
        w(f"C1 senza errori: lam {r['lam']:.5f} A1 {r['A1']:.3f} P(S*) {100 * r['p_ottimo']:.3f}% posto {r['posto']} "
          f"A3 {100 * r['A3']:.1f}% (stretta {100 * r['A3_stretto']:.1f}%) gruppi {r['gruppi_scelti']} AUC att. "
          f"{r.get('auc_attesa', float('nan')):.4f}")
        if (CARTELLA / f"errori_n{n}.json").exists():
            rr = leggi(f"errori_n{n}.json")
            x = rr[0]
            w(f"C2 con errori (schema {' '.join(map(str, x['schema']))}, valori misurati): lam {x['lam']:.5f} A1 {x['A1']:.3f} "
              f"P(S*) {100 * x['p_ottimo']:.3f}% posto {x['posto']} A3 {100 * x['A3']:.1f}% (stretta "
              f"{100 * x['A3_stretto']:.1f}%) AUC att. {x.get('auc_attesa', float('nan')):.4f}")
            c3 = np.array([y["A3"] for y in rr[1:]])
            c3s = np.array([y["A3_stretto"] for y in rr[1:]])
            w(f"C3, 9 permutazioni: A3 medio {100 * c3.mean():.1f}% (da {100 * c3.min():.1f} a {100 * c3.max():.1f}%); "
              f"stretta {100 * c3s.mean():.1f}% (da {100 * c3s.min():.1f} a {100 * c3s.max():.1f}%); S* primo "
              f"{sum(y['posto'] == 1 for y in rr)}/10; V_var < V_qub {sum(y['V_var'] < y['V_qub'] for y in rr[1:])}/9; "
              f"AUC att. media {np.mean([y.get('auc_attesa', np.nan) for y in rr[1:]]):.4f}")
            for y in rr[1:]:
                w(f"    {y['permutazione']:>11}: lam {y['lam']:.5f} A3 {100 * y['A3']:5.1f}% (stretta "
                  f"{100 * y['A3_stretto']:5.1f}%) posto {y['posto']} S* su {y['ottimo_su_uno']} qubit rumorosi")
    testo = "\n".join(out)
    print(testo)
    (CARTELLA / "riassunto.txt").write_text(testo + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--fase", required=True, choices=["istanze", "strati", "strati_unisci", "angoli", "c1", "errori",
                                                      "errori_unisci", "auc", "riassunto"])
    ap.add_argument("--n", type=int, choices=[5, 10, 12])
    ap.add_argument("--parte", type=int, default=0)
    ap.add_argument("--parti", type=int, default=1)
    a = ap.parse_args()
    if a.fase != "riassunto" and a.n is None:
        ap.error("--n serve per questa fase")
    {"istanze": lambda: fase_istanze(a.n), "strati": lambda: fase_strati(a.n, a.parte, a.parti),
     "strati_unisci": lambda: fase_strati_unisci(a.n, a.parti), "angoli": lambda: fase_angoli(a.n),
     "c1": lambda: fase_c1(a.n), "errori": lambda: fase_errori(a.n, a.parte, a.parti),
     "errori_unisci": lambda: fase_errori_unisci(a.n, a.parti), "auc": lambda: fase_auc(a.n),
     "riassunto": fase_riassunto}[a.fase]()


if __name__ == "__main__":
    main()
