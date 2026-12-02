-- Generata da src/build_categorical_spec.py. Non modificare a mano:
-- cambiare le mappe nello script e rigenerare.

-- Parametri CATEGORICI del pool v4: ASSEMBLAGGIO.
--
-- Legge la tabella di staging di sql/15 (non riscansiona chartevents), applica
-- le mappe di gravita' e tiene il valore peggiore: una riga per stay.
-- L'ultimo SELECT va scaricato come CSV in data/raw/icu_categorical_24h.csv.

CREATE OR REPLACE TABLE `tesi-503322.thesis_mimic.icu_categorical_24h` AS
WITH staging AS (
  SELECT stay_id, itemid, value FROM `tesi-503322.thesis_mimic.cat_staging_24h`
),
mapped AS (
  SELECT stay_id, 'lung_sounds' AS concept, itemid,
      IF(value = 'Clear', 0, 1) AS level
  FROM staging WHERE itemid IN (223986, 223988, 223987, 223989)
  UNION ALL
  SELECT stay_id, 'heart_rhythm' AS concept, itemid,
      IF(REGEXP_CONTAINS(value, r'^(AF \(|A Flut)'), 1, 0) AS level
  FROM staging WHERE itemid IN (220048)
  UNION ALL
  SELECT stay_id, 'bowel_sounds' AS concept, itemid,
      CASE value
        WHEN 'Absent' THEN 0
        WHEN 'Hypoactive' THEN 1
        WHEN 'Present' THEN 2
        WHEN 'Hyperactive' THEN 3
        ELSE NULL
      END AS level
  FROM staging WHERE itemid IN (224004)
  UNION ALL
  SELECT stay_id, 'o2_device' AS concept, itemid,
      CASE value
        WHEN 'None' THEN 0
        WHEN 'Nasal cannula' THEN 1
        WHEN 'Oxymizer' THEN 1
        WHEN 'Face tent' THEN 1
        WHEN 'Aerosol-cool' THEN 1
        WHEN 'Medium conc mask' THEN 1
        WHEN 'Non-rebreather' THEN 1
        WHEN 'Venti mask' THEN 1
        WHEN 'Ultrasonic neb' THEN 1
        WHEN 'Trach mask' THEN 1
        WHEN 'T-piece' THEN 1
        WHEN 'High flow nasal cannula' THEN 2
        WHEN 'High flow neb' THEN 2
        WHEN 'CPAP mask' THEN 2
        WHEN 'Bipap mask' THEN 2
        WHEN 'Endotracheal tube' THEN 3
        WHEN 'Tracheostomy tube' THEN 3
        ELSE NULL
      END AS level
  FROM staging WHERE itemid IN (226732)
  UNION ALL
  SELECT stay_id, 'tracheostomy' AS concept, itemid,
      IF(value IN ('Trach mask', 'Tracheostomy tube'), 1, 0) AS level
  FROM staging WHERE itemid IN (226732)
  UNION ALL
  SELECT stay_id, 'peripheral_pulses' AS concept, itemid,
      CASE value
        WHEN 'Easily Palpable' THEN 0
        WHEN 'Strong/Palpable' THEN 0
        WHEN 'Weak Palpable' THEN 1
        WHEN 'Difficult to Palpate' THEN 2
        WHEN 'Doppler' THEN 3
        WHEN 'Absent' THEN 4
        ELSE NULL
      END AS level
  FROM staging WHERE itemid IN (223934, 223943, 223935, 223947, 223936, 223948)
  UNION ALL
  SELECT stay_id, 'cough_effort' AS concept, itemid,
      CASE value
        WHEN 'Strong' THEN 0
        WHEN 'Weak' THEN 1
        WHEN 'None' THEN 2
        ELSE NULL
      END AS level
  FROM staging WHERE itemid IN (223991)
  UNION ALL
  SELECT stay_id, 'pupil_size' AS concept, itemid,
      CASE value
        WHEN 'Pinpoint' THEN 1
        WHEN '2mm' THEN 2
        WHEN '3mm' THEN 3
        WHEN '4mm' THEN 4
        WHEN '5mm' THEN 5
        WHEN '6mm' THEN 6
        WHEN '7mm' THEN 7
        WHEN 'Fully Dilated' THEN 8
        ELSE NULL
      END AS level
  FROM staging WHERE itemid IN (223907, 224733)
  UNION ALL
  SELECT stay_id, 'pupil_response' AS concept, itemid,
      CASE value
        WHEN 'Brisk' THEN 0
        WHEN 'Sluggish' THEN 1
        WHEN 'Non-reactive' THEN 2
        ELSE NULL
      END AS level
  FROM staging WHERE itemid IN (227121, 227288)
  UNION ALL
  SELECT stay_id, 'capillary_refill' AS concept, itemid,
      CASE value
        WHEN 'Normal <3 Seconds' THEN 0
        WHEN 'Abnormal >3 Seconds' THEN 1
        ELSE NULL
      END AS level
  FROM staging WHERE itemid IN (223951, 224308)
  UNION ALL
  SELECT stay_id, 'delirium' AS concept, itemid,
      CASE value
        WHEN 'Negative' THEN 0
        WHEN 'Positive' THEN 1
        ELSE NULL
      END AS level
  FROM staging WHERE itemid IN (228332)
  UNION ALL
  SELECT stay_id, 'edema' AS concept, itemid,
      CASE value
        WHEN 'None' THEN 0
        WHEN '2 mm' THEN 1
        WHEN '4 mm' THEN 2
        WHEN '6 mm' THEN 3
        WHEN '8 mm' THEN 4
        WHEN 'Anasarca' THEN 5
        ELSE NULL
      END AS level
  FROM staging WHERE itemid IN (224862)
),
agg AS (
  SELECT
    stay_id,
    MAX(IF(concept = 'heart_rhythm', level, NULL)) AS af_any,
    MIN(IF(concept = 'bowel_sounds', level, NULL)) AS bowel_sounds_min,
    MAX(IF(concept = 'bowel_sounds', level, NULL)) AS bowel_sounds_max,
    MAX(IF(concept = 'o2_device', level, NULL)) AS o2_device_max,
    MAX(IF(concept = 'tracheostomy', level, NULL)) AS tracheostomy_any,
    MAX(IF(concept = 'peripheral_pulses', level, NULL)) AS peripheral_pulses_max,
    MAX(IF(concept = 'cough_effort', level, NULL)) AS cough_effort_max,
    MIN(IF(concept = 'pupil_size', level, NULL)) AS pupil_size_min,
    MAX(IF(concept = 'pupil_size', level, NULL)) AS pupil_size_max,
    MAX(IF(concept = 'pupil_response', level, NULL)) AS pupil_response_max,
    MAX(IF(concept = 'capillary_refill', level, NULL)) AS capillary_refill_max,
    MAX(IF(concept = 'delirium', level, NULL)) AS delirium_any,
    MAX(IF(concept = 'edema', level, NULL)) AS edema_max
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
  lung.lung_sounds_abnormal_n,
  agg.af_any,
  agg.bowel_sounds_min,
  agg.bowel_sounds_max,
  agg.o2_device_max,
  agg.tracheostomy_any,
  agg.peripheral_pulses_max,
  agg.cough_effort_max,
  agg.pupil_size_min,
  agg.pupil_size_max,
  agg.pupil_response_max,
  agg.capillary_refill_max,
  agg.delirium_any,
  agg.edema_max
FROM `tesi-503322.thesis_mimic.icu_cohort` AS co
LEFT JOIN agg  USING (stay_id)
LEFT JOIN lung USING (stay_id);


SELECT * FROM `tesi-503322.thesis_mimic.icu_categorical_24h` ORDER BY stay_id;
