"""Specifica delle feature categoriche, pool v5.

Non legge MIMIC-IV. Contiene le mappe di gravita' dei parametri non numerici
ammessi dal censimento categorico (sql/02_categorical_census.sql,
reports/categorical_triage.csv) e genera da quelle la SQL che li estrae:
come per src/build_feature_spec.py, dizionario ed estrazione non possono
divergere, perche' la seconda e' derivata dal primo.

DA DOVE VENGONO QUESTI CONCETTI
-------------------------------
Il censimento numerico contava solo cio' che ha un valore in `valuenum`. I
1.579 codici senza valore numerico sono stati misurati a parte: 82 stanno sopra
il 60% di copertura, e 75 di questi hanno un vocabolario chiuso (mediana 7
valori distinti). Gli 82 sono stati esaminati uno per uno con le stesse regole
del ramo numerico (numerazione v5, nell'ordine di applicazione;
il triage e' stato fatto alla soglia del 60%, prima del passaggio all'80%):

  R3 processo assistenziale, dispositivo, organizzazione    33 esclusi
  R7 stessa grandezza gia' rappresentata (sede, lato, lobo)   8
  R4 richiede la collaborazione del paziente                  8  (Speech, Commands Response inclusi)
  R7 due grandezze diverse nello stesso campo                 7  (skin_color incluso)
  gia' coperti (Braden, ritmo)                                2
  testo libero                                                1
  ammessi                                                    22 codici, 12 concetti

COME SI CODIFICA UNA SCALA NON NUMERICA (R7 estesa)
---------------------------------------------------
Una colonna per concetto, riassunta dal valore peggiore nella finestra, come
per i numeri. Il "peggiore" e' il livello piu' patologico osservato, su un
ordine dichiarato qui prima di guardare i dati:

  ordinale   livelli ordinati per gravita' -> intero, peggiore = massimo
  binaria    insieme patologico dichiarato -> 1 se osservato almeno una volta
  due code   quando la direzione patologica non e' unica (diametro pupillare,
             peristalsi), come sodio, temperatura e fosforo nel ramo numerico
  conteggio  per i reperti non ordinabili fra loro (suoni polmonari): quanti
             lobi hanno un reperto patologico, 0-4

Niente one-hot: una variabile a 26 livelli diventerebbe 26 colonne
mutuamente esclusive, che il termine di ridondanza del QUBO leggerebbe come
ridondanza clinica quando e' solo aritmetica.

I valori che dichiarano l'impossibilita' della misura (`Surgical` per la
pupilla operata, `UTA` per il delirium non valutabile, `Not Applicable`,
`Other`) restano NULL invece di diventare un livello: una pupilla operata non
e' una pupilla grave, e' una pupilla non misurabile.

Ogni valore del vocabolario che non compare nella mappa diventa NULL. Per
questo sql/16_categorical_vocab_check.sql elenca tutti i valori osservati con
la loro sorte: prima di usare il dataset, nessun valore frequente deve
risultare NON MAPPATO.
"""

from __future__ import annotations

import csv
from pathlib import Path

# Stessa soglia R2 di src/build_feature_spec.py. Dalla v5 e' all'80%: i concetti
# sotto soglia restano estratti, con in_pool = 0 (edema 70,40%, delirium 76,84%).
# Il ramo categorico non entra nel pool del QUBO: serve solo come analisi di
# sensibilita' (src/build_modelling_dataset.py --with-categorical).
R2_THRESHOLD = 80.0

COHORT = "`tesi-503322.thesis_mimic.icu_cohort`"
DATASET = "tesi-503322.thesis_mimic"
CHART = "`physionet-data.mimiciv_3_1_icu.chartevents`"
N_COHORT = 74829

# ---------------------------------------------------------------------------
# Il dizionario. Una voce per concetto.
#
#   itemids     i codici di chartevents che lo registrano (sedi e lati inclusi)
#   levels      valore testuale (dopo TRIM) -> livello; assente = NULL
#   null_ok     valori che dichiarano la misura impossibile: NULL voluto
#   expr        espressione SQL alternativa a `levels` (su `value`)
#   outputs     (colonna, aggregazione) prodotte dal concetto
#   coverage    copertura del censimento; per i concetti su piu' codici e' il
#               massimo fra i codici, quindi un limite inferiore dell'unione
# ---------------------------------------------------------------------------
CONCEPTS: list[dict] = [
    dict(concept="lung_sounds", domain="Respiratory",
         itemids=[223986, 223988, 223987, 223989],
         expr="IF(value = 'Clear', 0, 1)",
         outputs=[("lung_sounds_abnormal_n", "LOBE_COUNT")],
         encoding="conteggio 0-4", coverage=99.76, is_treatment=0,
         reference="Semeiotica toracica. Nessuna scala pubblicata: si conta "
                   "l'estensione (lobi con reperto), non il tipo.",
         rationale="Crepitii, sibili, soffio bronchiale, murmure assente sono "
                   "malattie diverse e non si ordinano fra loro. Si codifica "
                   "quanti dei quattro lobi hanno avuto almeno un reperto diverso "
                   "da Clear nelle 24 ore. Refusi e spazi del vocabolario "
                   "(Pleural fricton, Tubular ) ricadono tutti nel patologico."),

    dict(concept="heart_rhythm", domain="Cardiovascular", itemids=[220048],
         expr=r"IF(REGEXP_CONTAINS(value, r'^(AF \(|A Flut)'), 1, 0)",
         outputs=[("af_any", "MAX")],
         encoding="binaria", coverage=99.63, is_treatment=0,
         reference="Fibrillazione atriale di nuova insorgenza in terapia "
                   "intensiva: riferimento prognostico DA INDIVIDUARE.",
         rationale="Dei 26 ritmi si tiene solo fibrillazione e flutter atriale. "
                   "Una binaria 'non sinusale' metterebbe la tachicardia sinusale "
                   "accanto all'asistolia, e i ritmi da pacemaker descrivono il "
                   "dispositivo (R3)."),

    dict(concept="bowel_sounds", domain="Gastrointestinal", itemids=[224004],
         levels={"Absent": 0, "Hypoactive": 1, "Present": 2, "Hyperactive": 3},
         outputs=[("bowel_sounds_min", "MIN"), ("bowel_sounds_max", "MAX")],
         encoding="due code", coverage=99.53, is_treatment=0,
         reference="Semeiotica addominale classica. Nessuna scala pubblicata "
                   "dei suoni intestinali: ordine dichiarato come tale.",
         rationale="Scala della motilita': assente e ipoattiva da un lato "
                   "(ileo), iperattiva dall'altro (ostruzione iniziale). Due "
                   "code, come il sodio."),

    dict(concept="o2_device", domain="Respiratory", itemids=[226732],
         levels={"None": 0,
                 "Nasal cannula": 1, "Oxymizer": 1, "Face tent": 1,
                 "Aerosol-cool": 1, "Medium conc mask": 1, "Non-rebreather": 1,
                 "Venti mask": 1, "Ultrasonic neb": 1,
                 "Trach mask": 1, "T-piece": 1,
                 "High flow nasal cannula": 2, "High flow neb": 2,
                 "CPAP mask": 2, "Bipap mask": 2,
                 "Endotracheal tube": 3, "Tracheostomy tube": 3},
         null_ok=["Other", "Vapomist"],
         outputs=[("o2_device_max", "MAX")],
         encoding="ordinale 0-3", coverage=98.61, is_treatment=1,
         reference="WHO Clinical Progression Scale, Marshall et al., Lancet "
                   "Infect Dis 2020;20:e192-7 (VERIFICATA). Livelli 4, 5, 6, 7+.",
         rationale="Scala del supporto respiratorio ancorata alla WHO: nessun "
                   "ossigeno, maschera o cannule, alti flussi o NIV allo stesso "
                   "gradino, intubazione. Trach mask e T-piece sono vie aeree "
                   "artificiali in respiro spontaneo con ossigeno supplementare: "
                   "livello 1 secondo la logica WHO. Tracheostomy tube sta al "
                   "livello 3 con il tubo endotracheale: registra la via aerea "
                   "invasiva, mentre la ventilazione e' misurata da "
                   "vent_invasive_any. Vapomist (4 stay) resta NULL come Other: "
                   "non classificabile con certezza. Decisione del clinico, "
                   "quindi is_treatment = 1, come o2_flow_max."),

    dict(concept="tracheostomy", domain="Respiratory", itemids=[226732],
         expr="IF(value IN ('Trach mask', 'Tracheostomy tube'), 1, 0)",
         outputs=[("tracheostomy_any", "MAX")],
         encoding="binaria", coverage=98.61, is_treatment=1,
         reference="Tracheostomia come marcatore di ventilazione prolungata: "
                   "riferimento DA INDIVIDUARE.",
         rationale="Asse diverso dal supporto acuto: nelle prime 24 ore una "
                   "tracheostomia e' quasi sempre preesistente, e dice che il "
                   "paziente ha gia' avuto un'insufficienza respiratoria "
                   "prolungata. Tenuta fuori dalla scala per R7. T-piece non "
                   "conta: si usa anche sul tubo endotracheale."),

    dict(concept="peripheral_pulses", domain="Cardiovascular",
         itemids=[223934, 223943, 223935, 223947, 223936, 223948],
         levels={"Easily Palpable": 0, "Strong/Palpable": 0, "Weak Palpable": 1,
                 "Difficult to Palpate": 2, "Doppler": 3, "Absent": 4},
         null_ok=["Not Applicable"],
         outputs=[("peripheral_pulses_max", "MAX")],
         encoding="ordinale 0-4", coverage=98.47, is_treatment=0,
         reference="Scala dei polsi periferici 0-4+: DA VERIFICARE.",
         rationale="Sei sedi (pedidio, tibiale posteriore, radiale, due lati) "
                   "sono lo stesso concetto (R7): conta la peggiore. Easily "
                   "Palpable e Strong/Palpable sono lo stesso livello, scritto con "
                   "due vocabolari in periodi diversi."),

    dict(concept="cough_effort", domain="Respiratory", itemids=[223991],
         levels={"Strong": 0, "Weak": 1, "None": 2},
         outputs=[("cough_effort_max", "MAX")],
         encoding="ordinale 0-2", coverage=93.74, is_treatment=0,
         reference="Forza della tosse come predittore di fallimento "
                   "dell'estubazione: riferimento DA INDIVIDUARE.",
         rationale="Efficacia della clearance delle vie aeree. Da dichiarare: "
                   "in un paziente sedato 'None' riflette anche la sedazione, "
                   "che il pool rappresenta gia' con rass e gcs."),

    dict(concept="pupil_size", domain="Neurological", itemids=[223907, 224733],
         levels={"Pinpoint": 1, "2mm": 2, "3mm": 3, "4mm": 4, "5mm": 5,
                 "6mm": 6, "7mm": 7, "Fully Dilated": 8},
         null_ok=["Surgical"],
         outputs=[("pupil_size_min", "MIN"), ("pupil_size_max", "MAX")],
         encoding="due code", coverage=90.25, is_treatment=0,
         reference="Esame neurologico. Il diametro e' una scala fisica in mm; "
                   "entrambi gli estremi sono patologici.",
         rationale="Miosi puntiforme e midriasi fissa sono due patologie "
                   "opposte: due code. Surgical e' una pupilla operata, non "
                   "misurabile: NULL. Fortemente ridondante con pupil_response "
                   "(R6 la tiene)."),

    dict(concept="pupil_response", domain="Neurological", itemids=[227121, 227288],
         levels={"Brisk": 0, "Sluggish": 1, "Non-reactive": 2},
         outputs=[("pupil_response_max", "MAX")],
         encoding="ordinale 0-2", coverage=89.87, is_treatment=0,
         reference="Riflesso fotomotore, componente dei riflessi del tronco nel "
                   "FOUR score (Wijdicks et al., Ann Neurol 2005): DA VERIFICARE.",
         rationale="Pronta, torpida, assente. Il peggiore dei due occhi."),

    dict(concept="capillary_refill", domain="Cardiovascular",
         itemids=[223951, 224308],
         levels={"Normal <3 Seconds": 0, "Abnormal >3 Seconds": 1},
         outputs=[("capillary_refill_max", "MAX")],
         encoding="binaria", coverage=82.10, is_treatment=0,
         reference="Soglia dei 3 secondi (ANDROMEDA-SHOCK, Hernandez et al., "
                   "JAMA 2019): DA VERIFICARE.",
         rationale="Perfusione periferica. L'ordine e' gia' nel valore."),

    dict(concept="delirium", domain="Neurological", itemids=[228332],
         levels={"Negative": 0, "Positive": 1},
         null_ok=["UTA"],
         outputs=[("delirium_any", "MAX")],
         encoding="binaria", coverage=76.84, is_treatment=0,
         reference="CAM-ICU (Ely et al., JAMA 2001): DA VERIFICARE.",
         rationale="CAM-ICU positivo almeno una volta. UTA, non valutabile, "
                   "resta NULL invece di diventare un negativo."),

    dict(concept="edema", domain="Renal", itemids=[224862],
         levels={"None": 0, "2 mm": 1, "4 mm": 2, "6 mm": 3, "8 mm": 4,
                 "Anasarca": 5},
         outputs=[("edema_max", "MAX")],
         encoding="ordinale 0-5", coverage=70.40, is_treatment=0,
         reference="Scala del pitting edema 1+-4+: DA VERIFICARE.",
         rationale="Profondita' della fovea, fino all'anasarca: sovraccarico "
                   "di volume. Letto con fluid_input_24h e urine_output_24h."),
]


def all_itemids() -> list[int]:
    return sorted({i for c in CONCEPTS for i in c["itemids"]})


def level_expr(c: dict) -> str:
    if "expr" in c:
        return c["expr"]
    whens = "\n".join(f"        WHEN '{v}' THEN {n}" for v, n in c["levels"].items())
    return f"CASE value\n{whens}\n        ELSE NULL\n      END"


def columns() -> list[tuple[str, str, dict]]:
    return [(col, agg, c) for c in CONCEPTS for col, agg in c["outputs"]]


def validate() -> None:
    cols = [col for col, _, _ in columns()]
    assert len(cols) == len(set(cols)), "colonne duplicate"
    for c in CONCEPTS:
        assert c.get("rationale") and c.get("reference"), c["concept"]
        assert ("expr" in c) != ("levels" in c), f"{c['concept']}: levels o expr"
        for v in c.get("null_ok", []):
            assert v not in c.get("levels", {}), f"{c['concept']}: {v} doppio"
        if c["encoding"] == "due code":
            aggs = sorted(a for _, a in c["outputs"])
            assert aggs == ["MAX", "MIN"], f"{c['concept']}: due code senza MIN/MAX"
    print(f"specifica categorica valida: {len(CONCEPTS)} concetti, {len(cols)} colonne")


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------
HEADER = ("-- Generata da src/build_categorical_spec.py. Non modificare a mano:\n"
          "-- cambiare le mappe nello script e rigenerare.\n\n")


def sql_staging() -> str:
    ids = ", ".join(str(i) for i in all_itemids())
    return HEADER + f"""-- Parametri CATEGORICI del pool v4: STAGING, finestra [intime, intime + 24h).
--
-- Una sola scansione di chartevents per i {len(all_itemids())} codici, valore testuale
-- ripulito dagli spazi, orario conservato. Si esegue una volta: le mappe di
-- gravita' si applicano dopo, in sql/17, senza riscansionare.
--
-- COSTO: una scansione di chartevents, come sql/10_chart_staging_24h.sql.

CREATE OR REPLACE TABLE `{DATASET}.cat_staging_24h` AS
SELECT
  ce.stay_id,
  ce.itemid,
  CAST(ce.charttime AS DATETIME) AS charttime,
  TRIM(ce.value) AS value
FROM {CHART} AS ce
INNER JOIN {COHORT} AS co ON ce.stay_id = co.stay_id
WHERE ce.itemid IN ({ids})
  AND ce.value IS NOT NULL
  AND CAST(ce.charttime AS DATETIME) >= CAST(co.intime AS DATETIME)
  AND CAST(ce.charttime AS DATETIME) <
      DATETIME_ADD(CAST(co.intime AS DATETIME), INTERVAL 24 HOUR);
"""


def sql_assemble() -> str:
    ids = ", ".join(str(i) for i in all_itemids())
    mapped = "\n  UNION ALL\n".join(
        f"  SELECT stay_id, '{c['concept']}' AS concept, itemid,\n"
        f"      {level_expr(c)} AS level\n"
        f"  FROM staging WHERE itemid IN ({', '.join(str(i) for i in c['itemids'])})"
        for c in CONCEPTS)

    aggs = []
    for col, agg, c in columns():
        if agg == "LOBE_COUNT":
            continue
        aggs.append(f"    {agg}(IF(concept = '{c['concept']}', level, NULL)) AS {col}")
    out_cols = ",\n  ".join(
        f"lung.{col}" if agg == "LOBE_COUNT" else f"agg.{col}"
        for col, agg, _ in columns())

    return HEADER + f"""-- Parametri CATEGORICI del pool v4: ASSEMBLAGGIO.
--
-- Legge la tabella di staging di sql/15 (non riscansiona chartevents), applica
-- le mappe di gravita' e tiene il valore peggiore: una riga per stay.
-- L'ultimo SELECT va scaricato come CSV in data/raw/icu_categorical_24h.csv.

CREATE OR REPLACE TABLE `{DATASET}.icu_categorical_24h` AS
WITH staging AS (
  SELECT stay_id, itemid, value FROM `{DATASET}.cat_staging_24h`
),
mapped AS (
{mapped}
),
agg AS (
  SELECT
    stay_id,
{",\n".join(aggs)}
  FROM mapped
  GROUP BY stay_id
),
-- Suoni polmonari: prima il peggiore per lobo, poi quanti lobi sono patologici.
lobes AS (
  SELECT stay_id, itemid, MAX(level) AS abnormal
  FROM mapped
  WHERE concept = 'lung_sounds' AND level IS NOT NULL
  GROUP BY stay_id, itemid
),
lung AS (
  SELECT stay_id, SUM(abnormal) AS lung_sounds_abnormal_n
  FROM lobes
  GROUP BY stay_id
)
SELECT
  co.stay_id,
  {out_cols}
FROM {COHORT} AS co
LEFT JOIN agg  USING (stay_id)
LEFT JOIN lung USING (stay_id);


SELECT * FROM `{DATASET}.icu_categorical_24h` ORDER BY stay_id;
"""


def sql_vocab() -> str:
    cases = []
    mapped_ids = {i for c in CONCEPTS if "levels" in c for i in c["itemids"]}
    for c in CONCEPTS:
        if "levels" not in c:
            continue
        ids = ", ".join(str(i) for i in c["itemids"])
        known = ", ".join(f"'{v}'" for v in c["levels"])
        cases.append(f"    WHEN itemid IN ({ids}) AND value IN ({known}) THEN 'mappato'")
        if c.get("null_ok"):
            nul = ", ".join(f"'{v}'" for v in c["null_ok"])
            cases.append(f"    WHEN itemid IN ({ids}) AND value IN ({nul}) THEN 'NULL dichiarato'")
    for c in CONCEPTS:
        rule_ids = [i for i in c["itemids"] if i not in mapped_ids]
        if "expr" in c and rule_ids:
            ids = ", ".join(str(i) for i in rule_ids)
            cases.append(f"    WHEN itemid IN ({ids}) THEN 'mappato da regola'")
    return HEADER + f"""-- Controllo del vocabolario: ogni valore osservato nella finestra, con la
-- sua sorte nella mappa. Da eseguire DOPO sql/15_categorical_staging_24h.sql (legge la
-- tabella di staging, quindi non riscansiona chartevents).
--
-- Nessun valore frequente deve risultare NON MAPPATO: se succede, la mappa in
-- src/build_categorical_spec.py va completata e la SQL rigenerata.
-- Scaricare come CSV in reports/categorical_vocab_check.csv.

SELECT
  itemid,
  value,
  COUNT(*)                AS n_righe,
  COUNT(DISTINCT stay_id) AS n_stay,
  CASE
{chr(10).join(cases)}
    ELSE 'NON MAPPATO'
  END AS sorte
FROM `{DATASET}.cat_staging_24h`
GROUP BY itemid, value
ORDER BY itemid, n_stay DESC;
"""


def write_spec(path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["feature", "domain", "clinical_concept", "source_table", "itemids",
                    "encoding", "aggregation", "levels", "null_values",
                    "coverage_census_pct", "in_pool", "is_treatment",
                    "reference", "rationale"])
        for col, agg, c in columns():
            levels = ("; ".join(f"{v}={n}" for v, n in c["levels"].items())
                      if "levels" in c else c["expr"])
            w.writerow([col, c["domain"], c["concept"], "chartevents",
                        " ".join(str(i) for i in c["itemids"]), c["encoding"],
                        agg, levels, "; ".join(c.get("null_ok", [])),
                        c["coverage"], int(c["coverage"] >= R2_THRESHOLD), c["is_treatment"],
                        c["reference"], c["rationale"]])
    print(f"scritto {path}")


def main() -> None:
    validate()
    Path("sql/15_categorical_staging_24h.sql").write_text(sql_staging(), encoding="utf-8")
    print("scritto sql/15_categorical_staging_24h.sql")
    Path("sql/16_categorical_vocab_check.sql").write_text(sql_vocab(), encoding="utf-8")
    print("scritto sql/16_categorical_vocab_check.sql")
    Path("sql/17_categorical_assemble_24h.sql").write_text(sql_assemble(), encoding="utf-8")
    print("scritto sql/17_categorical_assemble_24h.sql")
    write_spec(Path("reports/categorical_spec.csv"))


if __name__ == "__main__":
    main()
