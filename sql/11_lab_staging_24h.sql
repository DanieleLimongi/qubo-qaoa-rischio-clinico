-- Generata da src/build_feature_spec.py. Non modificare a mano:
-- cambiare la specifica nello script e rigenerare.

-- labevents non possiede stay_id: il collegamento passa da hadm_id piu' la
-- stessa finestra, quindi un esame eseguito prima dell'ingresso in ICU o dopo
-- il prediction time viene escluso anche dentro lo stesso ricovero.
--
-- Sorgente unica: la trascrizione degli stessi esami in chartevents aggiunge
-- fra 0,15 e 0,65 punti di copertura (sql/01b_source_overlap.sql), quindi non
-- viene usata e non si mescolano due dosaggi con scale potenzialmente diverse.

CREATE OR REPLACE TABLE `tesi-503322.thesis_mimic.lab_staging_24h` AS
SELECT stay_id, concept, charttime, value
FROM (
  SELECT
    co.stay_id,
    CASE
      WHEN le.itemid = 50813 THEN 'lactate'
      WHEN le.itemid = 50912 THEN 'creatinine'
      WHEN le.itemid = 51006 THEN 'bun'
      WHEN le.itemid = 50885 THEN 'bilirubin'
      WHEN le.itemid = 51265 THEN 'platelets'
      WHEN le.itemid = 51237 THEN 'inr'
      WHEN le.itemid = 51274 THEN 'pt'
      WHEN le.itemid = 51275 THEN 'ptt'
      WHEN le.itemid = 51222 THEN 'hemoglobin'
      WHEN le.itemid = 51221 THEN 'hematocrit'
      WHEN le.itemid = 51279 THEN 'rbc'
      WHEN le.itemid = 51277 THEN 'rdw'
      WHEN le.itemid = 51301 THEN 'wbc'
      WHEN le.itemid = 50983 THEN 'sodium'
      WHEN le.itemid = 50971 THEN 'potassium'
      WHEN le.itemid = 50902 THEN 'chloride'
      WHEN le.itemid = 50882 THEN 'bicarbonate'
      WHEN le.itemid = 50931 THEN 'glucose'
      WHEN le.itemid = 50893 THEN 'calcium_total'
      WHEN le.itemid = 50960 THEN 'magnesium'
      WHEN le.itemid = 50970 THEN 'phosphate'
      WHEN le.itemid = 50820 THEN 'ph'
      WHEN le.itemid = 50818 THEN 'pco2'
      WHEN le.itemid = 50821 THEN 'pao2'
    END AS concept,
    CAST(le.charttime AS DATETIME) AS charttime,
    le.valuenum AS value
  FROM `physionet-data.mimiciv_3_1_hosp.labevents` AS le
  INNER JOIN `tesi-503322.thesis_mimic.icu_cohort` AS co ON le.hadm_id = co.hadm_id
  WHERE le.itemid IN (50813, 50818, 50820, 50821, 50882, 50885, 50893, 50902, 50912, 50931, 50960, 50970, 50971, 50983, 51006, 51221, 51222, 51237, 51265, 51274, 51275, 51277, 51279, 51301)
    AND le.valuenum IS NOT NULL
    AND CAST(le.charttime AS DATETIME) >= CAST(co.intime AS DATETIME)
    AND CAST(le.charttime AS DATETIME) <
        DATETIME_ADD(CAST(co.intime AS DATETIME), INTERVAL 24 HOUR)
)
WHERE concept IS NOT NULL
  AND (
      (concept = 'lactate' AND value >= 0.1 AND value <= 30.0)
      OR
      (concept = 'creatinine' AND value > 0.1 AND value <= 50.0)
      OR
      (concept = 'bun' AND value >= 0.0 AND value <= 300.0)
      OR
      (concept = 'bilirubin' AND value >= 0.0 AND value <= 80.0)
      OR
      (concept = 'platelets' AND value >= 0.0 AND value <= 2000.0)
      OR
      (concept = 'inr' AND value >= 0.5 AND value <= 20.0)
      OR
      (concept = 'pt' AND value >= 5.0 AND value <= 150.0)
      OR
      (concept = 'ptt' AND value >= 10.0 AND value <= 200.0)
      OR
      (concept = 'hemoglobin' AND value >= 2.0 AND value <= 25.0)
      OR
      (concept = 'hematocrit' AND value >= 5.0 AND value <= 75.0)
      OR
      (concept = 'rbc' AND value >= 0.5 AND value <= 10.0)
      OR
      (concept = 'rdw' AND value >= 5.0 AND value <= 40.0)
      OR
      (concept = 'wbc' AND value > 0.0 AND value <= 200.0)
      OR
      (concept = 'sodium' AND value >= 90.0 AND value <= 200.0)
      OR
      (concept = 'potassium' AND value >= 1.0 AND value <= 12.0)
      OR
      (concept = 'chloride' AND value >= 50.0 AND value <= 160.0)
      OR
      (concept = 'bicarbonate' AND value >= 5.0 AND value <= 60.0)
      OR
      (concept = 'glucose' AND value >= 10.0 AND value <= 2000.0)
      OR
      (concept = 'calcium_total' AND value >= 2.0 AND value <= 20.0)
      OR
      (concept = 'magnesium' AND value >= 0.2 AND value <= 15.0)
      OR
      (concept = 'phosphate' AND value >= 0.2 AND value <= 25.0)
      OR
      (concept = 'ph' AND value >= 6.5 AND value <= 8.0)
      OR
      (concept = 'pco2' AND value >= 5.0 AND value <= 200.0)
      OR
      (concept = 'pao2' AND value >= 20.0 AND value <= 700.0)
  );
