"""Fase 5, punto 07 della revisione, parte sullo sviluppo: Brier e calibrazione con previsioni fuori parte.

Come reports/revisione_20261124/sezione3/calibrazione_sviluppo.py, sui dati e sui risultati del rifacimento.
Stessa matrice, stesse 5 parti per paziente (seme 2026) e stesso modello del servizio di valutazione. Per ogni
permanenza di sviluppo la probabilita' viene dal modello addestrato sulle altre 4 parti. Insiemi: S*, T^L_k, le n
variabili del LASSO e tutte le colonne candidate. Misure: Brier, Brier del solo tasso di base, Brier scalato,
media prevista contro osservata, intercetta (con pendenza 1) e pendenza di calibrazione, ECE per decimi,
richiamo, specificita' e precisione alla soglia 0,5 (convenzione, non soglia clinica). Il test non viene letto.
    .venv/bin/python -u reports/esperimenti_tesi/fase5/calibrazione_sviluppo.py
"""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

R = Path(__file__).resolve().parents[3]
ESP = R / "reports/esperimenti_tesi"
spec = importlib.util.spec_from_file_location("valuta_servizio", R / "servizi/valutazione/valuta.py")
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)
desc = json.loads((R / "data/processed/preparato/descrizione.json").read_text())
sv = pd.read_parquet(R / "data/processed/preparato/sviluppo.parquet")
y = sv[desc["colonna_esito"]].to_numpy().astype(int)
parti = V.parti(y, sv[desc["colonna_gruppo"]].to_numpy(), 2026)
ist = {n: json.loads((ESP / f"istanze_n{n}.json").read_text()) for n in (5, 10, 12)}
rif = json.loads((ESP / "riferimenti_n5.json").read_text())["valuta"]
candidate = [c for c in sv.columns if c not in (desc["colonna_esito"], desc["colonna_gruppo"])]
assert all(sorted(ist[n]["ottimo"]) == sorted(ist[5]["ottimo"]) for n in (10, 12)), "S* diverso fra le dimensioni"
insiemi = {"S*": list(ist[5]["ottimo"]), "T^L_k": rif["qubo"]["prime_lasso"],
           "LASSO 5": ist[5]["variabili"], "LASSO 10": ist[10]["variabili"], "LASSO 12": ist[12]["variabili"],
           f"tutte {len(candidate)}": candidate}
out, righe = {}, []
base = np.mean((y - y.mean()) ** 2)
righe.append(f"sviluppo {len(y)} permanenze, prevalenza {y.mean():.3f}; Brier del solo tasso di base {base:.4f}")
righe.append(f"{'insieme':>10} {'AUC':>7} {'Brier':>7} {'scalato':>8} {'media p':>8} {'interc.':>8} {'pendenza':>9} "
             f"{'richiamo':>9} {'specif.':>8} {'precis.':>8}  {'ECE':>6}")
for nome, cols in insiemi.items():
    X = np.ascontiguousarray(sv[cols].to_numpy(float))
    p = np.empty(len(y))
    for tr, te in parti:
        p[te] = V.modello().fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]
    brier = float(np.mean((p - y) ** 2))
    lg = np.log(p / (1 - p)).reshape(-1, 1)
    cal = LogisticRegression(penalty=None).fit(lg, y)
    pendenza, interc = float(cal.coef_[0, 0]), float(cal.intercept_[0])
    interc1 = float(brentq(lambda a: np.mean(1 / (1 + np.exp(-(lg[:, 0] + a)))) - y.mean(), -5, 5))
    dec = pd.qcut(p, 10, labels=False, duplicates="drop")
    tab = pd.DataFrame(dict(p=p, y=y, b=dec)).groupby("b").agg(prevista=("p", "mean"), osservata=("y", "mean"),
                                                                n=("y", "size"))
    ece = float(np.sum(tab.n * np.abs(tab.prevista - tab.osservata)) / len(y))
    prev = p >= V.SOGLIA
    vp, fp = (prev & (y == 1)).sum(), (prev & (y == 0)).sum()
    fn, vn = (~prev & (y == 1)).sum(), (~prev & (y == 0)).sum()
    a = float(roc_auc_score(y, p))
    r = dict(variabili=len(cols), auc_raggruppata=a, brier=brier, brier_base=float(base), brier_scalato=1 - brier / base,
             media_prevista=float(p.mean()), osservata=float(y.mean()), intercetta_con_pendenza_1=interc1,
             intercetta=interc, pendenza=pendenza, ece_decimi=ece,
             richiamo=float(vp / (vp + fn)), specificita=float(vn / (vn + fp)), precisione=float(vp / (vp + fp)),
             positivi_previsti=float(prev.mean()), decimi=tab.reset_index().to_dict(orient="records"),
             p_min=float(p.min()), p_max=float(p.max()))
    out[nome] = r
    righe.append(f"{nome:>10} {a:7.4f} {brier:7.4f} {1 - brier / base:8.4f} {p.mean():8.4f} {interc1:+8.4f} "
                 f"{pendenza:9.3f} {r['richiamo']:9.3f} {r['specificita']:8.3f} {r['precisione']:8.3f}  {ece:6.4f}")
righe.append("\nDecimi di probabilita' (prevista media / osservata), S* e T^L_k:")
for nome in ("S*", "T^L_k"):
    righe.append(f"  {nome}: " + "  ".join(f"{d['prevista']:.2f}/{d['osservata']:.2f}" for d in out[nome]["decimi"]))
    righe.append(f"     probabilita' fra {out[nome]['p_min']:.3f} e {out[nome]['p_max']:.3f}")
print("\n".join(righe))
Path(__file__).with_suffix(".txt").write_text("\n".join(righe) + "\n")
Path(__file__).with_suffix(".json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
