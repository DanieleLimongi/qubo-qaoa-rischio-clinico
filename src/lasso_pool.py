"""Pool per il QUBO: LASSO con stability selection in nested cross-validation.

Candidati: cio' che passa le regole 1-8 (sql/30_candidati_lasso.sql per numerici
e contesto, sql/21_lasso_grezzo_60_testuali.sql per i testuali).

SEPARAZIONE DEI DATI
--------------------
Il test (20% dei pazienti, data/processed/split_v4.csv) non viene mai usato: si
tengono solo le righe di sviluppo, subito dopo la lettura. Sullo sviluppo:

  nested CV   5 fold esterni per paziente, stratificati sul target. In ogni
              fold TUTTO si stima sul solo training esterno: vocabolari del
              one-hot, mediane, scaling, penalita', stability selection. Il pool
              del fold si valuta sul fold esterno lasciato fuori. Misura quanto
              vale la PROCEDURA di selezione e quanto e' stabile fra campioni
              diversi.
  pool finale la stessa procedura su tutto lo sviluppo: e' il pool per il QUBO.

STABILITY SELECTION
-------------------
Meinshausen & Buhlmann (2010), con sottocampioni a coppie complementari (Shah &
Samworth 2013): N_PAIRS volte i pazienti del training si dividono a caso in due
meta' disgiunte e LASSO (regressione logistica L1) si stima su ciascuna. La
frequenza di selezione di una colonna e' la quota di stime in cui il suo
coefficiente e' diverso da zero. La penalita' e' calibrata sul training perche'
una stima su meta' campione tenga in media circa Q_TARGET colonne (media su una
coppia complementare, griglia di C con passo ~12%: stesso q in ogni fold e nel
pool finale). Il pool sono le colonne con frequenza >= PI_THR, al massimo K_MAX,
ordinate per frequenza.

VARIANTI
--------
  primaria      regole 1-8
  processo_B    + i 15 codici esclusi da R3 per definizione (giudizio)
  processo_AB   + tutti i 33 codici esclusi da R3
  non_valutato  i valori "non eseguito / non applicabile" restano come colonne
  grezzo        controllo negativo: tutti i 136 codici sopra l'80%, grezzi

    python src/lasso_pool.py                          # primaria
    python src/lasso_pool.py --varianti tutte --jobs 6
"""

from __future__ import annotations

import argparse
import json
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")

CANDIDATI = Path("data/raw/lasso_pool/candidati.csv")
TESTUALI = Path("data/raw/lasso_grezzo/testuali_60.csv")
GREZZI_NUM = Path("data/raw/lasso_grezzo/numerici_76.csv")
DATASET_V5 = Path("data/processed/icu_dataset_v5.csv")
SPLIT = Path("data/processed/split_v4.csv")
REGOLA3 = Path("reports/regola3_classificazione.csv")
SPEC_V5 = Path("reports/feature_spec.csv")
OUT = Path("reports/lasso_pool")

SEED = 2026
MIN_FREQ = 0.01                 # R8: valori presenti in almeno l'1% del training
PLACEHOLDERS = {"not applicable", "not assessed", "n/a", "---"}  # non eseguito
CONTEXT_CAT = ["admission_type", "admission_location", "first_careunit"]


def leggi_testuali(percorso: Path = TESTUALI) -> pd.DataFrame:
    """I campi testuali come sono scritti. Per pandas "None", "NA", "N/A", "NULL" e simili sono celle mancanti
    anche con dtype=str, ma in MIMIC-IV sono risposte: "None" in Edema Location o Ectopy Type 1 vuol dire
    nessun edema, nessuna extrasistole. Mancante e' solo la cella vuota (25/11/2026)."""
    txt = pd.read_csv(percorso, dtype=str, keep_default_na=False, na_values=[""])
    txt["stay_id"] = txt.stay_id.astype(int)
    return txt
# Passo ~12%: con 16 valori (passo 47%) il q ottenuto andava da 48 a 70.
C_GRID = np.logspace(-3.5, -1.5, 41)
VARIANTI = ["primaria", "processo_B", "processo_AB", "non_valutato", "grezzo"]


def log(msg: str) -> None:
    print(msg, flush=True)


# ---------------------------------------------------------------------------
# Dati
# ---------------------------------------------------------------------------

def load(candidati: Path, grezzo: bool = False) -> tuple[pd.DataFrame, dict]:
    """Righe di sviluppo con candidati e testuali. Il pool grezzo (numerici_76.csv) serve solo alla variante
    "grezzo", esplorativa e non usata nella tesi: si legge solo con grezzo=True (02/12/2026)."""
    split = pd.read_csv(SPLIT)[["stay_id", "set"]]
    dev_ids = set(split.loc[split.set == "sviluppo", "stay_id"])
    spec = pd.read_csv(SPEC_V5)
    regole_v5 = list(spec[spec.in_pool == 1].feature)
    base = pd.read_csv(DATASET_V5, usecols=["stay_id", "subject_id", "target"] + regole_v5)
    base = base[base.stay_id.isin(dev_ids)]           # il test si scarta qui
    # Il pool delle regole v5 serve solo da riferimento: prefisso per non
    # confondere le sue colonne (es. age) con quelle dei candidati.
    base = base.rename(columns={c: f"v5_{c}" for c in regole_v5})
    regole_v5 = [f"v5_{c}" for c in regole_v5]
    cand = pd.read_csv(candidati)
    txt = leggi_testuali()
    d = base.merge(cand, on="stay_id").merge(txt, on="stay_id")
    if grezzo:
        raw = pd.read_csv(GREZZI_NUM).add_prefix("g_").rename(columns={"g_stay_id": "stay_id"})
        d = d.merge(raw, on="stay_id")
    d = d.sort_values("stay_id").reset_index(drop=True)
    assert d.stay_id.isin(dev_ids).all() and len(d) == len(base), "righe di sviluppo perse"
    r3 = pd.read_csv(REGOLA3)
    return d, dict(r3=r3, regole_v5=regole_v5)


def labels(r3: pd.DataFrame) -> dict[int, str]:
    return dict(zip(r3.itemid, r3.label))


def label_of(col: str, lab: dict[int, str]) -> str:
    for pre in ("x_min_", "x_max_", "g_min_", "g_max_", "min_", "max_", "mean_"):
        if col.startswith(pre):
            stat = pre.strip("_").split("_")[-1]
            return f"{lab.get(int(col[len(pre):]), col)} ({stat})"
    if col.startswith("txt_"):
        iid, v = col[4:].split("=", 1)
        return f"{lab.get(int(iid), iid)} = {v}"
    if "=" in col:
        field, v = col.split("=", 1)
        return f"{field} = {v}"
    return {"age": "eta'", "gender_m": "sesso maschile"}.get(col, col)


def variant_spec(name: str, d: pd.DataFrame, r3: pd.DataFrame) -> dict:
    """Colonne numeriche, codici testuali e trattamento dei segnaposto."""
    esce = r3[r3.regola3 == "esce"]
    grp_b = esce[esce.base == "definizione"]
    grp_ab = esce
    txt_ok = set(r3[(r3.tipo == "testuale") & (r3.regola3 == "entra")].itemid)
    num_main = [c for c in d.columns if c.startswith(("min_", "max_", "mean_"))]

    def extra_num(g):
        ids = set(g[g.tipo == "numerico"].itemid)
        return [c for c in d.columns if c.startswith(("x_min_", "x_max_"))
                and int(c.split("_")[-1]) in ids]

    def txt_cols(ids):
        return [c for c in d.columns if c.startswith("txt_") and int(c[4:]) in ids]

    spec = dict(num=num_main, txt=txt_cols(txt_ok), placeholders_missing=True,
                winsor=False)
    if name == "processo_B":
        spec.update(num=num_main + extra_num(grp_b),
                    txt=txt_cols(txt_ok | set(grp_b[grp_b.tipo == "testuale"].itemid)))
    elif name == "processo_AB":
        spec.update(num=num_main + extra_num(grp_ab),
                    txt=txt_cols(txt_ok | set(grp_ab[grp_ab.tipo == "testuale"].itemid)))
    elif name == "non_valutato":
        spec.update(placeholders_missing=False)
    elif name == "grezzo":
        spec.update(num=[c for c in d.columns if c.startswith(("g_min_", "g_max_"))],
                    txt=[c for c in d.columns if c.startswith("txt_")],
                    placeholders_missing=False, winsor=True)
    return spec


class Tokens:
    """Coppie (riga, valore) per il one-hot, un valore per registrazione.

    Il testo e' normalizzato (spazi, maiuscole): valori che differiscono solo
    per questo sono lo stesso valore. L'etichetta e' la prima forma trovata."""

    def __init__(self, d: pd.DataFrame, cols: list[str], drop_placeholders: bool):
        frames = []
        for c in cols:
            parts = d[c].fillna("").astype(str).str.split("|").explode().str.strip()
            parts = parts[parts != ""]
            norm = parts.str.lower()
            if drop_placeholders:
                keep = ~norm.isin(PLACEHOLDERS)
                parts, norm = parts[keep], norm[keep]
            frames.append(pd.DataFrame({"r": parts.index.values, "key": c + "=" + norm.values,
                                        "shown": c + "=" + parts.values}))
        f = (pd.concat(frames, ignore_index=True) if frames
             else pd.DataFrame({"r": [], "key": [], "shown": []}))
        shown = f.drop_duplicates("key").set_index("key").shown
        f = f.drop_duplicates(["r", "key"])
        cat = pd.Categorical(f.key)
        self.rows = f.r.values.astype(np.int64)
        self.codes = cat.codes.astype(np.int64)
        self.names = [shown[k] for k in cat.categories]

    def matrix(self, n_rows: int, train_idx: np.ndarray) -> tuple[np.ndarray, list[str]]:
        in_tr = np.isin(self.rows, train_idx)
        counts = np.bincount(self.codes[in_tr], minlength=len(self.names))
        vocab = np.flatnonzero(counts >= MIN_FREQ * len(train_idx))
        newpos = np.full(len(self.names), -1)
        newpos[vocab] = np.arange(len(vocab))
        X = np.zeros((n_rows, len(vocab)))
        m = newpos[self.codes] >= 0
        X[self.rows[m], newpos[self.codes[m]]] = 1.0
        return X, [self.names[j] for j in vocab]


class Prep:
    """Tutte le trasformazioni stimate sul solo training."""

    def __init__(self, d: pd.DataFrame, spec: dict):
        self.d, self.spec = d, spec
        self.txt = Tokens(d, spec["txt"], spec["placeholders_missing"])
        self.ctx = Tokens(d, CONTEXT_CAT, False)
        self.base_num = pd.DataFrame({
            **{c: d[c].astype(float) for c in spec["num"]},
            "age": d["age"].astype(float),
            "gender_m": (d["gender"] == "M").astype(float)})

    def fit_transform(self, train_idx: np.ndarray):
        num = self.base_num.copy()
        if self.spec["winsor"]:
            lo = num.iloc[train_idx].quantile(0.01)
            hi = num.iloc[train_idx].quantile(0.99)
            num = num.clip(lo, hi, axis=1)
        num = num.fillna(num.iloc[train_idx].median())
        Xt, nt = self.txt.matrix(len(self.d), train_idx)
        Xc, nc = self.ctx.matrix(len(self.d), train_idx)
        X = np.hstack([num.values, Xt, Xc])
        names = list(num.columns) + nt + nc
        mu, sd = X[train_idx].mean(axis=0), X[train_idx].std(axis=0)
        keep = sd > 0
        X = (X[:, keep] - mu[keep]) / sd[keep]
        X = np.nan_to_num(X)
        return np.ascontiguousarray(X), [n for n, k in zip(names, keep) if k]


# ---------------------------------------------------------------------------
# Stability selection
# ---------------------------------------------------------------------------

def fit_l1(X, y, idx, C):
    m = LogisticRegression(penalty="l1", solver="liblinear", C=C)
    m.fit(X[idx], y[idx])
    return m.coef_[0]


def halves(groups: np.ndarray, idx: np.ndarray, rng) -> tuple[np.ndarray, np.ndarray]:
    pats = np.unique(groups[idx])
    rng.shuffle(pats)
    in_a = np.isin(groups[idx], pats[: len(pats) // 2])
    return idx[in_a], idx[~in_a]


def calibrate(X, y, groups, idx, q, jobs, seed):
    """C con cui una stima su meta' campione sceglie in media ~q colonne.

    Il conteggio e' la media sulle due meta' di una coppia complementare."""
    a, b = halves(groups, idx, np.random.default_rng(seed))
    coefs = Parallel(n_jobs=jobs)(delayed(fit_l1)(X, y, h, C) for C in C_GRID for h in (a, b))
    counts = np.array([(np.abs(c) > 1e-8).sum() for c in coefs]).reshape(len(C_GRID), 2).mean(axis=1)
    j = int(np.argmin(np.abs(counts - q)))
    if j in (0, len(C_GRID) - 1):
        log(f"  attenzione: C al bordo della griglia ({C_GRID[j]:.1e}), q non raggiunto")
    return C_GRID[j], float(counts[j])


def stability(X, y, groups, idx, C, n_pairs, jobs, seed):
    rng = np.random.default_rng(seed)
    parts = []
    for _ in range(n_pairs):
        a, b = halves(groups, idx, rng)
        parts += [a, b]
    coefs = np.array(Parallel(n_jobs=jobs)(delayed(fit_l1)(X, y, p, C) for p in parts))
    sel = np.abs(coefs) > 1e-8
    return sel.mean(axis=0), coefs.mean(axis=0), sel.sum(axis=1).mean()


def make_pool(names, freq, coef, pi, kmax):
    order = sorted(range(len(names)), key=lambda j: (-freq[j], -abs(coef[j])))
    return [names[j] for j in order if freq[j] >= pi][:kmax]


def auc_logistic(Xtr, ytr, Xte, yte):
    m = LogisticRegression(max_iter=3000).fit(Xtr, ytr)
    return roc_auc_score(yte, m.predict_proba(Xte)[:, 1])


def auc_rules(d, cols, tr, te, y):
    m = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                      LogisticRegression(max_iter=3000))
    m.fit(d.iloc[tr][cols], y[tr])
    return roc_auc_score(y[te], m.predict_proba(d.iloc[te][cols])[:, 1])


# ---------------------------------------------------------------------------

def run_variant(name, d, meta, args):
    t0 = time.time()
    spec = variant_spec(name, d, meta["r3"])
    prep = Prep(d, spec)
    y, groups = d.target.values, d.subject_id.values
    lab = labels(meta["r3"])
    log(f"\n=== {name}: {len(spec['num'])} numeriche, {len(spec['txt'])} codici testuali "
        f"+ contesto · {len(d):,} stay di sviluppo")

    outer = StratifiedGroupKFold(n_splits=args.outer, shuffle=True, random_state=SEED)
    fold_rows, fold_pools, all_names = [], [], set()
    for k, (tr, te) in enumerate(outer.split(d, y, groups)):
        X, names = prep.fit_transform(tr)
        all_names |= set(names)
        C, q_cal = calibrate(X, y, groups, tr, args.q, args.jobs, SEED + k)
        freq, coef, nsel = stability(X, y, groups, tr, C, args.pairs, args.jobs, SEED + 100 + k)
        pool = make_pool(names, freq, coef, args.pi, args.kmax)
        pj = [names.index(c) for c in pool]
        row = dict(fold=k, n_train=len(tr), n_test=len(te), candidati=len(names), C=C,
                   q_calibrazione=q_cal, selezionate_per_stima=round(float(nsel), 1),
                   sopra_soglia=int((freq >= args.pi).sum()), n_pool=len(pool),
                   auc_pool=auc_logistic(X[tr][:, pj], y[tr], X[te][:, pj], y[te]) if pj else np.nan,
                   auc_tutti=auc_logistic(X[tr], y[tr], X[te], y[te]),
                   auc_regole_v5=auc_rules(d, meta["regole_v5"], tr, te, y))
        fold_rows.append(row)
        fold_pools.append(dict(zip(names, freq)) | {"__pool__": pool})
        log(f"  fold {k}: {len(names)} candidati, C={C:.2e}, ~{nsel:.0f} scelte per stima, "
            f"{row['sopra_soglia']} sopra soglia, pool {len(pool)} · AUC pool {row['auc_pool']:.3f} · tutti {row['auc_tutti']:.3f} "
            f"· regole v5 {row['auc_regole_v5']:.3f} · {time.time() - t0:.0f} s")

    # Pool finale su tutto lo sviluppo.
    all_idx = np.arange(len(d))
    X, names = prep.fit_transform(all_idx)
    C, q_cal = calibrate(X, y, groups, all_idx, args.q, args.jobs, SEED + 50)
    freq, coef, nsel = stability(X, y, groups, all_idx, C, args.pairs, args.jobs, SEED + 500)
    pool = make_pool(names, freq, coef, args.pi, args.kmax)

    fr = pd.DataFrame({"colonna": names, "codice": [label_of(c, lab) for c in names],
                       "frequenza": freq, "coef_medio": coef})
    fr["fold_esterni_nel_pool"] = [sum(c in fp["__pool__"] for fp in fold_pools) for c in names]
    fr["frequenza_media_fold"] = [np.mean([fp.get(c, 0.0) for fp in fold_pools]) for c in names]
    fr["nel_pool"] = fr.colonna.isin(pool)
    fr = (fr.assign(_abs=fr.coef_medio.abs())
            .sort_values(["frequenza", "_abs"], ascending=False).drop(columns="_abs"))
    OUT.mkdir(parents=True, exist_ok=True)
    fr.round(4).to_csv(OUT / f"{name}_frequenze.csv", index=False)
    fr[fr.nel_pool].round(4).to_csv(OUT / f"{name}_pool.csv", index=False)
    nested = pd.DataFrame(fold_rows)
    nested.round(4).to_csv(OUT / f"{name}_nested.csv", index=False)

    pools = [set(fp["__pool__"]) for fp in fold_pools]
    jacc = [len(a & b) / len(a | b) for i, a in enumerate(pools) for b in pools[i + 1:] if a | b]
    summary = dict(variante=name, candidati_finali=len(names), C_finale=float(C),
                   q_calibrazione=q_cal, selezionate_per_stima=float(nsel),
                   sopra_soglia=int((freq >= args.pi).sum()), n_pool=len(pool),
                   auc_pool_media=float(nested.auc_pool.mean()), auc_pool_sd=float(nested.auc_pool.std()),
                   auc_tutti_media=float(nested.auc_tutti.mean()),
                   auc_regole_v5_media=float(nested.auc_regole_v5.mean()),
                   jaccard_pool_fra_fold=float(np.mean(jacc)) if jacc else None,
                   pool_stabili_in_tutti_i_fold=int((fr.nel_pool & (fr.fold_esterni_nel_pool == args.outer)).sum()),
                   secondi=round(time.time() - t0))
    (OUT / f"{name}_riepilogo.json").write_text(json.dumps(summary, indent=2))
    log(f"  FINALE {name}: ~{nsel:.0f} scelte per stima, {summary['sopra_soglia']} sopra soglia, "
        f"pool {len(pool)} su {len(names)} candidati · AUC nested pool "
        f"{summary['auc_pool_media']:.3f} ± {summary['auc_pool_sd']:.3f} · tutti "
        f"{summary['auc_tutti_media']:.3f} · regole v5 {summary['auc_regole_v5_media']:.3f} · "
        f"Jaccard fra fold {summary['jaccard_pool_fra_fold'] or float('nan'):.2f} · "
        f"{summary['secondi']} s")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--varianti", nargs="+", default=["primaria"])
    ap.add_argument("--candidati", type=Path, default=CANDIDATI)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--outer", type=int, default=5)
    ap.add_argument("--pairs", type=int, default=50, help="coppie complementari (stime = 2x)")
    ap.add_argument("--q", type=int, default=60, help="colonne scelte per stima, circa")
    ap.add_argument("--pi", type=float, default=0.6, help="soglia di frequenza")
    ap.add_argument("--kmax", type=int, default=40)
    args = ap.parse_args()
    varianti = VARIANTI if args.varianti == ["tutte"] else args.varianti

    d, meta = load(args.candidati, grezzo="grezzo" in varianti)
    log(f"sviluppo: {len(d):,} stay, {d.subject_id.nunique():,} pazienti; test mai letto")
    for v in varianti:
        run_variant(v, d, meta, args)
    # Riepilogo di tutte le varianti presenti, anche calcolate in corse diverse.
    rows = [json.loads((OUT / f"{v}_riepilogo.json").read_text())
            for v in VARIANTI if (OUT / f"{v}_riepilogo.json").exists()]
    pd.DataFrame(rows).to_csv(OUT / "riepilogo_varianti.csv", index=False)
    log(f"\nscritti i risultati in {OUT}/")


if __name__ == "__main__":
    main()
