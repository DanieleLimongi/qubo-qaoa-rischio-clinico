-- Generata da src/build_feature_spec.py. Non modificare a mano:
-- cambiare la specifica nello script e rigenerare.

-- Una sola scansione di chartevents: tutti gli itemid insieme, ristretti alla
-- coorte e alla finestra. Conversione di unita' e filtro di plausibilita' qui,
-- cosi' l'aggregazione non vede mai un valore implausibile.
--
-- itemid resta in colonna perche' i punteggi compositi (GCS, Braden) devono
-- poter distinguere le componenti al momento della ricostruzione.

CREATE OR REPLACE TABLE `tesi-503322.thesis_mimic.chart_staging_24h` AS
SELECT stay_id, concept, itemid, charttime, value
FROM (
  SELECT
    ce.stay_id,
    CASE
      WHEN ce.itemid IN (226512, 226531) THEN 'weight'
      WHEN ce.itemid IN (220045) THEN 'hr'
      WHEN ce.itemid IN (220052, 220181, 225312) THEN 'map'
      WHEN ce.itemid IN (220050, 220179, 225309) THEN 'sbp'
      WHEN ce.itemid IN (220051, 220180, 225310) THEN 'dbp'
      WHEN ce.itemid IN (220277) THEN 'spo2'
      WHEN ce.itemid IN (220210, 224690) THEN 'rr'
      WHEN ce.itemid IN (223834) THEN 'o2_flow'
      WHEN ce.itemid IN (223835) THEN 'fio2'
      WHEN ce.itemid IN (228096) THEN 'rass'
      WHEN ce.itemid IN (223761, 223762) THEN 'temp'
      WHEN ce.itemid = 220739 THEN 'gcs'
      WHEN ce.itemid = 223900 THEN 'gcs'
      WHEN ce.itemid = 223901 THEN 'gcs'
      WHEN ce.itemid = 224054 THEN 'braden'
      WHEN ce.itemid = 224055 THEN 'braden'
      WHEN ce.itemid = 224056 THEN 'braden'
      WHEN ce.itemid = 224057 THEN 'braden'
      WHEN ce.itemid = 224058 THEN 'braden'
      WHEN ce.itemid = 224059 THEN 'braden'
      WHEN ce.itemid = 227341 THEN 'morse'
      WHEN ce.itemid = 227342 THEN 'morse'
      WHEN ce.itemid = 227343 THEN 'morse'
      WHEN ce.itemid = 227344 THEN 'morse'
      WHEN ce.itemid = 227345 THEN 'morse'
      WHEN ce.itemid = 227346 THEN 'morse'
    END AS concept,
    ce.itemid,
    CAST(ce.charttime AS DATETIME) AS charttime,
    CASE
      WHEN ce.itemid = 226531 THEN ce.valuenum * 0.45359237
      WHEN ce.itemid = 223835 THEN IF(ce.valuenum <= 1, ce.valuenum * 100, ce.valuenum)
      WHEN ce.itemid = 223761 THEN (ce.valuenum - 32) * 5.0 / 9.0
      WHEN ce.itemid = 223900 THEN IF(ce.value = 'No Response-ETT', 0, ce.valuenum)
      ELSE ce.valuenum
    END AS value
  FROM `physionet-data.mimiciv_3_1_icu.chartevents` AS ce
  INNER JOIN `tesi-503322.thesis_mimic.icu_cohort` AS co ON ce.stay_id = co.stay_id
  WHERE ce.itemid IN (220045, 220050, 220051, 220052, 220179, 220180, 220181, 220210, 220277, 220739, 223761, 223762, 223834, 223835, 223900, 223901, 224054, 224055, 224056, 224057, 224058, 224059, 224690, 225309, 225310, 225312, 226512, 226531, 227341, 227342, 227343, 227344, 227345, 227346, 228096)
    AND ce.valuenum IS NOT NULL
    AND CAST(ce.charttime AS DATETIME) >= CAST(co.intime AS DATETIME)
    AND CAST(ce.charttime AS DATETIME) <
        DATETIME_ADD(CAST(co.intime AS DATETIME), INTERVAL 24 HOUR)
)
WHERE concept IS NOT NULL
  AND (
      (concept = 'weight' AND value >= 30.0 AND value <= 300.0)
      OR
      (concept = 'hr' AND value > 0.0 AND value <= 300.0)
      OR
      (concept = 'map' AND value >= 20.0 AND value <= 300.0)
      OR
      (concept = 'sbp' AND value >= 30.0 AND value <= 300.0)
      OR
      (concept = 'dbp' AND value >= 10.0 AND value <= 200.0)
      OR
      (concept = 'spo2' AND value >= 50.0 AND value <= 100.0)
      OR
      (concept = 'rr' AND value > 0.0 AND value <= 70.0)
      OR
      (concept = 'o2_flow' AND value >= 0.0 AND value <= 100.0)
      OR
      (concept = 'fio2' AND value >= 21.0 AND value <= 100.0)
      OR
      (concept = 'rass' AND value >= -5.0 AND value <= 4.0)
      OR
      (concept = 'temp' AND value >= 10.0 AND value <= 50.0)
      OR
      (concept = 'gcs' AND itemid = 220739 AND value >= 1.0 AND value <= 4.0)
      OR
      (concept = 'gcs' AND itemid = 223900 AND value >= 0.0 AND value <= 5.0)
      OR
      (concept = 'gcs' AND itemid = 223901 AND value >= 1.0 AND value <= 6.0)
      OR
      (concept = 'braden' AND itemid = 224054 AND value >= 1.0 AND value <= 4.0)
      OR
      (concept = 'braden' AND itemid = 224055 AND value >= 1.0 AND value <= 4.0)
      OR
      (concept = 'braden' AND itemid = 224056 AND value >= 1.0 AND value <= 4.0)
      OR
      (concept = 'braden' AND itemid = 224057 AND value >= 1.0 AND value <= 4.0)
      OR
      (concept = 'braden' AND itemid = 224058 AND value >= 1.0 AND value <= 4.0)
      OR
      (concept = 'braden' AND itemid = 224059 AND value >= 1.0 AND value <= 3.0)
      OR
      (concept = 'morse' AND itemid = 227341 AND value >= 0.0 AND value <= 25.0)
      OR
      (concept = 'morse' AND itemid = 227342 AND value >= 0.0 AND value <= 15.0)
      OR
      (concept = 'morse' AND itemid = 227343 AND value >= 0.0 AND value <= 30.0)
      OR
      (concept = 'morse' AND itemid = 227344 AND value >= 0.0 AND value <= 20.0)
      OR
      (concept = 'morse' AND itemid = 227345 AND value >= 0.0 AND value <= 20.0)
      OR
      (concept = 'morse' AND itemid = 227346 AND value >= 0.0 AND value <= 15.0)
  );
