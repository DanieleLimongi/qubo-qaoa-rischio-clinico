"""Fase 6 del rifacimento (dati storetime): il test, letto UNA VOLTA SOLA, con il via esplicito di Daniele.

Protocollo del capitolo 4, fissato prima di guardare il test (lo stesso del test del 17/11, sui risultati nuovi):
- insiemi: tutte le colonne candidate, le n variabili del LASSO (n = 5, 10, 12), T^L_k (le prime tre del LASSO) e
  S_pref, il gruppo preferito nella configurazione di riferimento (C1, senza errori e senza permutazione). In C1
  l'ottimo e' il gruppo valido piu' probabile a ogni dimensione, quindi S_pref = S* (si controlla);
- modello: la regressione logistica del servizio di valutazione (valuta.modello), addestrata sull'intero insieme
  di sviluppo; soglia 0,5 (valuta.SOGLIA), convenzione e non soglia clinica;
- metriche (punto 06): AUC, PR-AUC, precisione, richiamo e F1, come valuta.test_finale (controllo);
- calibrazione (punto 07), per S_pref e T^L_k: Brier, Brier scalato, intercetta con pendenza 1, pendenza,
  media prevista e osservata, tabella per decimi;
- bootstrap per paziente sul test (ogni campione estrae i pazienti con reinserimento, con tutte le loro
  permanenze): 2.000 campioni, seme 2026, intervalli al 95% con i percentili, appaiati fra gli insiemi;
- confronto principale: differenza di AUC fra S_pref e T^L_k, con intervallo; accanto la differenza di Brier.
  Il valore p bilaterale del bootstrap si registra ma la lettura e' sull'ampiezza dell'effetto (punto 06).
Nessuna scelta dipende dal test. Scrive soltanto valori aggregati: nessuna riga di paziente.

    .venv/bin/python -I reports/esperimenti_tesi/fase6/test_finale.py --prova     # codice su un test finto, B = 50
    .venv/bin/python -I reports/esperimenti_tesi/fase6/test_finale.py --conferma  # TEST VERO, una volta sola
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from scipy.optimize import brentq
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score

RADICE = Path(__file__).resolve().parents[3]
DATI = RADICE / "data/processed/preparato"
ESP = RADICE / "reports/esperimenti_tesi"
QUI = Path(__file__).resolve().parent
B, SEME, DIMENSIONI = 2000, 2026, (5, 10, 12)
PUNTUALI = ("auc", "pr_auc", "precisione", "richiamo", "f1")


def carica_valuta():
    spec = importlib.util.spec_from_file_location("valuta_servizio", RADICE / "servizi/valutazione/valuta.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def esito(d: pd.DataFrame, colonna: str) -> np.ndarray:
    valori = np.sort(d[colonna].dropna().unique())
    assert len(valori) == 2, "l'esito deve avere due valori"
    return (d[colonna].to_numpy() == valori[1]).astype(int)


def insiemi_da_valutare(colonne_candidate: list[str]) -> dict[str, list[str]]:
    """Gli insiemi del protocollo, dai file del rifacimento, con i controlli di coerenza."""
    insiemi = {"tutte": colonne_candidate}
    ottimi, prime = set(), set()
    for n in DIMENSIONI:
        ist = json.loads((ESP / f"istanze_n{n}.json").read_text())
        rif = json.loads((ESP / f"riferimenti_n{n}.json").read_text())["valuta"]
        insiemi[f"lasso_{n}"] = list(ist["variabili"])
        ottimi.add(tuple(ist["ottimo"]))
        prime.add(tuple(rif["qubo"]["prime_lasso"]))
        posto = json.loads((ESP / f"c1_n{n}.json").read_text())["c1"]["posto"]
        assert posto == 1, f"n = {n}: in C1 l'ottimo e' al posto {posto}, S_pref non coincide con S*"
    assert len(ottimi) == 1 and len(prime) == 1, "S* e T^L_k devono essere gli stessi a tutte le dimensioni"
    insiemi["S_pref"] = list(ottimi.pop())     # = S*
    insiemi["T_L"] = list(prime.pop())
    return insiemi


def puntuali(y: np.ndarray, p: np.ndarray, soglia: float) -> dict:
    previsto = p >= soglia
    vp = int(np.sum(previsto & (y == 1)))
    fp = int(np.sum(previsto & (y == 0)))
    fn = int(np.sum(~previsto & (y == 1)))
    precisione = vp / (vp + fp) if vp + fp else 0.0
    richiamo = vp / (vp + fn) if vp + fn else 0.0
    f1 = 2 * precisione * richiamo / (precisione + richiamo) if precisione + richiamo else 0.0
    return dict(auc=float(roc_auc_score(y, p)), pr_auc=float(average_precision_score(y, p)),
                precisione=precisione, richiamo=richiamo, f1=f1)


def calibrazione(y: np.ndarray, p: np.ndarray) -> dict:
    lg = np.log(p / (1 - p))
    brier = float(np.mean((p - y) ** 2))
    base = float(np.mean((y - y.mean()) ** 2))
    cal = LogisticRegression(penalty=None).fit(lg.reshape(-1, 1), y)
    a1 = float(brentq(lambda a: np.mean(1 / (1 + np.exp(-(lg + a)))) - y.mean(), -5, 5))
    return dict(brier=brier, brier_scalato=1 - brier / base, intercetta_con_pendenza_1=a1,
                pendenza=float(cal.coef_[0, 0]), media_prevista=float(p.mean()), osservata=float(y.mean()))


def righe_bootstrap(pazienti: np.ndarray, rng: np.random.Generator):
    """Generatore di indici di righe: ogni campione estrae i pazienti con reinserimento (con tutte le permanenze)."""
    ordine = np.argsort(pazienti, kind="stable")
    _, inizi, lunghezze = np.unique(pazienti[ordine], return_index=True, return_counts=True)
    quanti = len(inizi)
    while True:
        scelti = rng.integers(0, quanti, quanti)
        L, S = lunghezze[scelti], inizi[scelti]
        spostamento = np.repeat(S - np.concatenate(([0], np.cumsum(L)[:-1])), L)
        yield ordine[spostamento + np.arange(L.sum())]


def ic(v: np.ndarray) -> list[float]:
    return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]


def main() -> None:
    a = argparse.ArgumentParser()
    g = a.add_mutually_exclusive_group(required=True)
    g.add_argument("--prova", action="store_true", help="prova del codice su un test finto preso dallo sviluppo")
    g.add_argument("--conferma", action="store_true", help="TEST VERO: una volta sola, con il via di Daniele")
    prova = a.parse_args().prova
    uscita = QUI / ("prova" if prova else "")
    if not prova and (QUI / "test_finale.json").exists():
        sys.exit("il test e' gia' stato letto (test_finale.json esiste): non si rilegge")
    t0 = time.time()
    V = carica_valuta()
    desc = json.loads((DATI / "descrizione.json").read_text())
    col_esito, col_gruppo = desc["colonna_esito"], desc["colonna_gruppo"]
    sviluppo = pd.read_parquet(DATI / "sviluppo.parquet")
    candidate = [c for c in sviluppo.columns if c not in {col_esito, col_gruppo}]
    assert len(candidate) == desc["colonne_candidate"] == 327
    if prova:              # test finto: un quinto dei pazienti dello sviluppo; il test vero non viene letto
        paz = sviluppo[col_gruppo].unique()
        finti = set(np.random.default_rng(1).choice(paz, size=len(paz) // 5, replace=False))
        dentro = sviluppo[col_gruppo].isin(finti).to_numpy()
        test, sviluppo = sviluppo[dentro], sviluppo[~dentro]
        b = 50
    else:
        test = pd.read_parquet(DATI / "test.parquet")
        b = B
    assert [c for c in test.columns if c not in {col_esito, col_gruppo}] == candidate
    assert not set(sviluppo[col_gruppo]) & set(test[col_gruppo]), "pazienti in comune fra sviluppo e test"

    insiemi = insiemi_da_valutare(candidate)
    y_s, y_t = esito(sviluppo, col_esito), esito(test, col_esito)
    pazienti_test = test[col_gruppo].to_numpy()
    prob, punt, cal = {}, {}, {}
    for nome, variabili in insiemi.items():
        X_s = np.ascontiguousarray(sviluppo[variabili].to_numpy(dtype=float))
        X_t = np.ascontiguousarray(test[variabili].to_numpy(dtype=float))
        p = V.modello().fit(X_s, y_s).predict_proba(X_t)[:, 1]
        prob[nome], punt[nome] = p, puntuali(y_t, p, V.SOGLIA)
        for k, v in V.test_finale(X_s, y_s, X_t, y_t).items():          # stessi valori del servizio
            assert abs(v - punt[nome][k]) < 1e-12, (nome, k, v, punt[nome][k])
        if nome in ("S_pref", "T_L"):
            cal[nome] = calibrazione(y_t, p)
        print(f"{nome:>8}: {len(variabili):3d} variabili, AUC {punt[nome]['auc']:.4f}", flush=True)

    rng = np.random.default_rng(SEME)
    camp_p = {nome: {k: np.empty(b) for k in PUNTUALI} for nome in insiemi}
    camp_c = {nome: {k: np.empty(b) for k in cal[nome]} for nome in cal}
    gen = righe_bootstrap(pazienti_test, rng)
    for i in range(b):
        r = next(gen)
        y = y_t[r]
        for nome, p in prob.items():
            for k, v in puntuali(y, p[r], V.SOGLIA).items():
                camp_p[nome][k][i] = v
            if nome in camp_c:
                for k, v in calibrazione(y, p[r]).items():
                    camp_c[nome][k][i] = v
        if (i + 1) % 250 == 0:
            print(f"  bootstrap {i + 1}/{b}, {time.time() - t0:.0f} s", flush=True)
    d_auc = camp_p["S_pref"]["auc"] - camp_p["T_L"]["auc"]
    d_brier = camp_c["S_pref"]["brier"] - camp_c["T_L"]["brier"]
    oss_auc = punt["S_pref"]["auc"] - punt["T_L"]["auc"]
    oss_brier = cal["S_pref"]["brier"] - cal["T_L"]["brier"]
    opposta = float(np.mean(d_auc <= 0) if oss_auc > 0 else np.mean(d_auc >= 0))
    decimi = {}
    for nome in cal:
        t = pd.DataFrame(dict(p=prob[nome], y=y_t, d=pd.qcut(prob[nome], 10, labels=False, duplicates="drop")))
        decimi[nome] = t.groupby("d").agg(prevista=("p", "mean"), osservata=("y", "mean"),
                                          n=("y", "size")).reset_index().to_dict(orient="records")
    ris = dict(
        prova=prova, data=time.strftime("%Y-%m-%d %H:%M"), campioni_bootstrap=b, seme=SEME, soglia=V.SOGLIA,
        righe_sviluppo=len(sviluppo), righe_test=len(test), pazienti_test=int(len(np.unique(pazienti_test))),
        prevalenza_test=float(y_t.mean()),
        versioni=dict(python=sys.version.split()[0], numpy=np.__version__, pandas=pd.__version__,
                      sklearn=sklearn.__version__),
        insiemi={nome: dict(variabili=v, puntuali=punt[nome],
                            intervalli_95={k: ic(x) for k, x in camp_p[nome].items()}) for nome, v in insiemi.items()},
        calibrazione={nome: dict(puntuali=cal[nome], intervalli_95={k: ic(x) for k, x in camp_c[nome].items()},
                                 decimi=decimi[nome]) for nome in cal},
        confronto_principale=dict(differenza_auc=oss_auc, intervallo=ic(d_auc), quota_segno_opposto=opposta,
                                  p=min(1.0, 2 * opposta), risoluzione_p=2 / b,
                                  differenza_brier=oss_brier, intervallo_brier=ic(d_brier)),
        note=dict(S_pref_uguale_S_star=True, stessi_insiemi_a_tutte_le_dimensioni=["S_pref", "T_L"]),
        secondi=round(time.time() - t0, 1))
    uscita.mkdir(parents=True, exist_ok=True)
    (uscita / "test_finale.json").write_text(json.dumps(ris, indent=1, ensure_ascii=False))
    righe = [f"{'PROVA DEL CODICE (test finto dallo sviluppo)' if prova else 'TEST FINALE'}: {len(test)} permanenze, "
             f"{ris['pazienti_test']} pazienti, prevalenza {100 * y_t.mean():.1f}%, bootstrap per paziente {b} "
             f"campioni (seme {SEME})", "",
             f"{'insieme':>8} {'var':>4}  {'AUC [IC 95%]':>24}  {'PR-AUC [IC 95%]':>24}  {'precisione':>10} "
             f"{'richiamo':>9} {'F1':>6}"]
    for nome in insiemi:
        q, iv = punt[nome], ris["insiemi"][nome]["intervalli_95"]
        righe.append(f"{nome:>8} {len(insiemi[nome]):4d}  {q['auc']:.4f} [{iv['auc'][0]:.4f}, {iv['auc'][1]:.4f}]  "
                     f"{q['pr_auc']:.4f} [{iv['pr_auc'][0]:.4f}, {iv['pr_auc'][1]:.4f}]  {q['precisione']:10.4f} "
                     f"{q['richiamo']:9.4f} {q['f1']:6.4f}")
    c = ris["confronto_principale"]
    righe += ["", f"Confronto principale S_pref (= S*) - T^L_k, AUC: {oss_auc:+.4f} [{c['intervallo'][0]:+.4f}, "
                  f"{c['intervallo'][1]:+.4f}] (quota di campioni di segno opposto {opposta:.4f})",
              f"Calibrazione: differenza di Brier S* - T^L_k {oss_brier:+.4f} [{c['intervallo_brier'][0]:+.4f}, "
              f"{c['intervallo_brier'][1]:+.4f}]"]
    for nome in cal:
        q, iv = cal[nome], ris["calibrazione"][nome]["intervalli_95"]
        righe.append(f"  {nome:>6}: Brier {q['brier']:.4f} [{iv['brier'][0]:.4f}, {iv['brier'][1]:.4f}], scalato "
                     f"{q['brier_scalato']:.4f}, pendenza {q['pendenza']:.3f} [{iv['pendenza'][0]:.3f}, "
                     f"{iv['pendenza'][1]:.3f}], intercetta {q['intercetta_con_pendenza_1']:+.4f}, media prevista "
                     f"{q['media_prevista']:.4f} contro osservata {q['osservata']:.4f}")
    righe.append(f"tempo {ris['secondi']} s")
    (uscita / "test_finale.txt").write_text("\n".join(righe) + "\n")
    print("\n".join(righe))


if __name__ == "__main__":
    main()
