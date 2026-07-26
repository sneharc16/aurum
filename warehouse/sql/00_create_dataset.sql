-- AURUM uses BigQuery Standard SQL exclusively.
CREATE SCHEMA IF NOT EXISTS aurum
OPTIONS (
  description = 'AURUM synthetic benefit-value analytics prototype',
  location = 'US'
);
