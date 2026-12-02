"""Genera sql/30_candidati_lasso.sql: l'estrazione dei candidati numerici e del
contesto per lo screening LASSO, secondo le regole 1-8 (2026-09-22).

  R1  finestra [intime, intime + 24h), coorte icu_cohort
  R2  solo codici con copertura >= 80% (reports/regola3_classificazione.csv)
  R3  solo codici che descrivono il paziente; gli esclusi sono estratti a parte
      (prefisso x_) per le analisi di sensibilita'
  R4  esami dal laboratorio, mai dalla copia in cartella ICU
  R5  contesto: eta', sesso, tipo di ricovero, provenienza, primo reparto
  R6  valori impossibili: intervalli di MIMIC-Extract (Wang et al. 2020; la
      tabella e' identica a quella di Harutyunyan et al. 2019), sui codici a cui
      MIMIC-Extract li applica: fuori dalle soglie di outlier -> mancante, fra
      outlier e validita' -> riportato al limite valido. Scale, GCS compreso:
      intervallo della scala. Esami a cui MIMIC-Extract non applica limiti,
      PT compreso (opzione B, 22/09): solo valori > 0, come mimic-code
      (chemistry, complete_blood_count: "lab values cannot be 0 and cannot be
      negative"). Verifica codice per codice: src/verifica_limiti.py.
      GCS verbale "No Response-ETT" -> mancante.
  R7  vitali: minimo, media e massimo (mimic-code first_day_vitalsign); esami e
      scale: minimo e massimo (mimic-code first_day_lab)

I testuali (R8) non sono qui: si leggono da sql/21_lasso_grezzo_60_testuali.sql,
che contiene i valori grezzi di tutti i 60 codici; la codifica e' in Python.

    python src/build_lasso_sql.py
"""

from __future__ import annotations

from pathlib import Path

OUT = Path("sql/30_candidati_lasso.sql")
DATASET = "tesi-503322.thesis_mimic"
ICU = "physionet-data.mimiciv_3_1_icu"
HOSP = "physionet-data.mimiciv_3_1_hosp"

# itemid: (nome, outlier basso, valido basso, valido alto, outlier alto, fonte)
ME = "MIMIC-Extract"
RANGES = {
    # parametri vitali (cartella ICU)
    220045: ("frequenza cardiaca", 0, 0, 350, 390, ME),
    220179: ("pressione sistolica NI", 0, 0, 375, 375, ME),
    220180: ("pressione diastolica NI", 0, 0, 375, 375, ME),
    220181: ("pressione media NI", 0, 14, 330, 375, ME),
    220210: ("frequenza respiratoria", 0, 0, 300, 330, ME),
    220277: ("SpO2", 0, 0, 100, 150, ME),
    223761: ("temperatura (convertita in gradi C)", 14.2, 26, 45, 47, ME),
    # GCS: intervallo della scala (Teasdale e Jennett 1974). Coincide con la
    # tabella di MIMIC-Extract, che pero' non estrae le componenti del GCS
    # (STATUS "verify" nella sua mappa).
    220739: ("GCS apertura occhi", 1, 1, 4, 4, "scala"),
    223900: ("GCS risposta verbale", 1, 1, 5, 5, "scala"),
    223901: ("GCS risposta motoria", 1, 1, 6, 6, "scala"),
    # scale: intervallo della scala
    228096: ("RASS", -5, -5, 4, 4, "scala"),
    224054: ("Braden percezione sensoriale", 1, 1, 4, 4, "scala"),
    224055: ("Braden umidita'", 1, 1, 4, 4, "scala"),
    224056: ("Braden attivita'", 1, 1, 4, 4, "scala"),
    224057: ("Braden mobilita'", 1, 1, 4, 4, "scala"),
    224058: ("Braden nutrizione", 1, 1, 4, 4, "scala"),
    224059: ("Braden frizione", 1, 1, 3, 3, "scala"),
    227341: ("Morse cadute precedenti", 0, 0, 25, 25, "scala"),
    227342: ("Morse diagnosi secondaria", 0, 0, 15, 15, "scala"),
    227343: ("Morse ausilio", 0, 0, 30, 30, "scala"),
    227345: ("Morse andatura", 0, 0, 20, 20, "scala"),
    227346: ("Morse stato mentale", 0, 0, 15, 15, "scala"),
    # laboratorio coperto da MIMIC-Extract
    50931: ("glucosio", 0, 33, 2000, 2200, ME),
    50983: ("sodio", 0, 50, 225, 250, ME),
    50971: ("potassio", 0, 0, 12, 15, ME),
    50902: ("cloro", 0, 50, 175, 200, ME),
    50882: ("bicarbonato", 0, 0, 60, 66, ME),
    50912: ("creatinina", 0, 0.1, 60, 66, ME),
    51006: ("azotemia", 0, 0, 250, 275, ME),
    50960: ("magnesio", 0, 0, 20, 22, ME),
    50970: ("fosforo", 0, 0.5, 20, 22, ME),
    51222: ("emoglobina", 0, 0, 25, 30, ME),
    51221: ("ematocrito", 0, 0, 75, 100, ME),
    51265: ("piastrine", 0, 0, 2000, 2200, ME),
    51301: ("globuli bianchi", 0, 0, 1000, 1100, ME),
    50868: ("anion gap", 0, 5, 50, 55, ME),
    51275: ("PTT", 0, 18.8, 150, 150, ME),
    # laboratorio senza limiti in MIMIC-Extract: solo valori positivi.
    # PT: la tabella ha una riga "Prothrombin time" (in secondi), ma la mappa di
    # MIMIC-Extract chiama il codice "Prothrombin time PT" e il loro programma
    # non la applica. Si segue il programma (opzione B, decisa il 22/09).
    51274: ("PT", None, None, None, None, "> 0"),
    50893: ("calcio totale", None, None, None, None, "> 0"),
    51279: ("globuli rossi", None, None, None, None, "> 0"),
    51250: ("MCV", None, None, None, None, "> 0"),
    51248: ("MCH", None, None, None, None, "> 0"),
    51249: ("MCHC", None, None, None, None, "> 0"),
    51277: ("RDW", None, None, None, None, "> 0"),
    51237: ("INR", None, None, None, None, "> 0"),
    # esclusi da R3, estratti solo per le sensibilita': intervalli del
    # parametro corrispondente, o della scala
    220046: ("allarme FC alto", 0, 0, 350, 390, ME + " (FC)"),
    220047: ("allarme FC basso", 0, 0, 350, 390, ME + " (FC)"),
    223769: ("allarme SpO2 alto", 0, 0, 100, 150, ME + " (SpO2)"),
    223770: ("allarme SpO2 basso", 0, 0, 100, 150, ME + " (SpO2)"),
    226253: ("soglia desaturazione SpO2", 0, 0, 100, 150, ME + " (SpO2)"),
    224161: ("allarme FR alto", 0, 0, 300, 330, ME + " (FR)"),
    224162: ("allarme FR basso", 0, 0, 300, 330, ME + " (FR)"),
    223751: ("allarme pressione alto", 0, 0, 375, 375, ME + " (PAS)"),
    223752: ("allarme pressione basso", 0, 0, 375, 375, ME + " (PAS)"),
    224641: ("allarmi attivi", 0, 0, 1, 1, "indicatore 0/1"),
    224168: ("parametri controllati", 0, 0, 1, 1, "indicatore 0/1"),
    228299: ("Goal RASS", -5, -5, 4, 4, "scala"),
    227344: ("Morse accesso venoso", 0, 0, 20, 20, "scala"),
}

CHART_MAIN = [220045, 220179, 220180, 220181, 220210, 220277, 223761,
              220739, 223900, 223901, 228096,
              224054, 224055, 224056, 224057, 224058, 224059,
              227341, 227342, 227343, 227345, 227346]
LAB_MAIN = [50902, 50983, 50912, 51006, 50882, 50971, 50868, 50931, 50960,
            50970, 50893, 51221, 51265, 51301, 51222, 51250, 51279, 51249,
            51248, 51277, 51274, 51237, 51275]
VITALS_MEAN = [220045, 220179, 220180, 220181, 220210, 220277, 223761]
CHART_EXTRA = [224641, 220046, 220047, 223770, 224168, 223769, 224161,
               224162, 226253, 223752, 223751, 228299, 227344]


def _num(x):
    return "CAST(NULL AS FLOAT64)" if x is None else f"{float(x)}"


def build(storetime: bool = False) -> str:
    """storetime=False: la query di settembre (sql/30), identica. storetime=True: rifacimento del 25/11/2026 per il
    punto 03 della revisione (sql/45): un valore conta solo se e' anche registrato in cartella entro l'ora 24
    (storetime < ingresso + 24 h; storetime mancante = non disponibile), e la coorte si ricostruisce da icustays
    perche' la tabella icu_cohort su BigQuery non c'e' piu' (stesse 74.829 permanenze, come sql/40-44)."""
    assert len(CHART_MAIN) == 22 and len(LAB_MAIN) == 23 and len(CHART_EXTRA) == 13
    assert set(CHART_MAIN + LAB_MAIN + CHART_EXTRA) == set(RANGES)
    chart_ids = CHART_MAIN + CHART_EXTRA

    # la virgola va prima del commento, altrimenti finisce commentata
    rng_rows = []
    for i, (iid, (name, olo, vlo, vhi, ohi, src)) in enumerate(RANGES.items()):
        sep = "," if i < len(RANGES) - 1 else ""
        rng_rows.append(
            f"    STRUCT({iid} AS itemid, {_num(olo)} AS out_lo, {_num(vlo)} AS val_lo, "
            f"{_num(vhi)} AS val_hi, {_num(ohi)} AS out_hi){sep}  -- {name} [{src}]")

    cols = []
    for iid in CHART_MAIN + LAB_MAIN:
        cols.append(f"  MIN(IF(c.itemid = {iid}, c.v, NULL)) AS min_{iid}")
        if iid in VITALS_MEAN:
            cols.append(f"  AVG(IF(c.itemid = {iid}, c.v, NULL)) AS mean_{iid}")
        cols.append(f"  MAX(IF(c.itemid = {iid}, c.v, NULL)) AS max_{iid}")
    for iid in CHART_EXTRA:
        cols.append(f"  MIN(IF(c.itemid = {iid}, c.v, NULL)) AS x_min_{iid}")
        cols.append(f"  MAX(IF(c.itemid = {iid}, c.v, NULL)) AS x_max_{iid}")

    if storetime:
        nota = ("--\n-- Rifacimento con storetime (25/11/2026, punto 03 della revisione): un valore conta solo se e' misurato\n"
                "-- nella finestra (charttime) E registrato entro l'ora 24 (storetime < ingresso + 24 h; storetime\n"
                "-- mancante = non disponibile). Coorte ricostruita da icustays, perche' la tabella icu_cohort non c'e'\n"
                "-- piu': 74.829 permanenze, come sql/40-44. Il resto e' identico a sql/30_candidati_lasso.sql.\n"
                "-- Uscita circa 55 MB: salvare come Download/candidati_storetime.csv.\n")
        coorte = (f"`{ICU}.icustays`\n"
                  "  WHERE subject_id IS NOT NULL AND hadm_id IS NOT NULL AND stay_id IS NOT NULL\n"
                  "    AND intime IS NOT NULL AND outtime IS NOT NULL AND los IS NOT NULL\n"
                  "    AND los >= 1")
        st_ce = "\n    AND CAST(ce.storetime AS DATETIME) <  co.t1"
        st_le = "\n    AND CAST(le.storetime AS DATETIME) <  co.t1"
    else:
        nota, coorte, st_ce, st_le = "", f"`{DATASET}.icu_cohort`", "", ""

    return f"""-- Generata da src/build_lasso_sql.py. Non modificare a mano.
--
-- Candidati numerici e contesto per lo screening LASSO, regole 1-7.
-- Una riga per ICU stay della coorte. Non crea tabelle: eseguire ed
-- esportare in CSV.
--
-- Colonne:
--   min_/mean_/max_<itemid>  codici ammessi (R2-R4); media solo per i 7 vitali
--   x_min_/x_max_<itemid>    codici esclusi da R3, solo per le sensibilita'
--   age, gender, admission_type, admission_location, first_careunit  (R5)
{nota}
WITH co AS (
  SELECT stay_id, subject_id, hadm_id,
         CAST(intime AS DATETIME) AS t0,
         DATETIME_ADD(CAST(intime AS DATETIME), INTERVAL 24 HOUR) AS t1
  FROM {coorte}
),

-- R6: intervalli. Fuori da [out_lo, out_hi] il valore e' eliminato; dentro,
-- e' riportato in [val_lo, val_hi]. Intervalli NULL: solo valori > 0.
ranges AS (
  SELECT * FROM UNNEST([
{chr(10).join(rng_rows)}
  ])
),

raw AS (
  SELECT ce.stay_id, ce.itemid,
    CASE
      -- temperatura registrata in Fahrenheit: convertita prima dei limiti
      WHEN ce.itemid = 223761 THEN (ce.valuenum - 32) * 5.0 / 9.0
      -- paziente intubato: risposta verbale non valutabile
      WHEN ce.itemid = 223900 AND ce.value = 'No Response-ETT' THEN NULL
      ELSE ce.valuenum
    END AS v
  FROM `{ICU}.chartevents` AS ce
  INNER JOIN co ON ce.stay_id = co.stay_id
  WHERE ce.itemid IN ({", ".join(map(str, chart_ids))})
    AND ce.valuenum IS NOT NULL
    AND CAST(ce.charttime AS DATETIME) >= co.t0
    AND CAST(ce.charttime AS DATETIME) <  co.t1{st_ce}
  UNION ALL
  -- R4: esami dal laboratorio, collegati per ricovero piu' la stessa finestra
  SELECT co.stay_id, le.itemid, le.valuenum AS v
  FROM `{HOSP}.labevents` AS le
  INNER JOIN co ON le.hadm_id = co.hadm_id
  WHERE le.itemid IN ({", ".join(map(str, LAB_MAIN))})
    AND le.valuenum IS NOT NULL
    AND CAST(le.charttime AS DATETIME) >= co.t0
    AND CAST(le.charttime AS DATETIME) <  co.t1{st_le}
),

clean AS (
  SELECT r.stay_id, r.itemid,
    CASE
      WHEN r.v IS NULL THEN NULL
      WHEN g.out_lo IS NULL THEN IF(r.v > 0, r.v, NULL)
      WHEN r.v < g.out_lo OR r.v > g.out_hi THEN NULL
      ELSE LEAST(GREATEST(r.v, g.val_lo), g.val_hi)
    END AS v
  FROM raw AS r
  INNER JOIN ranges AS g USING (itemid)
),

-- R5: contesto. Eta' come in mimic-code (concepts/demographics/age.sql):
-- anchor_age piu' gli anni fra anchor_year e il ricovero; MIMIC riporta a 91
-- ogni eta' oltre 89, e il limite resta 91.
context AS (
  SELECT co.stay_id,
    LEAST(pa.anchor_age
          + DATETIME_DIFF(CAST(ad.admittime AS DATETIME),
                          DATETIME(pa.anchor_year, 1, 1, 0, 0, 0), YEAR), 91) AS age,
    pa.gender,
    ad.admission_type,
    ad.admission_location,
    icu.first_careunit
  FROM co
  INNER JOIN `{HOSP}.patients`   AS pa  ON pa.subject_id = co.subject_id
  INNER JOIN `{HOSP}.admissions` AS ad  ON ad.hadm_id    = co.hadm_id
  INNER JOIN `{ICU}.icustays`    AS icu ON icu.stay_id   = co.stay_id
),

num AS (
  SELECT c.stay_id,
{(","+chr(10)).join(cols)}
  FROM clean AS c
  GROUP BY c.stay_id
)

SELECT co.stay_id, cx.age, cx.gender, cx.admission_type, cx.admission_location,
       cx.first_careunit, num.* EXCEPT (stay_id)
FROM co
LEFT JOIN context AS cx USING (stay_id)
LEFT JOIN num USING (stay_id)
ORDER BY co.stay_id;
"""


OUT_STORETIME = Path("sql/45_candidati_storetime.sql")

if __name__ == "__main__":
    # python src/build_lasso_sql.py              -> sql/30 (settembre)
    # python src/build_lasso_sql.py --storetime  -> sql/45 (rifacimento con storetime, 25/11/2026)
    import sys
    st = "--storetime" in sys.argv[1:]
    uscita = OUT_STORETIME if st else OUT
    uscita.write_text(build(storetime=st))
    print(f"scritto {uscita}")
