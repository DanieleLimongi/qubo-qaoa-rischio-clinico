-- Generata da src/build_feature_spec.py. Non modificare a mano:
-- cambiare la specifica nello script e rigenerare.

-- Trattamenti e bilanci. Non sono misure del paziente ma decisioni del
-- clinico, registrate dentro la finestra e quindi note al prediction time.

CREATE OR REPLACE TABLE `tesi-503322.thesis_mimic.treatment_output_24h` AS

WITH cohort AS (
  SELECT stay_id,
         CAST(intime AS DATETIME) AS intime,
         DATETIME_ADD(CAST(intime AS DATETIME), INTERVAL 24 HOUR) AS pred_time
  FROM `tesi-503322.thesis_mimic.icu_cohort`
),

-- Vasopressori e inotropi: gli stessi farmaci su cui e' definita la componente
-- cardiovascolare del SOFA ai livelli 2, 3 e 4.
vaso AS (
  SELECT DISTINCT ie.stay_id
  FROM `physionet-data.mimiciv_3_1_icu.inputevents` AS ie
  INNER JOIN cohort AS co ON ie.stay_id = co.stay_id
  WHERE ie.itemid IN (221289, 221653, 221662, 221749, 221906, 222315)
    AND ie.amount > 0
    AND CAST(ie.starttime AS DATETIME) <  co.pred_time
    AND CAST(ie.endtime   AS DATETIME) >= co.intime
),

vent_inv AS (
  SELECT DISTINCT pe.stay_id
  FROM `physionet-data.mimiciv_3_1_icu.procedureevents` AS pe
  INNER JOIN cohort AS co ON pe.stay_id = co.stay_id
  WHERE pe.itemid = 225792
    AND CAST(pe.starttime AS DATETIME) <  co.pred_time
    AND CAST(pe.endtime   AS DATETIME) >= co.intime
),

vent_niv AS (
  SELECT DISTINCT pe.stay_id
  FROM `physionet-data.mimiciv_3_1_icu.procedureevents` AS pe
  INNER JOIN cohort AS co ON pe.stay_id = co.stay_id
  WHERE pe.itemid = 225794
    AND CAST(pe.starttime AS DATETIME) <  co.pred_time
    AND CAST(pe.endtime   AS DATETIME) >= co.intime
),

-- Di ogni infusione si conta SOLO la porzione che cade dentro la finestra.
-- inputevents apre una riga nuova a ogni cambio di velocita', quindi dentro
-- una riga la velocita' e' costante per costruzione e il volume in finestra
-- non dipende da quando l'infusione termina. Due righe a 100 mL/h iniziate
-- all'ora 23, una sospesa all'ora 25 e una all'ora 40, contribuiscono
-- entrambe 100 mL: e' questa invarianza a rendere il taglio corretto.
--
-- endtime = intime  -> dentro la finestra, confronto inclusivo, contribuisce 0
-- endtime < starttime -> riga corrotta, esclusa: contarla per intero sarebbe
--                        l'opposto di conservativo
fluid AS (
  SELECT
    ie.stay_id,
    SUM(
      ie.amount * SAFE_DIVIDE(
        DATETIME_DIFF(
          LEAST(CAST(ie.endtime AS DATETIME), co.pred_time),
          GREATEST(CAST(ie.starttime AS DATETIME), co.intime),
          SECOND),
        NULLIF(DATETIME_DIFF(CAST(ie.endtime AS DATETIME),
                             CAST(ie.starttime AS DATETIME), SECOND), 0))
    ) AS fluid_ml
  FROM `physionet-data.mimiciv_3_1_icu.inputevents` AS ie
  INNER JOIN cohort AS co ON ie.stay_id = co.stay_id
  WHERE LOWER(ie.amountuom) = 'ml'
    AND ie.amount > 0
    AND CAST(ie.endtime AS DATETIME) >= CAST(ie.starttime AS DATETIME)
    AND CAST(ie.starttime AS DATETIME) <  co.pred_time
    AND CAST(ie.endtime   AS DATETIME) >= co.intime
  GROUP BY ie.stay_id
),

-- Diuresi: sommata e non mediata, perche' la quantita' clinicamente
-- significativa e' il volume prodotto in 24 ore.
urine AS (
  SELECT oe.stay_id, SUM(oe.value) AS urine_ml
  FROM `physionet-data.mimiciv_3_1_icu.outputevents` AS oe
  INNER JOIN cohort AS co ON oe.stay_id = co.stay_id
  WHERE oe.itemid IN (226559, 226560, 226561, 226567, 226627, 226631, 227489)
    AND oe.value IS NOT NULL
    AND oe.value >= 0
    AND CAST(oe.charttime AS DATETIME) >= co.intime
    AND CAST(oe.charttime AS DATETIME) <  co.pred_time
  GROUP BY oe.stay_id
)

SELECT
  co.stay_id,
  IF(v.stay_id  IS NULL, 0, 1) AS vasopressor_any,
  IF(vi.stay_id IS NULL, 0, 1) AS vent_invasive_any,
  IF(vn.stay_id IS NULL, 0, 1) AS vent_noninvasive_any,
  IF(f.fluid_ml BETWEEN 0 AND 50000, f.fluid_ml, NULL)  AS fluid_input_24h,
  IF(u.urine_ml BETWEEN 0 AND 20000, u.urine_ml, NULL)  AS urine_output_24h
FROM cohort AS co
LEFT JOIN vaso     AS v  USING (stay_id)
LEFT JOIN vent_inv AS vi USING (stay_id)
LEFT JOIN vent_niv AS vn USING (stay_id)
LEFT JOIN fluid    AS f  USING (stay_id)
LEFT JOIN urine    AS u  USING (stay_id);
