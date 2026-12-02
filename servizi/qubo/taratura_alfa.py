"""Taratura di alfa con la validazione incrociata sullo sviluppo (capitolo 4).

LA REGOLA
---------
Per ogni alfa di una griglia fissata in anticipo (da 0,05 a 0,95 a passi di
0,05) e per ciascuna delle cinque parti della valutazione (per paziente, seme
2026):
  1. rilevanza e ridondanza si calcolano sulle sole quattro parti di
     addestramento, con la stessa funzione del servizio QUBO
     (matrice.ingredienti);
  2. la ricottura simulata cerca il gruppo di k variabili che massimizza
     F(S) = (1 - alfa) * rilevanza media - alfa * ridondanza media;
  3. una regressione logistica con quel gruppo, addestrata sulle quattro parti,
     si misura con l'AUC sulla quinta.
Il punteggio di alfa e' la media delle cinque AUC. Si sceglie l'alfa con il
punteggio piu' alto. Se piu' valori sono a pari merito, cioe' scelgono gli
stessi gruppi in tutte le parti, formano un tratto continuo della griglia e si
prende il centro del tratto: e' il valore piu' lontano dai punti in cui la
scelta dei gruppi cambia, quindi il piu' stabile.

LA RICERCA NON CONOSCE L'OTTIMO
-------------------------------
La regola deve valere per qualunque dataset, numero di variabili n e vincolo k,
quindi non usa mai l'ottimo esatto e non si ferma quando crede di averlo
trovato:
  - si provano sempre tutti i valori della griglia;
  - ogni ricottura fa sempre lo stesso numero di ripartenze e di passi, fissato
    prima di partire in base alla dimensione del problema: i passi sono
    proporzionali al numero di scambi possibili, k (n - k), cosi' la ricerca
    resta ugualmente fitta quando il problema cresce;
  - un gruppo trovato per un alfa si puo' valutare anche per gli altri, perche'
    F si calcola subito su qualunque gruppo: per ogni parte e ogni alfa si
    tiene il migliore fra tutti i gruppi trovati in quella parte.
Come indicatore di convergenza, che non richiede l'ottimo, si riporta la quota
di ripartenze che arrivano allo stesso valore migliore.

Le corse (parte, alfa) sono indipendenti e girano in parallelo. Ognuna ha il
proprio seme, quindi il risultato non dipende dal numero di processori.

CONTROLLI PER LA TESI, FUORI DALLA REGOLA
-----------------------------------------
Con n = 12 e k = 3 i gruppi sono 220 e si possono provare tutti: si controlla
che la ricerca abbia trovato il migliore in ogni parte e per ogni alfa. Il
controllo non entra nella scelta e su problemi grandi non si fa. Si riportano
poi, con l'alfa scelto e con 0,5, gli ottimi delle istanze da 5, 10 e 12
variabili, per capire che cosa cambia nelle campagne. Il test non si usa.

Dalla radice del progetto:
    .venv/bin/python servizi/qubo/taratura_alfa.py
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from math import comb
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "servizi/qubo"))
sys.path.insert(1, str(RADICE / "servizi/valutazione"))
from matrice import ingredienti  # noqa: E402
from valuta import auc, modello, parti  # noqa: E402

DATI = RADICE / "data/processed/preparato"
ISTANZE = RADICE / "reports/qaoa/verifica_griglia_bfgs_20261103"
USCITA = RADICE / "reports/qubo/taratura_alfa_20261112"
ALFE = [round(0.05 * i, 2) for i in range(1, 20)]      # 0,05 ... 0,95
SEME = 2026
TAU = 1.5
TOLLERANZA = 1e-12
CONTROLLO_MASSIMO = 1_000_000                           # oltre, l'enumerazione di controllo non si fa


def valore(I: np.ndarray, R: np.ndarray, gruppi: np.ndarray, alfa: float) -> np.ndarray:
    """F(S) per ogni riga di `gruppi` (indici delle variabili)."""
    k = gruppi.shape[1]
    ril = I[gruppi].mean(axis=1)
    red = np.mean([R[gruppi[:, a], gruppi[:, b]] for a, b in itertools.combinations(range(k), 2)], axis=0)
    return (1 - alfa) * ril - alfa * red


def ricottura(I: np.ndarray, R: np.ndarray, k: int, alfa: float, seme: int, passi: int,
              ripartenze: int, t0: float = 0.2, t1: float = 1e-4) -> list[tuple[int, ...]]:
    """Ricottura simulata con mosse di scambio: il gruppo ha sempre k variabili.

    Non conosce l'ottimo e non si ferma prima: fa sempre `ripartenze` corse da
    `passi` passi e restituisce il gruppo migliore di ciascuna. Il valore si
    aggiorna in modo incrementale: uno scambio tocca solo i termini delle due
    variabili scambiate.
    """
    rng = np.random.default_rng(seme)
    n = len(I)
    w_ril = (1 - alfa) / k
    w_red = alfa / (k * (k - 1) / 2)
    temp = t0 * (t1 / t0) ** (np.arange(passi) / passi)
    finali = []
    for _ in range(ripartenze):
        S = rng.choice(n, k, replace=False)
        dentro = np.zeros(n, dtype=bool)
        dentro[S] = True
        s_ril = float(I[S].sum())
        s_red = float(R[np.ix_(S, S)].sum()) / 2
        v = w_ril * s_ril - w_red * s_red
        best_S, best_v = np.sort(S), v
        for t in temp:
            fuori = np.flatnonzero(~dentro)
            a = int(rng.integers(k))
            c = int(fuori[rng.integers(len(fuori))])
            o = int(S[a])
            d_ril = I[c] - I[o]
            d_red = (R[c, S].sum() - R[c, o]) - R[o, S].sum()
            vp = w_ril * (s_ril + d_ril) - w_red * (s_red + d_red)
            if vp > v or rng.random() < np.exp((vp - v) / t):
                S[a] = c
                dentro[o], dentro[c] = False, True
                s_ril += d_ril
                s_red += d_red
                v = vp
                if v > best_v:
                    best_S, best_v = np.sort(S), v
        finali.append(tuple(int(i) for i in best_S))
    return finali


def corsa(compito: tuple) -> tuple[int, int, list[tuple[int, ...]]]:
    parte, ia, I, R, k, passi, ripartenze = compito
    seme = SEME * 1000 + 100 * parte + ia                # un seme per corsa: niente dipende dall'ordine
    return parte, ia, ricottura(I, R, k, ALFE[ia], seme, passi, ripartenze)


def quote_penalita(alfa: float, k: int) -> tuple[float, float, float]:
    """Peso lambda0 e quote minime della penalita' (Proposizione 2) per un alfa qualunque."""
    lam = TAU * max((1 - alfa) / k, 2 * alfa / k)
    fuori = 2 * lam / (2 * lam + 2 * alfa / (k * (k - 1)))
    diagonale = lam * (2 * k - 1) / (lam * (2 * k - 1) + (1 - alfa) / k)
    return lam, fuori, diagonale


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--n", type=int, default=12, help="istanza del LASSO da cui prendere le variabili")
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--ripartenze", type=int, default=10)
    ap.add_argument("--passi-per-scambio", type=int, default=1000,
                    help="passi di ogni ripartenza = questo numero per k (n - k)")
    ap.add_argument("--processi", type=int, default=os.cpu_count())
    ap.add_argument("--seme-parti", type=int, default=SEME,
                    help="seme della divisione dei pazienti in parti; un altro valore serve al controllo di stabilita'")
    ap.add_argument("--uscita", type=Path, default=USCITA)
    a = ap.parse_args()
    uscita = a.uscita.resolve()
    t0 = time.time()

    desc = json.loads((DATI / "descrizione.json").read_text())
    esito, gruppo, etichetta = desc["colonna_esito"], desc["colonna_gruppo"], desc["etichette"]
    nomi = json.loads((ISTANZE / f"istanza_n{a.n}.json").read_text())["variabili"]
    d = pd.read_parquet(DATI / "sviluppo.parquet", columns=[esito, gruppo, *nomi])
    valori = np.sort(d[esito].unique())
    y = (d[esito].to_numpy() == valori[1]).astype(int)
    divisione = parti(y, d[gruppo].to_numpy(), a.seme_parti)
    X = np.ascontiguousarray(d[nomi].to_numpy(dtype=float))
    n, k, P = len(nomi), a.k, len(divisione)
    passi = a.passi_per_scambio * k * (n - k)

    def nomi_di(g) -> list[str]:
        return [etichetta.get(nomi[i], nomi[i]) for i in g]

    print(f"sviluppo: {len(d):,} permanenze, {P} parti per paziente (seme {a.seme_parti}); n = {n}, k = {k}; "
          f"{len(ALFE)} valori di alfa; ricottura: {a.ripartenze} ripartenze da {passi:,} passi "
          f"({a.passi_per_scambio} per ciascuno dei {k * (n - k)} scambi possibili); "
          f"{len(ALFE) * P} corse su {a.processi} processori", flush=True)

    # 1. rilevanza e ridondanza sulle sole parti di addestramento
    ingr = [ingredienti(X[tr], y[tr]) for tr, _ in divisione]

    # 2. la ricerca, in parallelo
    compiti = [(p, ia, ingr[p][0], ingr[p][1], k, passi, a.ripartenze)
               for p in range(P) for ia in range(len(ALFE))]
    trovati: dict[tuple[int, int], list[tuple[int, ...]]] = {}
    with ProcessPoolExecutor(a.processi) as ex:
        for p, ia, finali in ex.map(corsa, compiti):
            trovati[(p, ia)] = finali
    t_ricerca = time.time() - t0
    print(f"ricerca finita in {t_ricerca:.0f} s", flush=True)

    # i gruppi trovati in una parte valgono per tutti gli alfa di quella parte
    scelta, accordo, migliorati = {}, {}, 0
    for p in range(P):
        I, R = ingr[p]
        candidati = np.array(sorted({g for ia in range(len(ALFE)) for g in trovati[(p, ia)]}))
        for ia, alfa in enumerate(ALFE):
            Fc = valore(I, R, candidati, alfa)
            j = int(np.argmax(Fc))
            scelta[(p, ia)] = tuple(int(i) for i in candidati[j])
            Fp = valore(I, R, np.array(trovati[(p, ia)]), alfa)
            accordo[(p, ia)] = float(np.mean(Fp >= Fp.max() - TOLLERANZA))
            migliorati += int(Fc[j] > Fp.max() + TOLLERANZA)

    # 3. AUC sulla parte esclusa
    misurate: dict[tuple[int, tuple[int, ...]], float] = {}

    def auc_parte(p: int, g: tuple[int, ...]) -> float:
        if (p, g) not in misurate:
            tr, te = divisione[p]
            m = modello().fit(X[tr][:, list(g)], y[tr])
            misurate[(p, g)] = float(roc_auc_score(y[te], m.predict_proba(X[te][:, list(g)])[:, 1]))
        return misurate[(p, g)]

    righe = []
    for ia, alfa in enumerate(ALFE):
        aucs = [auc_parte(p, scelta[(p, ia)]) for p in range(P)]
        diversi = {scelta[(p, ia)] for p in range(P)}
        righe.append(dict(alfa=alfa, auc_media=float(np.mean(aucs)), auc_sd=float(np.std(aucs)),
                          gruppi_diversi_fra_parti=len(diversi),
                          accordo_ripartenze_min=min(accordo[(p, ia)] for p in range(P)),
                          **{f"auc_parte{p}": aucs[p] for p in range(P)},
                          **{f"gruppo_parte{p}": "; ".join(nomi_di(scelta[(p, ia)])) for p in range(P)}))
    curva = pd.DataFrame(righe)

    migliore = float(curva.auc_media.max())
    pari = [i for i in range(len(ALFE)) if curva.auc_media[i] >= migliore - TOLLERANZA]
    contiguo = pari == list(range(pari[0], pari[-1] + 1))
    alfa_scelto = round((ALFE[pari[0]] + ALFE[pari[-1]]) / 2, 4) if contiguo else None

    print("\n alfa   AUC media   dev.st.  gruppi diversi fra le parti   accordo ripartenze (min)")
    for r in righe:
        segno = "  <- massimo" if r["auc_media"] >= migliore - TOLLERANZA else ""
        print(f" {r['alfa']:.2f}    {r['auc_media']:.4f}    {r['auc_sd']:.4f}   {r['gruppi_diversi_fra_parti']:>3}"
              f"                          {r['accordo_ripartenze_min']:.0%}{segno}")
    print(f"\nmassimo {migliore:.4f} per alfa {', '.join(f'{ALFE[i]:.2f}' for i in pari)}"
          f" -> alfa scelto: {alfa_scelto if alfa_scelto is not None else 'NESSUNO (pari merito non contigui)'}")
    print(f"gruppi migliorati dalla messa in comune fra gli alfa: {migliorati} su {len(ALFE) * P}")

    # CONTROLLI PER LA TESI, FUORI DALLA REGOLA
    controllo = None
    if comb(n, k) <= CONTROLLO_MASSIMO:
        tutti = np.array(list(itertools.combinations(range(n), k)))
        con_regola = sola_ricottura = 0
        for p in range(P):
            I, R = ingr[p]
            for ia, alfa in enumerate(ALFE):
                ottimo = valore(I, R, tutti, alfa).max()
                con_regola += int(valore(I, R, np.array([scelta[(p, ia)]]), alfa)[0] >= ottimo - TOLLERANZA)
                sola_ricottura += int(valore(I, R, np.array(trovati[(p, ia)]), alfa).max() >= ottimo - TOLLERANZA)
        controllo = dict(gruppi_possibili=comb(n, k), corse=len(ALFE) * P,
                         ottimo_trovato_dalla_regola=con_regola, ottimo_trovato_dalla_sola_ricottura=sola_ricottura)
        print(f"controllo con l'enumerazione dei {comb(n, k)} gruppi (non entra nella scelta): ottimo trovato "
              f"in {con_regola}/{len(ALFE) * P} corse; dalla sola ricottura di quell'alfa in "
              f"{sola_ricottura}/{len(ALFE) * P}")

    conseguenze = {}
    if alfa_scelto is not None:
        print("\nCONSEGUENZE (ottimo esatto su tutto lo sviluppo, come lo calcolano le campagne)")
        for alfa in (0.5, alfa_scelto):
            lam, q_fuori, q_diag = quote_penalita(alfa, k)
            print(f"  alfa {alfa}: lambda0 {lam:.4f}; penalita' almeno {q_fuori:.1%} fuori dalla diagonale "
                  f"e {q_diag:.1%} sulla diagonale")
        for m in (5, 10, 12):
            nm = json.loads((ISTANZE / f"istanza_n{m}.json").read_text())["variabili"]
            Xm = np.ascontiguousarray(pd.read_parquet(DATI / "sviluppo.parquet", columns=nm)[nm]
                                      .to_numpy(dtype=float))
            I, R = ingredienti(Xm, y)
            tutti = np.array(list(itertools.combinations(range(m), k)))
            riga = {}
            for alfa in (0.5, alfa_scelto):
                g = tuple(int(i) for i in tutti[int(np.argmax(valore(I, R, tutti, alfa)))])
                media, sd = auc(Xm[:, list(g)], y, divisione)
                riga[str(alfa)] = dict(gruppo=[nm[i] for i in g],
                                       etichette=[etichetta.get(nm[i], nm[i]) for i in g], auc=media, auc_sd=sd)
            conseguenze[m] = riga
            v, nu = riga["0.5"], riga[str(alfa_scelto)]
            stesso = set(v["gruppo"]) == set(nu["gruppo"])
            print(f"  n = {m:>2}: con 0,5 {'; '.join(v['etichette'])} (AUC {v['auc']:.4f})")
            print(f"          con {alfa_scelto}: {'; '.join(nu['etichette'])} (AUC {nu['auc']:.4f})"
                  f"{'  = stesso ottimo' if stesso else '  -> OTTIMO DIVERSO'}")

    uscita.mkdir(parents=True, exist_ok=True)
    curva.to_csv(uscita / "curva.csv", index=False)
    (uscita / "riepilogo.json").write_text(json.dumps(dict(
        regola=dict(griglia=ALFE, k=k, n=n, variabili=nomi, parti=P, seme_parti=a.seme_parti,
                    ripartenze=a.ripartenze, passi_per_ripartenza=passi, passi_per_scambio=a.passi_per_scambio,
                    parita="centro del tratto a pari merito", processi=a.processi),
        massimo=migliore, alfa_a_pari_merito=[ALFE[i] for i in pari], tratto_contiguo=contiguo,
        alfa_scelto=alfa_scelto, gruppi_migliorati_dalla_messa_in_comune=migliorati,
        accordo_ripartenze_minimo=min(accordo.values()),
        controllo_enumerazione=controllo, conseguenze=conseguenze,
        secondi_ricerca=round(t_ricerca, 1), secondi=round(time.time() - t0, 1)),
        indent=2, ensure_ascii=False))
    print(f"\nrisultati in {uscita.relative_to(RADICE)} ({time.time() - t0:.0f} s in tutto)")


if __name__ == "__main__":
    main()
