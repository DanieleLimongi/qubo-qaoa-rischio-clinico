"""Fase 5, punti 05 e 12 della revisione: validazione incrociata annidata della catena di selezione (dati storetime).

Come reports/revisione_20261124/sezione3/cv_annidata.py, sui dati e sui risultati del rifacimento. Per ognuna delle 5
parti esterne per paziente (seme 2026, le stesse delle campagne) TUTTO si rifa' sulle sole 4 parti di addestramento:
  1. preparazione (vocabolari dell'1%, mediane, standardizzazione): lasso_pool.Prep, variante primaria;
  2. LASSO con bisezione fino a n variabili (servizi/lasso/selezione.py), n = 5, 10, 12; T^L_k = prime 3 per peso;
  3. alfa con la regola della taratura (griglia 0,05-0,95, 5 parti interne per paziente, AUC media massima, punto
     medio dei pari merito), con l'ottimo di ogni alfa per enumerazione (la ricottura lo trova: controlli di alfa);
  4. S* = ottimo della funzione obiettivo per enumerazione, con rilevanza e ridondanza delle 4 parti; accanto il
     gruppo ottimo con alfa = (k-1)/(2k-1) = 0,4 (mRMR a differenza, Peng 2005, riscritto per k = 3), fissato prima;
  5. regressione logistica del servizio di valutazione sulle 4 parti, AUC sulla parte esclusa.
Il QAOA non si simula: la sua uscita ideale e' S* (C1, A3 = 100% a 5, 10 e 12 qubit). Stabilita' (punto 12): alfa,
variabili del LASSO e gruppi di ogni parte. Il test non viene letto. Solo aggregati e nomi di variabili.
Protezione: se la memoria libera scende sotto 700 MB i processi si fermano (WSL ha 7,7 GB).
    .venv/bin/python -u reports/esperimenti_tesi/fase5/cv_annidata.py
"""
import os


def memoria_libera_mb():
    for riga in open("/proc/meminfo"):
        if riga.startswith("MemAvailable"):
            return int(riga.split()[1]) // 1024


PADRE_MB, FIGLIO_MB, MARGINE_MB, MINIMA_MB = 1400, 1500, 1000, 700
PROCESSI = max(1, min(5, (memoria_libera_mb() - PADRE_MB - MARGINE_MB) // FIGLIO_MB))
for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = str(max(1, (os.cpu_count() or 16) // PROCESSI))

import importlib.util  # noqa: E402
import itertools  # noqa: E402
import json  # noqa: E402
import multiprocessing  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
import warnings  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from sklearn.metrics import roc_auc_score  # noqa: E402

warnings.filterwarnings("ignore")
RADICE = Path(__file__).resolve().parents[3]
ESP = RADICE / "reports/esperimenti_tesi"
os.chdir(RADICE)
sys.path.insert(0, str(RADICE / "src"))
from lasso_pool import CANDIDATI, Prep, label_of, labels, load, variant_spec  # noqa: E402


def modulo(nome, percorso):
    spec = importlib.util.spec_from_file_location(nome, RADICE / percorso)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


V = modulo("valuta_servizio", "servizi/valutazione/valuta.py")
M = modulo("matrice_servizio", "servizi/qubo/matrice.py")
L = modulo("selezione_servizio", "servizi/lasso/selezione.py")
SEME, K, DIMENSIONI = 2026, 3, (5, 10, 12)
ALFE = [round(0.05 * i, 2) for i in range(1, 20)]
ALFA_TEORICO = (K - 1) / (2 * K - 1)
TOLL = 1e-12

d, meta = load(CANDIDATI)
y = d.target.values.astype(int)
gruppi = d.subject_id.values
spec = variant_spec("primaria", d, meta["r3"])
prep = Prep(d, spec)
lab = labels(meta["r3"])
esterne = V.parti(y, gruppi, SEME)


def F(I, R, combi, alfa):
    ril = I[combi].mean(axis=1)
    red = np.mean([R[combi[:, a], combi[:, b]] for a, b in itertools.combinations(range(K), 2)], axis=0)
    return (1 - alfa) * ril - alfa * red


def ottimo(I, R, alfa):
    combi = np.array(list(itertools.combinations(range(len(I)), K)))
    return tuple(int(i) for i in combi[int(np.argmax(F(I, R, combi, alfa)))])


def auc_su(X, yy, tr, te, colonne):
    m = V.modello().fit(X[np.ix_(tr, colonne)], yy[tr])
    return float(roc_auc_score(yy[te], m.predict_proba(X[np.ix_(te, colonne)])[:, 1]))


def taratura_alfa(Xn, yy, gg):
    """La regola della taratura sulle sole righe date (le 4 parti esterne di addestramento)."""
    interne = V.parti(yy, gg, SEME)
    ingr = [M.ingredienti(Xn[a], yy[a]) for a, _ in interne]
    curva, cache = [], {}
    for alfa in ALFE:
        aucs = []
        for p, (a, b) in enumerate(interne):
            g = ottimo(*ingr[p], alfa)
            if (p, g) not in cache:
                cache[(p, g)] = auc_su(Xn, yy, a, b, list(g))
            aucs.append(cache[(p, g)])
        curva.append(float(np.mean(aucs)))
    curva = np.array(curva)
    pari = np.flatnonzero(curva >= curva.max() - TOLL)
    contiguo = list(pari) == list(range(pari[0], pari[-1] + 1))
    alfa = round((ALFE[pari[0]] + ALFE[pari[-1]]) / 2, 4) if contiguo else ALFE[pari[0]]
    return alfa, curva.tolist(), contiguo, [ALFE[i] for i in pari]


def parte(f):
    t0 = time.time()
    tr, te = esterne[f]
    X, nomi = prep.fit_transform(tr)
    r = dict(parte=f, colonne=len(nomi), righe_addestramento=len(tr), righe_valutazione=len(te))
    r["auc_tutte"] = auc_su(X, y, tr, te, list(range(X.shape[1])))
    for n in DIMENSIONI:
        sel = L.seleziona(X[tr], y[tr], n)
        idx = [int(i) for i in sel["indici"]]
        Xn = np.ascontiguousarray(X[:, idx])
        alfa, curva, contiguo, pari = taratura_alfa(Xn[tr], y[tr], gruppi[tr])
        I, R = M.ingredienti(Xn[tr], y[tr])
        s, s04 = ottimo(I, R, alfa), ottimo(I, R, ALFA_TEORICO)
        tl = (0, 1, 2)                                   # le variabili sono in ordine di peso decrescente
        r[f"n{n}"] = dict(
            variabili=[nomi[i] for i in idx], C=sel["C"], passi=sel["passi"], esatto=sel["esatto"],
            alfa=alfa, alfa_contiguo=contiguo, alfa_pari_merito=pari, curva_alfa=curva,
            S_star=[nomi[idx[i]] for i in s], S_04=[nomi[idx[i]] for i in s04], T_L=[nomi[idx[i]] for i in tl],
            auc_lasso=auc_su(Xn, y, tr, te, list(range(n))),
            auc_S_star=auc_su(Xn, y, tr, te, list(s)), auc_S_04=auc_su(Xn, y, tr, te, list(s04)),
            auc_T_L=auc_su(Xn, y, tr, te, list(tl)))
    r["secondi"] = round(time.time() - t0, 1)
    print(f"parte {f}: {len(nomi)} colonne, {r['secondi']:.0f} s; " + "; ".join(
        f"n={n} alfa {r[f'n{n}']['alfa']} S* {r[f'n{n}']['auc_S_star']:.4f} T {r[f'n{n}']['auc_T_L']:.4f}"
        for n in DIMENSIONI), flush=True)
    return r


if __name__ == "__main__":
    t0 = time.time()
    print(f"sviluppo: {len(d)} permanenze, {len(np.unique(gruppi))} pazienti; 5 parti esterne (seme {SEME}); "
          f"{PROCESSI} processi insieme; memoria libera {memoria_libera_mb()} MB", flush=True)
    with multiprocessing.get_context("fork").Pool(PROCESSI) as pool:
        attese = [pool.apply_async(parte, (f,)) for f in range(5)]
        minima = memoria_libera_mb()
        while not all(a.ready() for a in attese):
            time.sleep(2)
            minima = min(minima, memoria_libera_mb())
            if minima < MINIMA_MB:
                pool.terminate()
                sys.exit(f"FERMATO: memoria libera scesa a {minima} MB (sotto {MINIMA_MB}); rilanciare con meno processi")
        risultati = [a.get() for a in attese]
    print(f"memoria libera minima durante il calcolo: {minima} MB", flush=True)

    righe = ["", "AUC media sulle 5 parti: annidata (tutto rifatto sulle 4 parti) contro campagne (non annidata)"]
    m = lambda k: float(np.mean([r[k] for r in risultati]))  # noqa: E731
    rif = {n: json.loads((ESP / f"riferimenti_n{n}.json").read_text())["valuta"] for n in DIMENSIONI}
    ist = {n: json.loads((ESP / f"istanze_n{n}.json").read_text()) for n in DIMENSIONI}
    righe.append(f"tutte le colonne: annidata {m('auc_tutte'):.4f}  campagne {rif[5]['lasso']['auc_tutte']['media']:.4f}")
    sintesi = dict(tutte=dict(annidata=m("auc_tutte"), campagne=rif[5]["lasso"]["auc_tutte"]["media"]),
                   processi=PROCESSI, memoria_minima_mb=minima)
    for n in DIMENSIONI:
        q = lambda k: [r[f"n{n}"][k] for r in risultati]  # noqa: E731
        a_l, a_s, a_t, a_4 = (np.mean(q(k)) for k in ("auc_lasso", "auc_S_star", "auc_T_L", "auc_S_04"))
        diff = np.array(q("auc_S_star")) - np.array(q("auc_T_L"))
        c = rif[n]
        S_glob, T_glob = list(ist[n]["ottimo"]), c["qubo"]["prime_lasso"]
        uguali_S = sum(sorted(s) == sorted(S_glob) for s in q("S_star"))
        uguali_4 = sum(sorted(s) == sorted(t) for s, t in zip(q("S_04"), q("S_star")))
        uguali_T = sum(sorted(t) == sorted(T_glob) for t in q("T_L"))
        comuni = [len(set(v) & set(ist[n]["variabili"])) for v in q("variabili")]
        righe += [f"n = {n}: LASSO annidata {a_l:.4f} campagne {c['lasso']['auc_n']['media']:.4f} | "
                  f"S* annidata {a_s:.4f} campagne {c['qubo']['auc_ottimo']['media']:.4f} | "
                  f"T^L_k annidata {a_t:.4f} campagne {c['qubo']['auc_prime_lasso']['media']:.4f} | "
                  f"alfa 0,4 annidata {a_4:.4f}",
                  f"        S* - T^L_k annidata {diff.mean():+.4f} (per parte {', '.join(f'{x:+.4f}' for x in diff)}; "
                  f"positiva in {(diff > 0).sum()}/5) campagne {c['qubo']['da_prime_lasso']:+.4f}",
                  f"        alfa per parte {q('alfa')}; S* uguale a quello delle campagne in {uguali_S}/5 parti, "
                  f"T^L_k in {uguali_T}/5; con alfa 0,4 lo stesso gruppo della taratura in {uguali_4}/5; "
                  f"variabili del LASSO in comune con le campagne {comuni} su {n}"]
        sintesi[str(n)] = dict(lasso=dict(annidata=a_l, campagne=c["lasso"]["auc_n"]["media"]),
                              S_star=dict(annidata=a_s, campagne=c["qubo"]["auc_ottimo"]["media"]),
                              T_L=dict(annidata=a_t, campagne=c["qubo"]["auc_prime_lasso"]["media"]),
                              alfa_04=dict(annidata=a_4, stesso_gruppo=uguali_4),
                              differenza=dict(annidata=float(diff.mean()), per_parte=diff.tolist(),
                                              campagne=c["qubo"]["da_prime_lasso"]),
                              alfa=q("alfa"), S_uguale=uguali_S, T_uguale=uguali_T, lasso_in_comune=comuni)
    etich = lambda v: [label_of(x, lab) for x in v]  # noqa: E731
    for n in DIMENSIONI:
        righe.append(f"\nn = {n}, gruppi scelti per parte:")
        for r in risultati:
            x = r[f"n{n}"]
            righe.append(f"  parte {r['parte']}: alfa {x['alfa']} (pari merito {x['alfa_pari_merito'][0]}-"
                         f"{x['alfa_pari_merito'][-1]}) S* {etich(x['S_star'])} | T^L_k {etich(x['T_L'])}")
    righe.append(f"\ntempo {time.time() - t0:.0f} s, {PROCESSI} processi")
    print("\n".join(righe))
    out = Path(__file__).with_suffix("")
    out.with_suffix(".json").write_text(json.dumps(dict(sintesi=sintesi, parti=risultati), indent=1, ensure_ascii=False))
    out.with_suffix(".txt").write_text("\n".join(righe) + "\n")
