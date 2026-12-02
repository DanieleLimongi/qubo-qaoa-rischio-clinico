"""Esperimenti della tesi dal dataset preparato (data/processed/preparato), una dimensione n alla volta.

Catena completa per n = 5, 10 o 12 variabili candidate e k = 3, con il codice delle campagne di
reports/campagne (importato, non copiato) e il codice dei servizi chiamato in locale (i servizi non si toccano):
  lasso           le n variabili del LASSO sulle colonne candidate dello sviluppo (servizi/lasso/selezione.py)
  alfa            taratura di alfa sulle sole n variabili, come dal portale: la funzione di /tara del servizio QUBO
                  (servizi/qubo/taratura.py), 19 valori, 5 parti, con il controllo del punto medio della regola
  alfa_controlli  controlli di alfa per la tesi (punto 10 della revisione), fuori dalla regola: la regola con altre
                  quattro divisioni dei pazienti; per enumerazione di tutti i gruppi, che la curva della regola sia
                  quella dell'ottimo esatto e che in ogni parte il punto medio scelga il gruppo degli estremi
  istanze         matrice QUBO di riferimento e 9 permutazioni (10, 30 e 100%, tre ciascuna, tutte diverse fra loro)
                  con il codice del servizio QUBO; gruppi validi e ottimo S* per enumerazione
  classico        risolutori classici sullo stesso QUBO (punto 16): greedy per scambi e ricottura simulata, 200
                  partenze ciascuno, ed enumerazione; quota di partenze che trovano l'ottimo, distacco e tempo
  angoli          angoli senza errori fino a 6 strati per i 9 pesi; disposizione sul chip dal primo circuito
                  (p = 1, peso lambda0), scelta dal compilatore sul chip intero
  strati          criterio del peso (energia media del gruppo restituito) sul modello completo di ibm_fez per le 54
                  coppie (strati, peso), 1-6 strati per 9 pesi, in parti; strati_unisci: criterio minimo, a parita'
                  meno strati, poi peso maggiore
Il modello completo di ibm_fez e' quello del servizio QAOA (servizi/qaoa/nucleo.py, Fez): dopo la scelta della
disposizione gli scambi usano soltanto i collegamenti fra i suoi qubit, cosi' il circuito resta su n qubit fisici.
  c1              C1 senza errori, peso scelto con il criterio sul circuito ideale
  c2              C2 con lo schema 0 0 1 1 0 e i valori mediani di ibm_fez: i 9 pesi e il controllo del modello
                  divisi fra processi in parallelo; c2_unisci: peso scelto con il criterio e indicatori
  c3              le 9 permutazioni al peso di C2 (bloccato), in parti; errori_unisci: C2 e C3 con le distanze V
  c4              una intensita' della CZ (0,1-0,5%) sulla sola disposizione originale, con strati, angoli e peso
                  di C2 (bloccati), come nella tesi; c4_controllo: a fattore 1 deve ridare C2
  auc             AUC attesa dei gruppi restituiti (codice del servizio di valutazione: solo /valuta, mai /test) e
                  indicatori aggiunti a ogni risultato (punti 13 e 23): P(S*) = A1 x A2, successi su 2.000 e
                  intervallo di Wilson di A3, distacco medio di energia fra il gruppo restituito e S*
  riferimenti     AUC delle n variabili, di tutte le colonne, delle prime k del LASSO e di S*; riferimento del caso
                  (misure uniformi sui gruppi validi, stessa regola e stessi semi)
  riassunto       i numeri principali della dimensione, in riassunto_n{n}.txt
  registro        le esecuzioni nel registro del portale (data/esecuzioni_storetime), con origine 'regia': la
                  taratura (alfa, strati e le 54 coppie) in tarature.jsonl, C1-C4 in registro.jsonl
Regola dei candidati: m = max(1, min(3, floor(0,1 C(n, k)))), cioe' 1 a 5 variabili e 3 a 10 e 12; vale anche nel
criterio del peso e degli strati. 100.000 misure, 2.000 ripetizioni, semi delle campagne. L'ottimo S* serve solo a
misurare i risultati: non entra in nessuna scelta (peso, strati, gruppo restituito).
Indicatori come nel capitolo 4: A1 = probabilita' di una misura valida, A2 = probabilita' di S* fra le valide
(p_ottimo nei file), P(S*) = A1 x A2 = probabilita' che una singola misura dia S*, A3 = successo della pipeline.
Costi (punto 28): ogni fase aggiunge tempo e picco di memoria a log/n<n>/costi.tsv; il riassunto li raccoglie.
Uscite in reports/esperimenti_tesi/ (solo aggregati e parametri, nessun dato di paziente). Dalla radice del progetto:
    .venv/bin/python -u reports/esperimenti_tesi/regia.py --n 5 --fase lasso
La catena di una dimensione e' in regia.sh, in due tempi: il primo (lasso ... c1, c2, auc, riferimenti) da' i numeri
dell'abstract; il secondo (alfa_controlli, c3, c4) quelli per ampliare la tesi. FILI limita i fili di Aer.
"""
from __future__ import annotations

import argparse
import importlib.util
import itertools
import json
import math
import os
import resource
import sys
import time
import warnings
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
QUI = Path(__file__).resolve().parent
RADICE = QUI.parents[1]
CAMPAGNE = RADICE / "reports/campagne"
DATI = RADICE / "data/processed/preparato"
sys.path.insert(0, str(CAMPAGNE))
import campagne_20261113 as C  # noqa: E402
from c2c3_schema import Schema, mediane  # noqa: E402
from c3_fez import distanza  # noqa: E402
from circuito import ising  # noqa: E402
from intensita_errori import controllo_modello, scalate  # noqa: E402

X, RL = C.X, C.RL
C.CARTELLA = RL.CARTELLA = QUI          # leggi e scrivi delle campagne lavorano in questa cartella
K = 3
AMPIEZZE, REPLICHE = (10, 30, 100), 3
INTENSITA = (0.001, 0.002, 0.003, 0.004, 0.005)
SCHEMA = (0, 0, 1, 1, 0)                 # schema della tesi, ripetuto sui qubit
# strati provati nella ricerca di strati e peso: da 1 a 6 a ogni dimensione. A 12 variabili le coppie con 1 strato e
# con 5 e 6 strati sono state calcolate a parte, con lo stesso calcolo e il collegamento limitato ai qubit della
# disposizione, e unite in strati_n12_parte0.json.
STRATI_PROVATI = {5: (1, 2, 3, 4, 5, 6), 10: (1, 2, 3, 4, 5, 6), 12: (1, 2, 3, 4, 5, 6)}
SEMI_PARTI = (2026, 2027, 2028, 2029, 2030)   # la divisione dei pazienti della regola e le quattro del controllo
PARTENZE = 200                           # partenze dei risolutori classici
COSTI = ("fase", "parte", "parti", "cz", "secondi", "picco_MB", "picco_figli_MB", "fili", "processori", "esito",
         "quando")
leggi, scrivi = C.leggi, C.scrivi
assert X.K == K and X.MISURE == 100_000 and X.B == 2000 and RL.STRATI_MASSIMI == 6 and RL.DIMEZZAMENTI == 8
assert C.E.R_ESECUZIONI == X.B           # il criterio usa lo stesso numero di ripetizioni degli indicatori


def candidati(n):
    return max(1, min(3, math.floor(0.1 * math.comb(n, K))))


def wilson(s, b, z=1.959963984540054):
    """Intervallo di Wilson al 95% per s successi su b prove."""
    p = s / b
    den = 1 + z * z / b
    centro = (p + z * z / (2 * b)) / den
    meta = z * math.sqrt(p * (1 - p) / b + z * z / (4 * b * b)) / den
    return max(0.0, centro - meta), min(1.0, centro + meta)


def schema(n):
    return tuple(SCHEMA[i % len(SCHEMA)] for i in range(n))


def modulo(nome, percorso, cartella):
    """Un file dei servizi caricato in locale, senza modificarlo."""
    sys.path.insert(0, str(cartella))
    spec = importlib.util.spec_from_file_location(nome, percorso)
    m = importlib.util.module_from_spec(spec)
    sys.modules[nome] = m                 # serve ai processi della taratura di alfa
    spec.loader.exec_module(m)
    return m


_NUCLEO = []


def fez_servizio(disposizione=None):
    """Il modello completo di ibm_fez del servizio QAOA: con `disposizione` i qubit fisici sono gia' fissati,
    altrimenti li sceglie il compilatore con il primo circuito, sul chip intero."""
    if not _NUCLEO:
        _NUCLEO.append(modulo("nucleo_qaoa", RADICE / "servizi/qaoa/nucleo.py", RADICE / "servizi/qaoa"))
    return _NUCLEO[0].Fez(disposizione)


def descrizione():
    return json.loads((DATI / "descrizione.json").read_text())


# ------------------------------------------------------------------ LASSO e alfa

def fase_lasso(n):
    t0 = time.time()
    sel = modulo("selezione_lasso", RADICE / "servizi/lasso/selezione.py", RADICE / "servizi/lasso")
    desc = descrizione()
    esito, gruppo = desc["colonna_esito"], desc["colonna_gruppo"]
    d = pd.read_parquet(DATI / "sviluppo.parquet")
    candidate = [c for c in d.columns if c not in {esito, gruppo}]   # come il servizio LASSO
    Xd = np.ascontiguousarray(d[candidate].to_numpy(dtype=float))
    if np.isnan(Xd).any():
        sys.exit("valori mancanti nello sviluppo")
    valori = np.sort(d[esito].unique())
    y = (d[esito].to_numpy() == valori[1]).astype(int)
    s = sel.seleziona(Xd, y, n)
    variabili = [candidate[j] for j in s["indici"]]
    et = desc["etichette"]
    scrivi(f"lasso_n{n}.json", dict(n=n, variabili=variabili, etichette=[et.get(v, v) for v in variabili],
                                    pesi=[float(p) for p in s["pesi"]], penalita_C=s["C"], esatto=bool(s["esatto"]),
                                    passi_bisezione=s["passi"], righe=len(d), colonne_candidate=len(candidate),
                                    secondi=time.time() - t0))
    print(f"n = {n}: LASSO su {len(candidate)} colonne e {len(d):,} permanenze, C = {s['C']:.4e} "
          f"(esatto {s['esatto']}, {s['passi']} passi), {time.time() - t0:.0f} s", flush=True)
    for v, p in zip(variabili, s["pesi"]):
        print(f"  {p:+.4f}  {et.get(v, v)}", flush=True)


def qubo_locale():
    """Il codice del servizio QUBO chiamato in locale, come lo chiama il portale (/tara, /costruisci)."""
    Q = RL.servizio_qubo()
    T = sys.modules["taratura"]                   # il modulo della regola di alfa usato da /tara
    assert Q.SEME_PARTI == T.SEME == SEMI_PARTI[0]
    return Q, T


def richiesta_alfa(n):
    desc = descrizione()
    return dict(dataset="sviluppo", colonna_esito=desc["colonna_esito"], colonna_gruppo=desc["colonna_gruppo"],
                variabili=leggi(f"lasso_n{n}.json")["variabili"], k=K)


def fase_alfa(n):
    """alfa con le sole n variabili del LASSO, come quando lo chiede il portale: la funzione di /tara."""
    Q, _ = qubo_locale()
    r = Q.tara_alfa(Q.RichiestaTaratura(**richiesta_alfa(n)))
    scrivi(f"alfa_n{n}.json", r)
    print(f"n = {n}: pari merito {r['alfa_a_pari_merito']} (massimo {r['massimo']:.4f}), tratto contiguo "
          f"{r['tratto_contiguo']}, punto medio come gli estremi {r['centro_come_estremi']}; {r['secondi']:.0f} s",
          flush=True)
    for x in r["curva"]:
        print(f"  alfa {x['alfa']:.2f}: AUC media {x['auc_media']:.4f} (dev. st. {x['auc_sd']:.4f}), sottoinsiemi "
              f"diversi fra le parti {x['sottoinsiemi_diversi_fra_parti']}", flush=True)
    if r["alfa"] is None:
        sys.exit("la regola di alfa non indica un valore")
    print(f"n = {n}: alfa = {r['alfa']}", flush=True)


def fase_alfa_controlli(n):
    """Punto 10, controlli per la tesi fuori dalla regola (non cambiano alfa e non fermano la catena; un esito
    negativo si legge nel riassunto):
    (1) la regola con altre quattro divisioni dei pazienti: alfa e tratto a pari merito devono restare gli stessi;
    (2) per enumerazione di tutti i gruppi, in ogni parte di ogni divisione: l'AUC dell'ottimo esatto per ogni alfa,
        da cui la curva esatta, che deve coincidere con quella della regola (la ricottura ha trovato l'ottimo);
    (3) il punto medio puo' non stare nella griglia: in ogni parte il suo ottimo esatto deve essere quello dei due
        estremi del tratto."""
    t0 = time.time()
    Q, T = qubo_locale()
    rq = richiesta_alfa(n)
    r0 = leggi(f"alfa_n{n}.json")
    alfa, tratto = r0["alfa"], r0["alfa_a_pari_merito"]
    lo, hi = tratto[0], tratto[-1]
    d, Xm, y = Q.dati(rq["dataset"], rq["colonna_esito"], rq["variabili"], K)      # come /tara
    gruppi = d[rq["colonna_gruppo"]].to_numpy()
    nomi = rq["variabili"]
    tutti = np.array(list(itertools.combinations(range(n), K)))
    esiti = {SEMI_PARTI[0]: r0}
    for s in SEMI_PARTI[1:]:
        f = f"alfa_n{n}_seme{s}.json"
        if not (QUI / f).exists():
            scrivi(f, T.tara(Xm, y, gruppi, K, s))
        esiti[s] = leggi(f)
    divisioni, fuori = [], []
    for s, rs in esiti.items():
        misurate = {}

        def auc_parte(tr, te, g):                 # come auc_parte di taratura.tara
            if (tr[0], te[0], g) not in misurate:
                m = T.LogisticRegression(max_iter=3000).fit(Xm[tr][:, list(g)], y[tr])
                misurate[(tr[0], te[0], g)] = float(T.roc_auc_score(y[te], m.predict_proba(Xm[te][:, list(g)])[:, 1]))
            return misurate[(tr[0], te[0], g)]

        per_parte, parti_s = [], []
        for p, (tr, te) in enumerate(T.parti(y, gruppi, s)):
            I, R = T.ingredienti(Xm[tr], y[tr])
            ottimo = {a: tuple(int(i) for i in tutti[int(np.argmax(T.valore(I, R, tutti, a)))]) for a in (*T.ALFE, alfa)}
            per_parte.append([auc_parte(tr, te, ottimo[a]) for a in T.ALFE])
            uguale = ottimo[lo] == ottimo[alfa] == ottimo[hi]
            parti_s.append(dict(parte=p, gruppo_al_punto_medio=[nomi[i] for i in ottimo[alfa]],
                                uguale_agli_estremi=uguale))
            if not uguale:
                fuori.append(dict(seme=s, parte=p))
        esatta = np.mean(per_parte, axis=0)
        regola = np.array([x["auc_media"] for x in rs["curva"]])
        scarto = float(np.abs(esatta - regola).max())
        resto = [x["auc_media"] for x in rs["curva"] if x["alfa"] not in rs["alfa_a_pari_merito"]]
        divisioni.append(dict(seme=s, alfa=rs["alfa"], pari_merito=rs["alfa_a_pari_merito"],
                              centro_come_estremi=rs["centro_come_estremi"], massimo=rs["massimo"],
                              distacco=rs["massimo"] - max(resto) if resto else None,
                              scarto_dalla_curva_esatta=scarto, curva_esatta=scarto <= T.TOLLERANZA, parti=parti_s))
    stesso_alfa = all(x["alfa"] == alfa for x in divisioni)
    stesso_tratto = all(x["pari_merito"] == tratto for x in divisioni)
    curve = sum(x["curva_esatta"] for x in divisioni)
    parti_tot = sum(len(x["parti"]) for x in divisioni)
    scrivi(f"alfa_controlli_n{n}.json", dict(
        n=n, alfa=alfa, tratto=[lo, hi], semi_parti=list(SEMI_PARTI), stesso_alfa=stesso_alfa,
        stesso_tratto=stesso_tratto, curve_esatte=curve, divisioni_totali=len(divisioni), parti=parti_tot,
        parti_con_punto_medio_uguale=parti_tot - len(fuori), fuori=fuori, divisioni=divisioni,
        secondi=time.time() - t0))
    print(f"n = {n}: alfa {alfa} (tratto {lo}-{hi}); con le {len(divisioni)} divisioni alfa uguale {stesso_alfa}, "
          f"tratto uguale {stesso_tratto}; curva della regola = curva esatta in {curve}/{len(divisioni)}; punto "
          f"medio = estremi in {parti_tot - len(fuori)}/{parti_tot} parti; {time.time() - t0:.0f} s", flush=True)
    for x in divisioni:
        dist = "-" if x["distacco"] is None else f"{x['distacco']:+.4f}"
        print(f"  seme {x['seme']}: alfa {x['alfa']}, pari merito {x['pari_merito']}, massimo {x['massimo']:.4f}, "
              f"distacco {dist}, scarto dalla curva esatta {x['scarto_dalla_curva_esatta']:.1e}", flush=True)
    if fuori or curve < len(divisioni) or not (stesso_alfa and stesso_tratto):
        print("ATTENZIONE: un controllo di alfa non e' superato (dettagli nel file)", flush=True)


# ------------------------------------------------------------------ istanze

def fase_istanze(n):
    t0 = time.time()
    desc = descrizione()
    variabili = leggi(f"lasso_n{n}.json")["variabili"]
    alfa = leggi(f"alfa_n{n}.json")["alfa"]
    conf = dict(dataset="sviluppo", colonna_esito=desc["colonna_esito"], colonna_gruppo=desc["colonna_gruppo"],
                n=n, k=K, alfa=alfa, ampiezza=0, replica=0, errori="nessuno", ripetizione=0)
    Q = RL.servizio_qubo()

    def chiedi(ampiezza, replica):
        r = Q.costruisci_matrice(Q.Richiesta(dataset=conf["dataset"], colonna_esito=conf["colonna_esito"],
                                             variabili=variabili, k=K, alfa=alfa, ampiezza=ampiezza,
                                             replica=replica)).model_dump()
        r.pop("secondi")
        return r

    rif = chiedi(0, 0)
    configurazioni = [dict(nome="C2", ampiezza=0, replica=0, qubo=rif)]
    usate = {tuple(rif["permutazione"])}
    for a in AMPIEZZE:                   # le prime tre permutazioni di ogni ampiezza diverse da tutte le precedenti
        r, prese = 0, 0
        while prese < REPLICHE:
            q = chiedi(a, r)
            if tuple(q["permutazione"]) not in usate:
                usate.add(tuple(q["permutazione"]))
                configurazioni.append(dict(nome=f"{a}% rep.{r}", ampiezza=a, replica=r, qubo=q))
                prese += 1
            r += 1
            if r > 99:
                sys.exit(f"permutazioni diverse insufficienti per l'ampiezza {a}%")
    lam0 = rif["peso_vincolo"]
    atteso = 1.5 * max((1 - alfa) / K, 2 * alfa / K)
    ottimi = set()
    for cf in configurazioni:
        q = cf["qubo"]
        interi, dv, qb = X.gruppi_validi(np.array(q["matrice"]), q["costante"], n)
        j = int(np.argmin(dv))
        ottimi.add(frozenset(q["variabili_per_qubit"][i] for i in qb[j]))
        cf["energia_ottimo"] = float(dv[j])
        cf["gruppi_validi"] = len(interi)
    if abs(lam0 - atteso) > 1e-12 or len(ottimi) != 1:
        sys.exit(f"controllo non superato: lambda0 {lam0} (atteso {atteso}), ottimi diversi {len(ottimi)}")
    ottimo = sorted(next(iter(ottimi)))
    scrivi(f"istanze_n{n}.json", dict(n=n, alfa=alfa, conf=conf, variabili=variabili, ottimo=ottimo,
                                      configurazioni=configurazioni))
    et = desc["etichette"]
    print(f"n = {n}: alfa {alfa}, lambda0 {lam0:.6f}; {len(configurazioni)} configurazioni "
          f"({', '.join(c['nome'] for c in configurazioni[1:])}); S* uguale in tutte; "
          f"S* = {[et.get(v, v) for v in ottimo]}; {time.time() - t0:.0f} s", flush=True)


# ------------------------------------------------------------------ risolutori classici (punto 16)
# Come reports/revisione_20261124/confronto_classico.py, che non si puo' importare (fa i conti all'importazione).

def energia_gruppo(Q, c, S):
    S = list(S)
    return float(Q[np.ix_(S, S)].sum() + c)        # Q triangolare superiore


def ricottura_qubo(Q, c, n, seme, passi, t0=0.02, t1=1e-5):
    rng = np.random.default_rng(seme)
    S = list(rng.choice(n, K, replace=False))
    e = energia_gruppo(Q, c, S)
    migliore = e
    for t in t0 * (t1 / t0) ** (np.arange(passi) / passi):
        fuori = [i for i in range(n) if i not in S]
        T = S.copy()
        T[rng.integers(K)] = fuori[rng.integers(len(fuori))]
        et = energia_gruppo(Q, c, T)
        if et < e or rng.random() < np.exp((e - et) / t):
            S, e = T, et
            migliore = min(migliore, e)
    return migliore


def greedy_qubo(Q, c, n, seme):
    rng = np.random.default_rng(seme)
    S = list(rng.choice(n, K, replace=False))
    e = energia_gruppo(Q, c, S)
    while True:
        meglio = (e, None)
        for a in range(K):
            for x in range(n):
                if x not in S:
                    T = S.copy()
                    T[a] = x
                    et = energia_gruppo(Q, c, T)
                    if et < meglio[0] - 1e-15:
                        meglio = (et, T)
        if meglio[1] is None:
            return e
        e, S = meglio


def fase_classico(n):
    """Greedy per scambi e ricottura simulata sullo stesso QUBO della campagna (matrice di riferimento), con
    l'enumerazione di tutti i gruppi come riferimento esatto e per il tempo."""
    ist = leggi(f"istanze_n{n}.json")
    cf = ist["configurazioni"][0]
    q = cf["qubo"]
    Q, c = np.array(q["matrice"]), q["costante"]
    t = time.perf_counter()
    gruppi = list(itertools.combinations(range(n), K))
    en = [energia_gruppo(Q, c, g) for g in gruppi]
    t_enum = time.perf_counter() - t
    e_ott = min(en)
    migliore = sorted(q["variabili_per_qubit"][i] for i in gruppi[int(np.argmin(en))])
    if abs(e_ott - cf["energia_ottimo"]) > 1e-9 or migliore != ist["ottimo"]:
        sys.exit("controllo non superato: l'enumerazione non ridà l'ottimo delle istanze")
    intervallo = max(en) - e_ott

    def misura(risolvi):
        t = time.perf_counter()
        v = np.array([risolvi(s) for s in range(PARTENZE)]) - e_ott
        return dict(ottimo_trovato=float(np.mean(np.abs(v) < 1e-12)), distacco_medio=float(v.mean()),
                    distacco_massimo=float(v.max()), millisecondi=1000 * (time.perf_counter() - t) / PARTENZE)

    passi = 20 * K * (n - K)
    r = dict(n=n, k=K, partenze=PARTENZE, gruppi=len(gruppi), enumerazione_ms=1000 * t_enum, energia_ottimo=e_ott,
             intervallo_energie=intervallo, greedy=misura(lambda s: greedy_qubo(Q, c, n, s)),
             ricottura=dict(passi=passi, **misura(lambda s: ricottura_qubo(Q, c, n, s, passi))))
    scrivi(f"classico_n{n}.json", r)
    g, a = r["greedy"], r["ricottura"]
    print(f"n = {n}: enumerazione dei {len(gruppi)} gruppi {r['enumerazione_ms']:.2f} ms | greedy: ottimo nel "
          f"{100 * g['ottimo_trovato']:.0f}% delle {PARTENZE} partenze, {g['millisecondi']:.2f} ms | ricottura "
          f"({passi} passi): ottimo nel {100 * a['ottimo_trovato']:.0f}%, {a['millisecondi']:.2f} ms", flush=True)


# ------------------------------------------------------------------ strati e peso

def fase_angoli(n):
    t0 = time.time()
    C.fase_angoli(n, p_fisso=RL.STRATI_MASSIMI)          # scrive strati_n{n}.json con gli angoli fino a 6 strati
    (QUI / f"strati_n{n}.json").rename(QUI / f"angoli_n{n}.json")
    righe = leggi(f"angoli_n{n}.json")
    pb = C.Problema(n, con_angoli=False)
    fez = fez_servizio()
    a = np.array(next(r["angoli"] for r in righe if r["p"] == 1 and r["d"] == 0))
    tq, _, cz = fez.tradotto(pb.logico(pb.conf[0], 0, a))
    attivi = {tq.find_bit(q).index for ins in tq.data for q in ins.qubits}
    scrivi(f"disposizione_n{n}.json", dict(qubit_fisici=list(fez.disposizione), attivi=len(attivi)))
    print(f"n = {n}: {len(righe)} coppie di angoli; disposizione sul chip dal primo circuito {list(fez.disposizione)}, "
          f"qubit attivi {len(attivi)}; {time.time() - t0:.0f} s", flush=True)


def fase_strati(n, parte, parti):
    t0 = time.time()
    pb = C.Problema(n, con_angoli=False)
    c2 = pb.conf[0]
    fez = fez_servizio(leggi(f"disposizione_n{n}.json")["qubit_fisici"])
    RL.fili(fez.sim)
    passi = []
    for i, x in enumerate(leggi(f"angoli_n{n}.json")):
        if i % parti != parte or x["p"] not in STRATI_PROVATI[n]:
            continue
        t = time.time()
        p, d, a = x["p"], x["d"], np.array(x["angoli"])
        crit_id, _, _ = C.energia_attesa(pb.ideale(d, a), c2["interi"], c2["dv"], pb.alfa, X.SEME + 1)
        pr, cz = fez.prob(pb.logico(c2, d, a))
        pr = C.pulisci(pr)
        crit, dev, vuote = C.energia_attesa(pr, c2["interi"], c2["dv"], pb.alfa, X.SEME + 1)
        it = c2["interi"]
        cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, it]
        r = C.indicatori(pr[it], pr[it].sum(), cont, c2["j"], c2["nomi"], c2["dv"])
        passi.append(dict(n=n, alfa=pb.alfa, p=p, d=d, lam=pb.lam(d), cz=cz, energia_ideale=x["energia_ideale"],
                          criterio_ideale=crit_id, criterio=crit, deviazione=dev, esecuzioni_senza_valide=vuote,
                          ricerca=x["ricerca"], angoli=x["angoli"], qubit_fisici=list(fez.disposizione),
                          secondi=time.time() - t, **r))
        print(f"p {p} d {d}: lam {pb.lam(d):.5f} CZ {cz} criterio {crit:.5f} A1 {r['A1']:.3f} posto {r['posto']} "
              f"A3 {100 * r['A3']:.1f}% {time.time() - t:.0f} s", flush=True)
        scrivi(f"strati_n{n}_parte{parte}.json", passi)
    print(f"parte {parte}/{parti} finita in {time.time() - t0:.0f} s", flush=True)


def fase_strati_unisci(n, parti):
    """Come campagne_20261113.fase_strati_unisci, con gli strati provati di questa dimensione: criterio minimo, a
    parita' meno strati, poi peso maggiore."""
    passi = []
    for i in range(parti):
        passi += leggi(f"strati_n{n}_parte{i}.json")
    if len(passi) != len(STRATI_PROVATI[n]) * (RL.DIMEZZAMENTI + 1):
        sys.exit(f"strati incompleti: {len(passi)}")
    passi.sort(key=lambda x: (x["p"], x["d"]))
    s = min(passi, key=lambda x: x["criterio"])   # in ordine di p e poi di d: a parita' meno strati, poi peso maggiore
    for x in passi:
        x["scelto"] = x is s
        x["strati_provati"] = list(STRATI_PROVATI[n])
    scrivi(f"strati_n{n}.json", passi)
    print(f"n = {n}: strati provati {list(STRATI_PROVATI[n])}; scelti p = {s['p']}, lam = {s['lam']:.5f} (criterio "
          f"{s['criterio']:.5f}); A3 {100 * s['A3']:.1f}% (stretta {100 * s['A3_stretto']:.1f}%), posto di S* "
          f"{s['posto']}", flush=True)
    for p in STRATI_PROVATI[n]:
        b = min((x for x in passi if x["p"] == p), key=lambda x: x["criterio"])
        print(f"  p = {p}: miglior lam {b['lam']:.5f}, criterio {b['criterio']:.5f}, CZ {b['cz']}, A3 "
              f"{100 * b['A3']:.1f}% (stretta {100 * b['A3_stretto']:.1f}%)", flush=True)


# ------------------------------------------------------------------ C1, C2, C3

def fase_c1(n):
    """Come campagne_20261113.fase_c1 (C1 senza errori, peso scelto con il criterio sul circuito ideale), con i nomi
    degli indicatori del capitolo 4 nella stampa."""
    t0 = time.time()
    pb = C.Problema(n)
    c2 = pb.conf[0]
    _, r = pb.scegli(c2, lambda d: pb.ideale(d, pb.angoli[d]))
    scrivi(f"c1_n{n}.json", dict(c1=dict(n=n, p=pb.p, alfa=pb.alfa, campagna="C1", permutazione="riferimento",
                                         variabili_per_qubit=c2["variabili_per_qubit"], secondi=time.time() - t0,
                                         **r)))
    print(f"n = {n}, p = {pb.p}: C1 lam {r['lam']:.5f} A1 {r['A1']:.3f} A2 {100 * r['p_ottimo']:.3f}% "
          f"P(S*) {100 * r['A1'] * r['p_ottimo']:.4f}% posto {r['posto']} A3 {100 * r['A3']:.1f}% "
          f"(stretta {100 * r['A3_stretto']:.1f}%) gruppi {r['gruppi_scelti']}; {time.time() - t0:.0f} s", flush=True)


def fase_c2(n, parte, parti):
    """C2, una parte del lavoro: i 9 pesi (e il controllo del modello) divisi fra i processi. Per ogni peso la
    simulazione con lo schema e il criterio (seme SEME+1), come Problema.scegli delle campagne; la scelta e gli
    indicatori in c2_unisci. Il risultato e' identico a quello di un solo processo che prova i pesi in fila."""
    t0 = time.time()
    pb = C.Problema(n)
    c2 = pb.conf[0]
    lavori = ["controllo"] + list(range(RL.DIMEZZAMENTI + 1))
    righe, sch = [], None
    for i, cosa in enumerate(lavori):
        if i % parti != parte:
            continue
        t = time.time()
        if cosa == "controllo":            # il modello con lo schema tutto a 0 deve ridare numpy
            zero = Schema((0,) * n, mediane())
            RL.fili(zero.sim)
            pulito, ncz = zero.prob(pb.logico(c2, 0, pb.angoli[0]))
            scarto = float(np.abs(pulito - pb.ideale(0, pb.angoli[0])).max())
            h, J = ising(c2["Q"])
            massimo_cz = 2 * pb.p * int(np.count_nonzero(np.triu(J, 1)))
            righe.append(dict(controllo=True, scarto=scarto, cz=int(ncz), massimo_cz=massimo_cz,
                              ok=bool(scarto <= 1e-8 and ncz <= massimo_cz), secondi=time.time() - t))
            print(f"controllo: schema tutto a 0 contro numpy, scarto {scarto:.1e}; CZ {ncz} (al massimo "
                  f"{massimo_cz}); {time.time() - t:.0f} s", flush=True)
        else:
            if sch is None:
                sch = Schema(schema(n), mediane())
                RL.fili(sch.sim)
            pr = C.pulisci(sch.prob(pb.logico(c2, cosa, pb.angoli[cosa]))[0])
            crit, _, vuote = C.energia_attesa(pr, c2["interi"], c2["dv"], pb.alfa, X.SEME + 1)
            righe.append(dict(d=cosa, criterio=crit, vuote=vuote, prob=pr.tolist(), secondi=time.time() - t))
            print(f"d {cosa}: lam {pb.lam(cosa):.5f} criterio {crit:.5f}; {time.time() - t:.0f} s", flush=True)
        scrivi(f"c2_n{n}_parte{parte}.json", righe)
    print(f"parte {parte}/{parti} finita in {time.time() - t0:.0f} s", flush=True)


def fase_c2_unisci(n, parti):
    """La scelta del peso di C2 dalle parti: criterio minimo, a parita' il peso maggiore (d minore), come
    Problema.scegli; poi gli indicatori al peso scelto (seme SEME)."""
    pb = C.Problema(n)
    c2 = pb.conf[0]
    righe = [x for i in range(parti) for x in leggi(f"c2_n{n}_parte{i}.json")]
    controlli = [x for x in righe if x.get("controllo")]
    passi = {x["d"]: x for x in righe if not x.get("controllo")}
    if len(controlli) != 1 or sorted(passi) != list(range(RL.DIMEZZAMENTI + 1)):
        sys.exit(f"parti di C2 incomplete: controlli {len(controlli)}, pesi {sorted(passi)}")
    if not controlli[0]["ok"]:
        sys.exit(f"controllo del modello non superato: {controlli[0]}")
    d_s = min(sorted(passi), key=lambda d: passi[d]["criterio"])
    pr = np.array(passi[d_s]["prob"])
    it = c2["interi"]
    cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, it]
    r = dict(lam=pb.lam(d_s), d=d_s, criterio=passi[d_s]["criterio"], esecuzioni_senza_valide=passi[d_s]["vuote"],
             criteri={str(pb.lam(d)): passi[d]["criterio"] for d in sorted(passi)},
             **C.indicatori(pr[it], pr[it].sum(), cont, c2["j"], c2["nomi"], c2["dv"]))
    scrivi(f"errori_n{n}_c2.json", [dict(indice=0, n=n, p=pb.p, alfa=pb.alfa, schema=list(schema(n)), campagna="C2",
                                         permutazione=c2["nome"], variabili_per_qubit=c2["variabili_per_qubit"],
                                         lambda_bloccato=False, valide={str(d_s): (pr[it] / pr[it].sum()).tolist()},
                                         controllo_modello=controlli[0],
                                         secondi=sum(x["secondi"] for x in righe), **r)])
    print(f"n = {n}, p = {pb.p}: C2 lam {r['lam']:.5f} A1 {r['A1']:.3f} A2 {100 * r['p_ottimo']:.3f}% P(S*) "
          f"{100 * r['A1'] * r['p_ottimo']:.4f}% posto {r['posto']} A3 {100 * r['A3']:.1f}%", flush=True)


def fase_c3(n, parte, parti):
    """Le 9 permutazioni allo stesso peso di C2."""
    t0 = time.time()
    pb = C.Problema(n)
    d2 = leggi(f"errori_n{n}_c2.json")[0]["d"]
    sch = Schema(schema(n), mediane())
    RL.fili(sch.sim)
    righe = []
    for i, cf in enumerate(pb.conf):
        if i == 0 or (i - 1) % parti != parte:
            continue
        t = time.time()
        it = cf["interi"]
        pr = C.pulisci(sch.prob(pb.logico(cf, d2, pb.angoli[d2]))[0])
        crit, _, vuote = C.energia_attesa(pr, it, cf["dv"], pb.alfa, X.SEME + 1)
        cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, it]
        r = dict(lam=pb.lam(d2), d=d2, criterio=crit, esecuzioni_senza_valide=vuote,
                 **C.indicatori(pr[it], pr[it].sum(), cont, cf["j"], cf["nomi"], cf["dv"]))
        righe.append(dict(indice=i, n=n, p=pb.p, alfa=pb.alfa, schema=list(schema(n)), campagna="C3",
                          permutazione=cf["nome"], variabili_per_qubit=cf["variabili_per_qubit"], lambda_bloccato=True,
                          valide={str(d2): (pr[it] / pr[it].sum()).tolist()}, secondi=time.time() - t, **r))
        scrivi(f"errori_n{n}_parte{parte}.json", righe)
        print(f"  {cf['nome']:>11}: A1 {r['A1']:.3f} A2 {100 * r['p_ottimo']:6.3f}% posto {r['posto']:3d} "
              f"A3 {100 * r['A3']:5.1f}% {time.time() - t:4.0f} s", flush=True)
    print(f"parte {parte}/{parti} finita in {time.time() - t0:.0f} s", flush=True)


def fase_errori_unisci(n, parti):
    """Come campagne_20261113.fase_errori_unisci: distanze V fra ogni permutazione e C2, al peso di C2."""
    pb = C.Problema(n, con_angoli=False)
    righe = leggi(f"errori_n{n}_c2.json")
    for i in range(parti):
        righe += leggi(f"errori_n{n}_parte{i}.json")
    righe.sort(key=lambda x: x["indice"])
    if [x["indice"] for x in righe] != list(range(len(pb.conf))):
        sys.exit("configurazioni mancanti")
    d_r = righe[0]["d"]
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
          f"{100 * c3.max():.1f}%)", flush=True)


# ------------------------------------------------------------------ C4

def fase_c4(n, cz):
    """C4 come nella tesi: solo la disposizione originale (C2), con l'errore della CZ a una intensita' e tutti gli
    errori scalati; strati, angoli e peso di C2 (bloccati). Le permutazioni non servono a C4."""
    t0 = time.time()
    pb = C.Problema(n)
    d = leggi(f"errori_n{n}_c2.json")[0]["d"]
    mm, f = scalate(mediane(), cz)
    modello, ok = controllo_modello(mm)
    print(f"n = {n}, p = {pb.p}, lam di C2 {pb.lam(d):.5f} (bloccato), candidati {C.CANDIDATI}; CZ {100 * cz:.2f}% "
          f"(fattore {f:.3f}); errori medi del modello {modello}: {'ok' if ok else 'NON ok'}", flush=True)
    if not ok:
        sys.exit("controllo del modello non superato")
    sch = Schema(schema(n), mm)
    RL.fili(sch.sim)
    cf = pb.conf[0]
    pr = C.pulisci(sch.prob(pb.logico(cf, d, pb.angoli[d]))[0])
    it = cf["interi"]
    cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, it]
    r = C.indicatori(pr[it], pr[it].sum(), cont, cf["j"], cf["nomi"], cf["dv"])
    scrivi(f"c4_n{n}_cz{1000 * cz:.0f}.json", [dict(n=n, indice=0, campagna="C4", permutazione=cf["nome"], p=pb.p,
                                                   d=d, lam=pb.lam(d), schema=list(schema(n)), intensita_cz=cz,
                                                   fattore=f, secondi=time.time() - t0, **r)])
    print(f"n = {n}, CZ {100 * cz:.2f}%: A1 {r['A1']:.3f} A2 {100 * r['p_ottimo']:.3f}% posto {r['posto']} "
          f"A3 {100 * r['A3']:.1f}%; finita in {time.time() - t0:.0f} s", flush=True)


def fase_c4_controllo(n):
    """Con gli errori mediani di ibm_fez (fattore 1) lo stesso codice deve ridare C2."""
    pb = C.Problema(n)
    m = leggi(f"errori_n{n}_c2.json")[0]
    sch = Schema(schema(n), mediane())
    RL.fili(sch.sim)
    cf = pb.conf[0]
    pr = C.pulisci(sch.prob(pb.logico(cf, m["d"], pb.angoli[m["d"]]))[0])
    it = cf["interi"]
    cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, it]
    r = C.indicatori(pr[it], pr[it].sum(), cont, cf["j"], cf["nomi"], cf["dv"])
    scarti = {k: abs(r[k] - m[k]) for k in ("A1", "p_ottimo", "A3")}
    print(f"controllo n = {n}: C2 rifatto con il codice di C4, scarti {scarti}", flush=True)
    if max(scarti.values()) > 1e-9:
        sys.exit("controllo non superato")


# ------------------------------------------------------------------ AUC, riferimenti, riassunto

def valutazione_locale():
    """Il codice del servizio di valutazione (servizi/valutazione/app.py) chiamato in locale, solo /valuta (mai
    /test). Come campagne_20261113.valutazione_locale, ma il modulo si registra fra quelli caricati: il modello della
    richiesta rimanda a un altro modello (Restituito) e pydantic lo risolve solo cosi'."""
    import os as _os
    _os.environ["CARTELLA_DATI"] = str(DATI)
    V = modulo("servizio_valutazione", RADICE / "servizi/valutazione/app.py", RADICE / "servizi/valutazione")
    V.Richiesta.model_rebuild()

    def chiama(url, percorso, dati):
        if percorso != "/valuta":
            raise ValueError("solo /valuta sullo sviluppo, mai /test")
        return V.valuta_esecuzione(V.Richiesta(**dati))
    X.chiama = chiama


def completa(x, energia, ottimo):
    """Punti 13 e 23: P(S*) = A1 x A2; successi su B ripetizioni con l'intervallo di Wilson di A3; distacco medio di
    energia fra il gruppo restituito e S* (sulle ripetizioni con almeno una misura valida), anche in quota
    dell'intervallo fra S* e il peggiore gruppo valido. L'energia di un gruppo non dipende dalla permutazione."""
    e_ott = energia[ottimo]
    intervallo = max(energia.values()) - e_ott
    b = sum(x["scelte"].values())
    restituiti = [(frozenset(g.split("|")), v) for g, v in x["scelte"].items() if g != "-"]
    s = sum(v for g, v in restituiti if g == ottimo)
    if b != X.B or s != round(x["A3"] * b):
        sys.exit(f"controllo non superato: ripetizioni {b}, successi {s}, A3 {x['A3']}")
    valide = sum(v for _, v in restituiti)
    dist = sum(v * (energia[g] - e_ott) for g, v in restituiti) / valide if valide else None
    x.update(P_ottimo=x["A1"] * x["p_ottimo"], ripetizioni=b, successi=s, wilson_A3=list(wilson(s, b)),
             distacco_medio=dist, distacco_relativo=None if dist is None else dist / intervallo)


def fase_auc(n):
    t0 = time.time()
    valutazione_locale()
    pb = C.Problema(n)
    c2 = pb.conf[0]
    energia = {frozenset(g): float(e) for g, e in zip(c2["nomi"], c2["dv"])}
    ottimo = frozenset(c2["nomi"][c2["j"]])
    # primo tempo: C2 da solo; secondo tempo: C2 e C3 insieme in errori_n{n}.json, piu' C4
    errori = f"errori_n{n}.json" if (QUI / f"errori_n{n}.json").exists() else f"errori_n{n}_c2.json"
    nomi = [f"strati_n{n}.json", f"c1_n{n}.json", errori] + [f"c4_n{n}_cz{1000 * cz:.0f}.json" for cz in INTENSITA]
    for nome in nomi:
        if not (QUI / nome).exists():
            print(f"  {nome} non ancora calcolato (secondo tempo)", flush=True)
            continue
        dati = leggi(nome)
        righe = dati if isinstance(dati, list) else [dati["c1"]]
        for x in righe:
            if "scelte" in x:
                x["auc_attesa"] = C.auc_attesa(x, pb.val)
                completa(x, energia, ottimo)
        scrivi(nome, dati)
    print(f"n = {n}: AUC per {len(pb.val.cache)} gruppi in {time.time() - t0:.0f} s; AUC di S* "
          f"{pb.val.auc(c2['nomi'][c2['j']]):.4f}", flush=True)


def fase_riferimenti(n):
    valutazione_locale()
    ist = leggi(f"istanze_n{n}.json")
    c = ist["conf"]
    v = X.chiama(X.VALUTAZIONE, "/valuta", dict(dataset=c["dataset"], colonna_esito=c["colonna_esito"],
                                                 colonna_gruppo=c["colonna_gruppo"], variabili=ist["variabili"], k=K,
                                                 ottimo=ist["ottimo"], selezione=ist["ottimo"]))
    v = v.model_dump() if hasattr(v, "model_dump") else v
    a3_caso, a3_caso_stretto, G = C.caso(n)
    scrivi(f"riferimenti_n{n}.json", dict(valuta=v, caso=dict(A3=a3_caso, A3_stretto=a3_caso_stretto, gruppi_validi=G,
                                                               candidati=C.CANDIDATI, teorico=C.CANDIDATI / G)))
    print(f"n = {n}: riferimento del caso con {C.CANDIDATI} candidati su {G} gruppi: A3 {100 * a3_caso:.2f}% "
          f"(teorico {100 * C.CANDIDATI / G:.2f}%)", flush=True)


def kpi(x):
    """Gli indicatori di un risultato con i nomi del capitolo 4."""
    t = (f"A1 {x['A1']:.3f}, A2 {100 * x['p_ottimo']:.3f}%, P(S*) = A1 x A2 {100 * x['A1'] * x['p_ottimo']:.4f}%, "
         f"posto {x['posto']}, A3 {100 * x['A3']:.1f}%")
    if "successi" in x:
        lo, hi = x["wilson_A3"]
        t += f" ({x['successi']}/{x['ripetizioni']}, Wilson al 95% {100 * lo:.1f}-{100 * hi:.1f}%)"
    if x.get("distacco_medio") is not None:
        t += f", distacco medio da S* {x['distacco_medio']:.3e} ({100 * x['distacco_relativo']:.2f}% dell'intervallo)"
    if x.get("senza_valide"):
        t += f", ripetizioni senza misure valide {x['senza_valide']}"
    if "auc_attesa" in x:
        t += f", AUC attesa {x['auc_attesa']:.4f}"
    return t


def costi(n):
    """Punto 28: tempo e picco di memoria per fase, dall'ultima esecuzione riuscita di ogni processo."""
    f = QUI / "log" / f"n{n}" / "costi.tsv"
    if not f.exists():
        return []
    t = pd.read_csv(f, sep="\t", names=COSTI, dtype={"cz": str, "fili": str})
    t = t[t.esito == "ok"]
    # a 12 variabili le coppie con 1 strato e con 5 e 6 strati sono state calcolate a parte, in processi che si
    # completano fra loro: fanno parte della fase strati
    a_parte = t[t.fase.isin(("strati_p1", "strati_p56_12qubit"))].assign(fase="strati")
    t = pd.concat([t[~t.fase.isin(("strati_p1", "strati_p56_12qubit"))].drop_duplicates(["fase", "parte", "cz"],
                                                                                         keep="last"), a_parte])
    righe = [f"costi (log/n{n}/costi.tsv; {int(t.processori.max())} processori; la somma conta i processi in parallelo "
             f"uno dopo l'altro, il tempo reale della catena e' nell'uscita di regia.sh):"]
    for fase in FASI:
        g = t[t.fase == fase]
        if len(g):
            righe.append(f"  {fase:<15} {len(g):>2} processi, somma {g.secondi.sum():7.0f} s, il piu' lungo "
                         f"{g.secondi.max():6.0f} s, picco di memoria {max(g.picco_MB.max(), g.picco_figli_MB.max()):6.0f} MB")
    def misura(b):
        return f"{b / 2 ** 20:.1f} MB" if b >= 2 ** 20 else f"{b / 2 ** 10:.1f} kB"

    righe.append(f"  memoria teorica a {n} qubit (complessi da 16 byte): vettore di stato {misura(16 * 2 ** n)}, "
                 f"matrice densita' {misura(16 * 4 ** n)}")
    return righe


def fase_riassunto(n):
    et = descrizione()["etichette"]
    nome = lambda v: et.get(v, v)  # noqa: E731
    righe = []
    w = righe.append
    la, ist = leggi(f"lasso_n{n}.json"), leggi(f"istanze_n{n}.json")
    w(f"n = {n}, k = {K}, candidati della regola {candidati(n)}; {la['colonne_candidate']} colonne candidate, "
      f"{la['righe']:,} permanenze di sviluppo")
    w(f"LASSO: C = {la['penalita_C']:.4e}, esatto {la['esatto']}, {la['passi_bisezione']} passi; variabili: " +
      "; ".join(f"{nome(v)} ({p:+.4f})" for v, p in zip(la["variabili"], la["pesi"])))
    w(f"alfa = {ist['alfa']}; S* = {[nome(v) for v in ist['ottimo']]}")
    if (QUI / f"alfa_controlli_n{n}.json").exists():
        ac = leggi(f"alfa_controlli_n{n}.json")
        w(f"controlli di alfa: tratto {ac['tratto'][0]}-{ac['tratto'][1]}; con {ac['divisioni_totali']} divisioni dei "
          f"pazienti alfa uguale {ac['stesso_alfa']}, tratto uguale {ac['stesso_tratto']}; curva della regola = curva "
          f"dell'ottimo esatto in {ac['curve_esatte']}/{ac['divisioni_totali']}; punto medio = estremi in "
          f"{ac['parti_con_punto_medio_uguale']}/{ac['parti']} parti; distacco dal gradino successivo " +
          ", ".join("-" if x["distacco"] is None else f"{x['distacco']:+.4f}" for x in ac["divisioni"]))
    w("permutazioni (variabili spostate): " + ", ".join(
        f"{c['nome']} ({sum(int(q != i) for i, q in enumerate(c['qubo']['permutazione']))})"
        for c in ist["configurazioni"][1:]))
    if (QUI / f"classico_n{n}.json").exists():
        cl = leggi(f"classico_n{n}.json")
        g, a = cl["greedy"], cl["ricottura"]
        w(f"risolutori classici: enumerazione dei {cl['gruppi']} gruppi {cl['enumerazione_ms']:.2f} ms; greedy ottimo "
          f"nel {100 * g['ottimo_trovato']:.0f}% di {cl['partenze']} partenze ({g['millisecondi']:.2f} ms); ricottura "
          f"ottimo nel {100 * a['ottimo_trovato']:.0f}% ({a['millisecondi']:.2f} ms, {a['passi']} passi)")
    if (QUI / f"strati_n{n}.json").exists():
        st = leggi(f"strati_n{n}.json")
        s = next(x for x in st if x.get("scelto"))
        w(f"strati e peso (strati provati {s.get('strati_provati', list(range(1, 7)))}): p = {s['p']}, "
          f"lambda = {s['lam']:.5f} (d = {s['d']}), criterio {s['criterio']:.5f}, "
          f"CZ {s['cz']}; sul modello completo (stessa simulazione della scelta): {kpi(s)}")
    if (QUI / f"c1_n{n}.json").exists():
        c1 = leggi(f"c1_n{n}.json")["c1"]
        w(f"C1: lambda {c1['lam']:.5f}, {kpi(c1)}")
    if (QUI / f"errori_n{n}.json").exists():              # secondo tempo: C2 e C3
        er = leggi(f"errori_n{n}.json")
    elif (QUI / f"errori_n{n}_c2.json").exists():         # primo tempo: solo C2
        er = leggi(f"errori_n{n}_c2.json")
    else:
        er = []
    if er:
        w(f"C2: lambda {er[0]['lam']:.5f}, {kpi(er[0])}")
    if len(er) > 1:
        a3 = np.array([x["A3"] for x in er[1:]])
        w(f"C3: A3 medio {100 * a3.mean():.1f}% (da {100 * a3.min():.1f} a {100 * a3.max():.1f}%); " +
          ", ".join(f"{x['permutazione']} {100 * x['A3']:.1f}%" for x in er[1:]))
    for cz in INTENSITA:
        f = QUI / f"c4_n{n}_cz{1000 * cz:.0f}.json"
        if f.exists():
            w(f"C4 CZ {100 * cz:.1f}%: {kpi(json.loads(f.read_text())[0])}")
    if (QUI / f"riferimenti_n{n}.json").exists():
        rf = leggi(f"riferimenti_n{n}.json")
        w(f"caso: A3 {100 * rf['caso']['A3']:.2f}% (teorico {100 * rf['caso']['teorico']:.2f}%)")
        w("valuta: " + json.dumps(rf["valuta"], ensure_ascii=False)[:1500])
    righe += costi(n)
    (QUI / f"riassunto_n{n}.txt").write_text("\n".join(righe) + "\n")
    print("\n".join(righe), flush=True)


# ------------------------------------------------------------------ registro

REGISTRO = RADICE / "data/esecuzioni_storetime"      # la cartella del registro del portale (docker-compose.yml)


def quando_fase(n, *fasi):
    """Data e ora in cui e' finita l'ultima esecuzione riuscita di una delle fasi (log/n<n>/costi.tsv, ora locale
    del calcolatore), nell'ora di Roma come le esecuzioni del portale."""
    from zoneinfo import ZoneInfo
    t = pd.read_csv(QUI / "log" / f"n{n}" / "costi.tsv", sep="\t", names=COSTI, dtype={"cz": str, "fili": str})
    t = t[(t.esito == "ok") & t.fase.isin(fasi)].sort_values("quando")
    locale = datetime.strptime(t.quando.iloc[-1], "%Y-%m-%d %H:%M:%S").astimezone()
    return locale.astimezone(ZoneInfo("Europe/Rome")).isoformat(timespec="seconds")


def risultati(x, q1):
    """I risultati di un'esecuzione con i nomi del portale: A2 = probabilita' di S* fra le misure valide, R1 = AUC
    attesa dei gruppi restituiti, Q1 = AUC di S*; selezioni = gruppi restituiti nelle B ripetizioni."""
    return dict(peso=x["lam"], d=x["d"], A1=x["A1"], A2=x["p_ottimo"], A3=x["A3"], posto_ottimo=x["posto"],
                P_ottimo=x["P_ottimo"], successi=x["successi"], ripetizioni=x["ripetizioni"], wilson_A3=x["wilson_A3"],
                distacco_medio=x["distacco_medio"], distacco_relativo=x["distacco_relativo"],
                senza_valide=x["senza_valide"], R1=x["auc_attesa"], Q1=q1,
                selezioni=[dict(variabili=g.split("|"), volte=v) for g, v in x["scelte"].items() if g != "-"])


def fase_registro(n):
    """Le esecuzioni del capitolo 6 nel registro del portale, dai file dei risultati di questa cartella: la taratura
    del problema in tarature.jsonl (alfa, strati e peso del modello completo, le 54 coppie, la disposizione) e C1,
    C2, le 9 permutazioni di C3 e le 5 intensita' di C4 in registro.jsonl, con la configurazione nella forma del
    portale, i semi, i tempi e i risultati. Le righe hanno origine 'regia' e un id fisso; una riga gia' scritta non
    si tocca. Il portale le mostra, ma non le riusa come riferimento: non contengono le misure."""
    la, ist, al = leggi(f"lasso_n{n}.json"), leggi(f"istanze_n{n}.json"), leggi(f"alfa_n{n}.json")
    st, disp = leggi(f"strati_n{n}.json"), leggi(f"disposizione_n{n}.json")["qubit_fisici"]
    s = next(x for x in st if x["scelto"])
    c = ist["conf"]
    assert al["alfa"] == ist["alfa"] and len(st) == len(STRATI_PROVATI[n]) * (RL.DIMEZZAMENTI + 1)
    q1 = leggi(f"riferimenti_n{n}.json")["valuta"]["qubo"]["auc_ottimo"]["media"]
    semi = dict(lasso=0, parti=al["seme_parti"], permutazioni=ist["configurazioni"][1]["qubo"]["seme"],
                indicatori=X.SEME, criterio=X.SEME + 1, compilatore=1)
    problema = dict(dataset=c["dataset"], colonna_esito=c["colonna_esito"], colonna_gruppo=c["colonna_gruppo"], n=n,
                    k=K)

    def configurazione(ampiezza=0, replica=0, errori="nessuno"):
        return problema | dict(alfa=ist["alfa"], strati=s["p"], ampiezza=ampiezza, replica=replica, errori=errori,
                               schema=None)

    def esecuzione(id_, campagna, conf, x, fasi, file, riferimento=None, V=None):
        return dict(id=id_, quando=quando_fase(n, *fasi), origine="regia", campagna=campagna, configurazione=conf,
                    semi=semi, risultati=risultati(x, q1), riferimento=riferimento, V=V,
                    secondi=round(x["secondi"], 2), file=file)

    taratura = dict(
        id=f"regia-n{n}", quando=quando_fase(n, "strati_unisci", "strati_p56_12qubit"), origine="regia",
        problema=problema, variabili=la["variabili"], alfa=ist["alfa"], strati=s["p"], peso_modello_completo=s["lam"],
        criterio=s["criterio"],
        taratura_alfa={x: al[x] for x in ("alfa_a_pari_merito", "tratto_contiguo", "centro_come_estremi", "massimo",
                                          "curva", "secondi")},
        coppie=[dict(strati=x["p"], d=x["d"], peso=x["lam"], cz=x["cz"], criterio=x["criterio"],
                     senza_valide=x["esecuzioni_senza_valide"], A1=x["A1"], A2=x["p_ottimo"], A3=x["A3"],
                     posto_ottimo=x["posto"], successi=x["successi"], wilson_A3=x["wilson_A3"], R1=x["auc_attesa"],
                     secondi=round(x["secondi"], 1)) for x in st],
        disposizione=disp, semi=semi, secondi=round(al["secondi"] + sum(x["secondi"] for x in st), 1),
        file=[f"alfa_n{n}.json", f"strati_n{n}.json", f"disposizione_n{n}.json"])

    er = leggi(f"errori_n{n}.json")
    assert er[0]["permutazione"] == "C2"
    c2 = f"regia-n{n}-c2"
    righe = [esecuzione(f"regia-n{n}-c1", "C1", configurazione(), leggi(f"c1_n{n}.json")["c1"], ("c1",),
                        f"c1_n{n}.json"),
             esecuzione(c2, "C2", configurazione(errori="calibrazione"), er[0], ("c2_unisci",), f"errori_n{n}.json")]
    posizione = {cf["nome"]: (cf["ampiezza"], cf["replica"]) for cf in ist["configurazioni"][1:]}
    for x in er[1:]:
        a, r = posizione[x["permutazione"]]
        righe.append(esecuzione(f"regia-n{n}-c3-{a}-{r}", "C3", configurazione(a, r, "calibrazione"), x,
                                ("errori_unisci",), f"errori_n{n}.json", c2, dict(V_var=x["V_var"], V_qub=x["V_qub"])))
    for cz in INTENSITA:
        f = f"c4_n{n}_cz{1000 * cz:.0f}.json"
        righe.append(esecuzione(f"regia-n{n}-c4-{1000 * cz:.0f}", "C4",
                                configurazione(errori=f"cz-{round(100 * cz, 2):g}"), leggi(f)[0], ("c4",), f, c2))

    REGISTRO.mkdir(parents=True, exist_ok=True)
    for nome, nuove in (("tarature.jsonl", [taratura]), ("registro.jsonl", righe)):
        f = REGISTRO / nome
        presenti = ({json.loads(r)["id"] for r in f.read_text(encoding="utf-8").splitlines() if r.strip()}
                    if f.exists() else set())
        scritte = [r for r in nuove if r["id"] not in presenti]
        with f.open("a", encoding="utf-8") as g:
            for r in scritte:
                g.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"n = {n}: {nome}, {len(scritte)} righe scritte, {len(nuove) - len(scritte)} gia' presenti", flush=True)


FASI = ["lasso", "alfa", "alfa_controlli", "istanze", "classico", "angoli", "strati", "strati_unisci", "c1", "c2",
        "c2_unisci", "c3", "errori_unisci", "c4_controllo", "c4", "auc", "riferimenti", "riassunto", "registro"]


def registra_costo(n, a, secondi, esito):
    """Una riga per processo in log/n<n>/costi.tsv (in aggiunta: processi in parallelo non si sovrascrivono)."""
    cartella = QUI / "log" / f"n{n}"
    cartella.mkdir(parents=True, exist_ok=True)
    io = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024          # su Linux ru_maxrss e' in kB
    figli = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    valori = (a.fase, a.parte, a.parti, a.cz if a.cz is not None else "", f"{secondi:.1f}", f"{io:.0f}",
              f"{figli:.0f}", os.environ.get("FILI", ""), os.cpu_count(), esito, time.strftime("%Y-%m-%d %H:%M:%S"))
    with open(cartella / "costi.tsv", "a") as f:
        f.write("\t".join(str(v) for v in valori) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--n", type=int, required=True, choices=[5, 10, 12])
    ap.add_argument("--fase", required=True, choices=FASI)
    ap.add_argument("--parte", type=int, default=0)
    ap.add_argument("--parti", type=int, default=1)
    ap.add_argument("--cz", type=float, choices=INTENSITA)
    a = ap.parse_args()
    n = a.n
    C.CANDIDATI = candidati(n)
    fasi = {"lasso": lambda: fase_lasso(n), "alfa": lambda: fase_alfa(n),
            "alfa_controlli": lambda: fase_alfa_controlli(n), "istanze": lambda: fase_istanze(n),
            "classico": lambda: fase_classico(n), "angoli": lambda: fase_angoli(n),
            "strati": lambda: fase_strati(n, a.parte, a.parti),
            "strati_unisci": lambda: fase_strati_unisci(n, a.parti), "c1": lambda: fase_c1(n),
            "c2": lambda: fase_c2(n, a.parte, a.parti), "c2_unisci": lambda: fase_c2_unisci(n, a.parti),
            "c3": lambda: fase_c3(n, a.parte, a.parti),
            "errori_unisci": lambda: fase_errori_unisci(n, a.parti), "c4_controllo": lambda: fase_c4_controllo(n),
            "c4": lambda: ([fase_c4(n, a.cz)] if a.cz is not None else      # una intensita', o una parte delle 5
                           [fase_c4(n, cz) for i, cz in enumerate(INTENSITA) if i % a.parti == a.parte]),
            "auc": lambda: fase_auc(n), "riferimenti": lambda: fase_riferimenti(n),
            "riassunto": lambda: fase_riassunto(n), "registro": lambda: fase_registro(n)}
    assert list(fasi) == FASI
    t0, esito = time.time(), "errore"
    try:
        fasi[a.fase]()
        esito = "ok"
    finally:
        registra_costo(n, a, time.time() - t0, esito)


if __name__ == "__main__":
    main()
