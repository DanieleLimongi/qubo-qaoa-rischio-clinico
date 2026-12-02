-- Generata da src/build_lasso_sql.py. Non modificare a mano.
--
-- Candidati numerici e contesto per lo screening LASSO, regole 1-7.
-- Una riga per ICU stay della coorte. Non crea tabelle: eseguire ed
-- esportare in CSV.
--
-- Colonne:
--   min_/mean_/max_<itemid>  codici ammessi (R2-R4); media solo per i 7 vitali
--   x_min_/x_max_<itemid>    codici esclusi da R3, solo per le sensibilita'
--   age, gender, admission_type, admission_location, first_careunit  (R5)
--
-- Rifacimento con storetime (25/11/2026, punto 03 della revisione): un valore conta solo se e' misurato
-- nella finestra (charttime) E registrato entro l'ora 24 (storetime < ingresso + 24 h; storetime
-- mancante = non disponibile). Coorte ricostruita da icustays, perche' la tabella icu_cohort non c'e'
-- piu': 74.829 permanenze, come sql/40-44. Il resto e' identico a sql/30_candidati_lasso.sql.
-- Uscita circa 55 MB: salvare come Download/candidati_storetime.csv.

WITH co AS (
  SELECT stay_id, subject_id, hadm_id,
         CAST(intime AS DATETIME) AS t0,
         DATETIME_ADD(CAST(intime AS DATETIME), INTERVAL 24 HOUR) AS t1
  FROM `physionet-data.mimiciv_3_1_icu.icustays`
  WHERE subject_id IS NOT NULL AND hadm_id IS NOT NULL AND stay_id IS NOT NULL
    AND intime IS NOT NULL AND outtime IS NOT NULL AND los IS NOT NULL
    AND los >= 1
),

-- R6: intervalli. Fuori da [out_lo, out_hi] il valore e' eliminato; dentro,
-- e' riportato in [val_lo, val_hi]. Intervalli NULL: solo valori > 0.
ranges AS (
  SELECT * FROM UNNEST([
    STRUCT(220045 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 350.0 AS val_hi, 390.0 AS out_hi),  -- frequenza cardiaca [MIMIC-Extract]
    STRUCT(220179 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 375.0 AS val_hi, 375.0 AS out_hi),  -- pressione sistolica NI [MIMIC-Extract]
    STRUCT(220180 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 375.0 AS val_hi, 375.0 AS out_hi),  -- pressione diastolica NI [MIMIC-Extract]
    STRUCT(220181 AS itemid, 0.0 AS out_lo, 14.0 AS val_lo, 330.0 AS val_hi, 375.0 AS out_hi),  -- pressione media NI [MIMIC-Extract]
    STRUCT(220210 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 300.0 AS val_hi, 330.0 AS out_hi),  -- frequenza respiratoria [MIMIC-Extract]
    STRUCT(220277 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 100.0 AS val_hi, 150.0 AS out_hi),  -- SpO2 [MIMIC-Extract]
    STRUCT(223761 AS itemid, 14.2 AS out_lo, 26.0 AS val_lo, 45.0 AS val_hi, 47.0 AS out_hi),  -- temperatura (convertita in gradi C) [MIMIC-Extract]
    STRUCT(220739 AS itemid, 1.0 AS out_lo, 1.0 AS val_lo, 4.0 AS val_hi, 4.0 AS out_hi),  -- GCS apertura occhi [scala]
    STRUCT(223900 AS itemid, 1.0 AS out_lo, 1.0 AS val_lo, 5.0 AS val_hi, 5.0 AS out_hi),  -- GCS risposta verbale [scala]
    STRUCT(223901 AS itemid, 1.0 AS out_lo, 1.0 AS val_lo, 6.0 AS val_hi, 6.0 AS out_hi),  -- GCS risposta motoria [scala]
    STRUCT(228096 AS itemid, -5.0 AS out_lo, -5.0 AS val_lo, 4.0 AS val_hi, 4.0 AS out_hi),  -- RASS [scala]
    STRUCT(224054 AS itemid, 1.0 AS out_lo, 1.0 AS val_lo, 4.0 AS val_hi, 4.0 AS out_hi),  -- Braden percezione sensoriale [scala]
    STRUCT(224055 AS itemid, 1.0 AS out_lo, 1.0 AS val_lo, 4.0 AS val_hi, 4.0 AS out_hi),  -- Braden umidita' [scala]
    STRUCT(224056 AS itemid, 1.0 AS out_lo, 1.0 AS val_lo, 4.0 AS val_hi, 4.0 AS out_hi),  -- Braden attivita' [scala]
    STRUCT(224057 AS itemid, 1.0 AS out_lo, 1.0 AS val_lo, 4.0 AS val_hi, 4.0 AS out_hi),  -- Braden mobilita' [scala]
    STRUCT(224058 AS itemid, 1.0 AS out_lo, 1.0 AS val_lo, 4.0 AS val_hi, 4.0 AS out_hi),  -- Braden nutrizione [scala]
    STRUCT(224059 AS itemid, 1.0 AS out_lo, 1.0 AS val_lo, 3.0 AS val_hi, 3.0 AS out_hi),  -- Braden frizione [scala]
    STRUCT(227341 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 25.0 AS val_hi, 25.0 AS out_hi),  -- Morse cadute precedenti [scala]
    STRUCT(227342 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 15.0 AS val_hi, 15.0 AS out_hi),  -- Morse diagnosi secondaria [scala]
    STRUCT(227343 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 30.0 AS val_hi, 30.0 AS out_hi),  -- Morse ausilio [scala]
    STRUCT(227345 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 20.0 AS val_hi, 20.0 AS out_hi),  -- Morse andatura [scala]
    STRUCT(227346 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 15.0 AS val_hi, 15.0 AS out_hi),  -- Morse stato mentale [scala]
    STRUCT(50931 AS itemid, 0.0 AS out_lo, 33.0 AS val_lo, 2000.0 AS val_hi, 2200.0 AS out_hi),  -- glucosio [MIMIC-Extract]
    STRUCT(50983 AS itemid, 0.0 AS out_lo, 50.0 AS val_lo, 225.0 AS val_hi, 250.0 AS out_hi),  -- sodio [MIMIC-Extract]
    STRUCT(50971 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 12.0 AS val_hi, 15.0 AS out_hi),  -- potassio [MIMIC-Extract]
    STRUCT(50902 AS itemid, 0.0 AS out_lo, 50.0 AS val_lo, 175.0 AS val_hi, 200.0 AS out_hi),  -- cloro [MIMIC-Extract]
    STRUCT(50882 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 60.0 AS val_hi, 66.0 AS out_hi),  -- bicarbonato [MIMIC-Extract]
    STRUCT(50912 AS itemid, 0.0 AS out_lo, 0.1 AS val_lo, 60.0 AS val_hi, 66.0 AS out_hi),  -- creatinina [MIMIC-Extract]
    STRUCT(51006 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 250.0 AS val_hi, 275.0 AS out_hi),  -- azotemia [MIMIC-Extract]
    STRUCT(50960 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 20.0 AS val_hi, 22.0 AS out_hi),  -- magnesio [MIMIC-Extract]
    STRUCT(50970 AS itemid, 0.0 AS out_lo, 0.5 AS val_lo, 20.0 AS val_hi, 22.0 AS out_hi),  -- fosforo [MIMIC-Extract]
    STRUCT(51222 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 25.0 AS val_hi, 30.0 AS out_hi),  -- emoglobina [MIMIC-Extract]
    STRUCT(51221 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 75.0 AS val_hi, 100.0 AS out_hi),  -- ematocrito [MIMIC-Extract]
    STRUCT(51265 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 2000.0 AS val_hi, 2200.0 AS out_hi),  -- piastrine [MIMIC-Extract]
    STRUCT(51301 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 1000.0 AS val_hi, 1100.0 AS out_hi),  -- globuli bianchi [MIMIC-Extract]
    STRUCT(50868 AS itemid, 0.0 AS out_lo, 5.0 AS val_lo, 50.0 AS val_hi, 55.0 AS out_hi),  -- anion gap [MIMIC-Extract]
    STRUCT(51275 AS itemid, 0.0 AS out_lo, 18.8 AS val_lo, 150.0 AS val_hi, 150.0 AS out_hi),  -- PTT [MIMIC-Extract]
    STRUCT(51274 AS itemid, CAST(NULL AS FLOAT64) AS out_lo, CAST(NULL AS FLOAT64) AS val_lo, CAST(NULL AS FLOAT64) AS val_hi, CAST(NULL AS FLOAT64) AS out_hi),  -- PT [> 0]
    STRUCT(50893 AS itemid, CAST(NULL AS FLOAT64) AS out_lo, CAST(NULL AS FLOAT64) AS val_lo, CAST(NULL AS FLOAT64) AS val_hi, CAST(NULL AS FLOAT64) AS out_hi),  -- calcio totale [> 0]
    STRUCT(51279 AS itemid, CAST(NULL AS FLOAT64) AS out_lo, CAST(NULL AS FLOAT64) AS val_lo, CAST(NULL AS FLOAT64) AS val_hi, CAST(NULL AS FLOAT64) AS out_hi),  -- globuli rossi [> 0]
    STRUCT(51250 AS itemid, CAST(NULL AS FLOAT64) AS out_lo, CAST(NULL AS FLOAT64) AS val_lo, CAST(NULL AS FLOAT64) AS val_hi, CAST(NULL AS FLOAT64) AS out_hi),  -- MCV [> 0]
    STRUCT(51248 AS itemid, CAST(NULL AS FLOAT64) AS out_lo, CAST(NULL AS FLOAT64) AS val_lo, CAST(NULL AS FLOAT64) AS val_hi, CAST(NULL AS FLOAT64) AS out_hi),  -- MCH [> 0]
    STRUCT(51249 AS itemid, CAST(NULL AS FLOAT64) AS out_lo, CAST(NULL AS FLOAT64) AS val_lo, CAST(NULL AS FLOAT64) AS val_hi, CAST(NULL AS FLOAT64) AS out_hi),  -- MCHC [> 0]
    STRUCT(51277 AS itemid, CAST(NULL AS FLOAT64) AS out_lo, CAST(NULL AS FLOAT64) AS val_lo, CAST(NULL AS FLOAT64) AS val_hi, CAST(NULL AS FLOAT64) AS out_hi),  -- RDW [> 0]
    STRUCT(51237 AS itemid, CAST(NULL AS FLOAT64) AS out_lo, CAST(NULL AS FLOAT64) AS val_lo, CAST(NULL AS FLOAT64) AS val_hi, CAST(NULL AS FLOAT64) AS out_hi),  -- INR [> 0]
    STRUCT(220046 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 350.0 AS val_hi, 390.0 AS out_hi),  -- allarme FC alto [MIMIC-Extract (FC)]
    STRUCT(220047 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 350.0 AS val_hi, 390.0 AS out_hi),  -- allarme FC basso [MIMIC-Extract (FC)]
    STRUCT(223769 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 100.0 AS val_hi, 150.0 AS out_hi),  -- allarme SpO2 alto [MIMIC-Extract (SpO2)]
    STRUCT(223770 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 100.0 AS val_hi, 150.0 AS out_hi),  -- allarme SpO2 basso [MIMIC-Extract (SpO2)]
    STRUCT(226253 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 100.0 AS val_hi, 150.0 AS out_hi),  -- soglia desaturazione SpO2 [MIMIC-Extract (SpO2)]
    STRUCT(224161 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 300.0 AS val_hi, 330.0 AS out_hi),  -- allarme FR alto [MIMIC-Extract (FR)]
    STRUCT(224162 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 300.0 AS val_hi, 330.0 AS out_hi),  -- allarme FR basso [MIMIC-Extract (FR)]
    STRUCT(223751 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 375.0 AS val_hi, 375.0 AS out_hi),  -- allarme pressione alto [MIMIC-Extract (PAS)]
    STRUCT(223752 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 375.0 AS val_hi, 375.0 AS out_hi),  -- allarme pressione basso [MIMIC-Extract (PAS)]
    STRUCT(224641 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 1.0 AS val_hi, 1.0 AS out_hi),  -- allarmi attivi [indicatore 0/1]
    STRUCT(224168 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 1.0 AS val_hi, 1.0 AS out_hi),  -- parametri controllati [indicatore 0/1]
    STRUCT(228299 AS itemid, -5.0 AS out_lo, -5.0 AS val_lo, 4.0 AS val_hi, 4.0 AS out_hi),  -- Goal RASS [scala]
    STRUCT(227344 AS itemid, 0.0 AS out_lo, 0.0 AS val_lo, 20.0 AS val_hi, 20.0 AS out_hi)  -- Morse accesso venoso [scala]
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
  FROM `physionet-data.mimiciv_3_1_icu.chartevents` AS ce
  INNER JOIN co ON ce.stay_id = co.stay_id
  WHERE ce.itemid IN (220045, 220179, 220180, 220181, 220210, 220277, 223761, 220739, 223900, 223901, 228096, 224054, 224055, 224056, 224057, 224058, 224059, 227341, 227342, 227343, 227345, 227346, 224641, 220046, 220047, 223770, 224168, 223769, 224161, 224162, 226253, 223752, 223751, 228299, 227344)
    AND ce.valuenum IS NOT NULL
    AND CAST(ce.charttime AS DATETIME) >= co.t0
    AND CAST(ce.charttime AS DATETIME) <  co.t1
    AND CAST(ce.storetime AS DATETIME) <  co.t1
  UNION ALL
  -- R4: esami dal laboratorio, collegati per ricovero piu' la stessa finestra
  SELECT co.stay_id, le.itemid, le.valuenum AS v
  FROM `physionet-data.mimiciv_3_1_hosp.labevents` AS le
  INNER JOIN co ON le.hadm_id = co.hadm_id
  WHERE le.itemid IN (50902, 50983, 50912, 51006, 50882, 50971, 50868, 50931, 50960, 50970, 50893, 51221, 51265, 51301, 51222, 51250, 51279, 51249, 51248, 51277, 51274, 51237, 51275)
    AND le.valuenum IS NOT NULL
    AND CAST(le.charttime AS DATETIME) >= co.t0
    AND CAST(le.charttime AS DATETIME) <  co.t1
    AND CAST(le.storetime AS DATETIME) <  co.t1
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
  INNER JOIN `physionet-data.mimiciv_3_1_hosp.patients`   AS pa  ON pa.subject_id = co.subject_id
  INNER JOIN `physionet-data.mimiciv_3_1_hosp.admissions` AS ad  ON ad.hadm_id    = co.hadm_id
  INNER JOIN `physionet-data.mimiciv_3_1_icu.icustays`    AS icu ON icu.stay_id   = co.stay_id
),

num AS (
  SELECT c.stay_id,
  MIN(IF(c.itemid = 220045, c.v, NULL)) AS min_220045,
  AVG(IF(c.itemid = 220045, c.v, NULL)) AS mean_220045,
  MAX(IF(c.itemid = 220045, c.v, NULL)) AS max_220045,
  MIN(IF(c.itemid = 220179, c.v, NULL)) AS min_220179,
  AVG(IF(c.itemid = 220179, c.v, NULL)) AS mean_220179,
  MAX(IF(c.itemid = 220179, c.v, NULL)) AS max_220179,
  MIN(IF(c.itemid = 220180, c.v, NULL)) AS min_220180,
  AVG(IF(c.itemid = 220180, c.v, NULL)) AS mean_220180,
  MAX(IF(c.itemid = 220180, c.v, NULL)) AS max_220180,
  MIN(IF(c.itemid = 220181, c.v, NULL)) AS min_220181,
  AVG(IF(c.itemid = 220181, c.v, NULL)) AS mean_220181,
  MAX(IF(c.itemid = 220181, c.v, NULL)) AS max_220181,
  MIN(IF(c.itemid = 220210, c.v, NULL)) AS min_220210,
  AVG(IF(c.itemid = 220210, c.v, NULL)) AS mean_220210,
  MAX(IF(c.itemid = 220210, c.v, NULL)) AS max_220210,
  MIN(IF(c.itemid = 220277, c.v, NULL)) AS min_220277,
  AVG(IF(c.itemid = 220277, c.v, NULL)) AS mean_220277,
  MAX(IF(c.itemid = 220277, c.v, NULL)) AS max_220277,
  MIN(IF(c.itemid = 223761, c.v, NULL)) AS min_223761,
  AVG(IF(c.itemid = 223761, c.v, NULL)) AS mean_223761,
  MAX(IF(c.itemid = 223761, c.v, NULL)) AS max_223761,
  MIN(IF(c.itemid = 220739, c.v, NULL)) AS min_220739,
  MAX(IF(c.itemid = 220739, c.v, NULL)) AS max_220739,
  MIN(IF(c.itemid = 223900, c.v, NULL)) AS min_223900,
  MAX(IF(c.itemid = 223900, c.v, NULL)) AS max_223900,
  MIN(IF(c.itemid = 223901, c.v, NULL)) AS min_223901,
  MAX(IF(c.itemid = 223901, c.v, NULL)) AS max_223901,
  MIN(IF(c.itemid = 228096, c.v, NULL)) AS min_228096,
  MAX(IF(c.itemid = 228096, c.v, NULL)) AS max_228096,
  MIN(IF(c.itemid = 224054, c.v, NULL)) AS min_224054,
  MAX(IF(c.itemid = 224054, c.v, NULL)) AS max_224054,
  MIN(IF(c.itemid = 224055, c.v, NULL)) AS min_224055,
  MAX(IF(c.itemid = 224055, c.v, NULL)) AS max_224055,
  MIN(IF(c.itemid = 224056, c.v, NULL)) AS min_224056,
  MAX(IF(c.itemid = 224056, c.v, NULL)) AS max_224056,
  MIN(IF(c.itemid = 224057, c.v, NULL)) AS min_224057,
  MAX(IF(c.itemid = 224057, c.v, NULL)) AS max_224057,
  MIN(IF(c.itemid = 224058, c.v, NULL)) AS min_224058,
  MAX(IF(c.itemid = 224058, c.v, NULL)) AS max_224058,
  MIN(IF(c.itemid = 224059, c.v, NULL)) AS min_224059,
  MAX(IF(c.itemid = 224059, c.v, NULL)) AS max_224059,
  MIN(IF(c.itemid = 227341, c.v, NULL)) AS min_227341,
  MAX(IF(c.itemid = 227341, c.v, NULL)) AS max_227341,
  MIN(IF(c.itemid = 227342, c.v, NULL)) AS min_227342,
  MAX(IF(c.itemid = 227342, c.v, NULL)) AS max_227342,
  MIN(IF(c.itemid = 227343, c.v, NULL)) AS min_227343,
  MAX(IF(c.itemid = 227343, c.v, NULL)) AS max_227343,
  MIN(IF(c.itemid = 227345, c.v, NULL)) AS min_227345,
  MAX(IF(c.itemid = 227345, c.v, NULL)) AS max_227345,
  MIN(IF(c.itemid = 227346, c.v, NULL)) AS min_227346,
  MAX(IF(c.itemid = 227346, c.v, NULL)) AS max_227346,
  MIN(IF(c.itemid = 50902, c.v, NULL)) AS min_50902,
  MAX(IF(c.itemid = 50902, c.v, NULL)) AS max_50902,
  MIN(IF(c.itemid = 50983, c.v, NULL)) AS min_50983,
  MAX(IF(c.itemid = 50983, c.v, NULL)) AS max_50983,
  MIN(IF(c.itemid = 50912, c.v, NULL)) AS min_50912,
  MAX(IF(c.itemid = 50912, c.v, NULL)) AS max_50912,
  MIN(IF(c.itemid = 51006, c.v, NULL)) AS min_51006,
  MAX(IF(c.itemid = 51006, c.v, NULL)) AS max_51006,
  MIN(IF(c.itemid = 50882, c.v, NULL)) AS min_50882,
  MAX(IF(c.itemid = 50882, c.v, NULL)) AS max_50882,
  MIN(IF(c.itemid = 50971, c.v, NULL)) AS min_50971,
  MAX(IF(c.itemid = 50971, c.v, NULL)) AS max_50971,
  MIN(IF(c.itemid = 50868, c.v, NULL)) AS min_50868,
  MAX(IF(c.itemid = 50868, c.v, NULL)) AS max_50868,
  MIN(IF(c.itemid = 50931, c.v, NULL)) AS min_50931,
  MAX(IF(c.itemid = 50931, c.v, NULL)) AS max_50931,
  MIN(IF(c.itemid = 50960, c.v, NULL)) AS min_50960,
  MAX(IF(c.itemid = 50960, c.v, NULL)) AS max_50960,
  MIN(IF(c.itemid = 50970, c.v, NULL)) AS min_50970,
  MAX(IF(c.itemid = 50970, c.v, NULL)) AS max_50970,
  MIN(IF(c.itemid = 50893, c.v, NULL)) AS min_50893,
  MAX(IF(c.itemid = 50893, c.v, NULL)) AS max_50893,
  MIN(IF(c.itemid = 51221, c.v, NULL)) AS min_51221,
  MAX(IF(c.itemid = 51221, c.v, NULL)) AS max_51221,
  MIN(IF(c.itemid = 51265, c.v, NULL)) AS min_51265,
  MAX(IF(c.itemid = 51265, c.v, NULL)) AS max_51265,
  MIN(IF(c.itemid = 51301, c.v, NULL)) AS min_51301,
  MAX(IF(c.itemid = 51301, c.v, NULL)) AS max_51301,
  MIN(IF(c.itemid = 51222, c.v, NULL)) AS min_51222,
  MAX(IF(c.itemid = 51222, c.v, NULL)) AS max_51222,
  MIN(IF(c.itemid = 51250, c.v, NULL)) AS min_51250,
  MAX(IF(c.itemid = 51250, c.v, NULL)) AS max_51250,
  MIN(IF(c.itemid = 51279, c.v, NULL)) AS min_51279,
  MAX(IF(c.itemid = 51279, c.v, NULL)) AS max_51279,
  MIN(IF(c.itemid = 51249, c.v, NULL)) AS min_51249,
  MAX(IF(c.itemid = 51249, c.v, NULL)) AS max_51249,
  MIN(IF(c.itemid = 51248, c.v, NULL)) AS min_51248,
  MAX(IF(c.itemid = 51248, c.v, NULL)) AS max_51248,
  MIN(IF(c.itemid = 51277, c.v, NULL)) AS min_51277,
  MAX(IF(c.itemid = 51277, c.v, NULL)) AS max_51277,
  MIN(IF(c.itemid = 51274, c.v, NULL)) AS min_51274,
  MAX(IF(c.itemid = 51274, c.v, NULL)) AS max_51274,
  MIN(IF(c.itemid = 51237, c.v, NULL)) AS min_51237,
  MAX(IF(c.itemid = 51237, c.v, NULL)) AS max_51237,
  MIN(IF(c.itemid = 51275, c.v, NULL)) AS min_51275,
  MAX(IF(c.itemid = 51275, c.v, NULL)) AS max_51275,
  MIN(IF(c.itemid = 224641, c.v, NULL)) AS x_min_224641,
  MAX(IF(c.itemid = 224641, c.v, NULL)) AS x_max_224641,
  MIN(IF(c.itemid = 220046, c.v, NULL)) AS x_min_220046,
  MAX(IF(c.itemid = 220046, c.v, NULL)) AS x_max_220046,
  MIN(IF(c.itemid = 220047, c.v, NULL)) AS x_min_220047,
  MAX(IF(c.itemid = 220047, c.v, NULL)) AS x_max_220047,
  MIN(IF(c.itemid = 223770, c.v, NULL)) AS x_min_223770,
  MAX(IF(c.itemid = 223770, c.v, NULL)) AS x_max_223770,
  MIN(IF(c.itemid = 224168, c.v, NULL)) AS x_min_224168,
  MAX(IF(c.itemid = 224168, c.v, NULL)) AS x_max_224168,
  MIN(IF(c.itemid = 223769, c.v, NULL)) AS x_min_223769,
  MAX(IF(c.itemid = 223769, c.v, NULL)) AS x_max_223769,
  MIN(IF(c.itemid = 224161, c.v, NULL)) AS x_min_224161,
  MAX(IF(c.itemid = 224161, c.v, NULL)) AS x_max_224161,
  MIN(IF(c.itemid = 224162, c.v, NULL)) AS x_min_224162,
  MAX(IF(c.itemid = 224162, c.v, NULL)) AS x_max_224162,
  MIN(IF(c.itemid = 226253, c.v, NULL)) AS x_min_226253,
  MAX(IF(c.itemid = 226253, c.v, NULL)) AS x_max_226253,
  MIN(IF(c.itemid = 223752, c.v, NULL)) AS x_min_223752,
  MAX(IF(c.itemid = 223752, c.v, NULL)) AS x_max_223752,
  MIN(IF(c.itemid = 223751, c.v, NULL)) AS x_min_223751,
  MAX(IF(c.itemid = 223751, c.v, NULL)) AS x_max_223751,
  MIN(IF(c.itemid = 228299, c.v, NULL)) AS x_min_228299,
  MAX(IF(c.itemid = 228299, c.v, NULL)) AS x_max_228299,
  MIN(IF(c.itemid = 227344, c.v, NULL)) AS x_min_227344,
  MAX(IF(c.itemid = 227344, c.v, NULL)) AS x_max_227344
  FROM clean AS c
  GROUP BY c.stay_id
)

SELECT co.stay_id, cx.age, cx.gender, cx.admission_type, cx.admission_location,
       cx.first_careunit, num.* EXCEPT (stay_id)
FROM co
LEFT JOIN context AS cx USING (stay_id)
LEFT JOIN num USING (stay_id)
ORDER BY co.stay_id;
