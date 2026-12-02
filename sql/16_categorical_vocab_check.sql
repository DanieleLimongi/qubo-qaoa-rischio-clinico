-- Generata da src/build_categorical_spec.py. Non modificare a mano:
-- cambiare le mappe nello script e rigenerare.

-- Controllo del vocabolario: ogni valore osservato nella finestra, con la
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
    WHEN itemid IN (224004) AND value IN ('Absent', 'Hypoactive', 'Present', 'Hyperactive') THEN 'mappato'
    WHEN itemid IN (226732) AND value IN ('None', 'Nasal cannula', 'Oxymizer', 'Face tent', 'Aerosol-cool', 'Medium conc mask', 'Non-rebreather', 'Venti mask', 'Ultrasonic neb', 'Trach mask', 'T-piece', 'High flow nasal cannula', 'High flow neb', 'CPAP mask', 'Bipap mask', 'Endotracheal tube', 'Tracheostomy tube') THEN 'mappato'
    WHEN itemid IN (226732) AND value IN ('Other', 'Vapomist') THEN 'NULL dichiarato'
    WHEN itemid IN (223934, 223943, 223935, 223947, 223936, 223948) AND value IN ('Easily Palpable', 'Strong/Palpable', 'Weak Palpable', 'Difficult to Palpate', 'Doppler', 'Absent') THEN 'mappato'
    WHEN itemid IN (223934, 223943, 223935, 223947, 223936, 223948) AND value IN ('Not Applicable') THEN 'NULL dichiarato'
    WHEN itemid IN (223991) AND value IN ('Strong', 'Weak', 'None') THEN 'mappato'
    WHEN itemid IN (223907, 224733) AND value IN ('Pinpoint', '2mm', '3mm', '4mm', '5mm', '6mm', '7mm', 'Fully Dilated') THEN 'mappato'
    WHEN itemid IN (223907, 224733) AND value IN ('Surgical') THEN 'NULL dichiarato'
    WHEN itemid IN (227121, 227288) AND value IN ('Brisk', 'Sluggish', 'Non-reactive') THEN 'mappato'
    WHEN itemid IN (223951, 224308) AND value IN ('Normal <3 Seconds', 'Abnormal >3 Seconds') THEN 'mappato'
    WHEN itemid IN (228332) AND value IN ('Negative', 'Positive') THEN 'mappato'
    WHEN itemid IN (228332) AND value IN ('UTA') THEN 'NULL dichiarato'
    WHEN itemid IN (224862) AND value IN ('None', '2 mm', '4 mm', '6 mm', '8 mm', 'Anasarca') THEN 'mappato'
    WHEN itemid IN (223986, 223988, 223987, 223989) THEN 'mappato da regola'
    WHEN itemid IN (220048) THEN 'mappato da regola'
    ELSE 'NON MAPPATO'
  END AS sorte
FROM `tesi-503322.thesis_mimic.cat_staging_24h`
GROUP BY itemid, value
ORDER BY itemid, n_stay DESC;
