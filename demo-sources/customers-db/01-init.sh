#!/bin/sh
# Demo customer database (PostgreSQL). Local development data only.
# Creates the crm.clients table, a handful of customers and a read-only role
# that Nexora uses to connect. Runs once, when the volume is first created.
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v reader_password="$CUSTOMERS_DB_READER_PASSWORD" <<'SQL'
CREATE SCHEMA crm;

CREATE TABLE crm.clients (
    client_id     varchar(20) PRIMARY KEY,
    full_name     varchar(200) NOT NULL,
    company_name  varchar(200),
    email         varchar(320),
    city          varchar(100),
    segment       varchar(40),
    created_at    timestamptz NOT NULL DEFAULT now()
);

INSERT INTO crm.clients (client_id, full_name, company_name, email, city, segment, created_at) VALUES
  ('C-1001', 'Hamza Qureshi',   'Qureshi Traders',        'hamza@qureshitraders.pk',  'Lahore',     'wholesale', '2025-02-11T09:00:00Z'),
  ('C-1002', 'Sana Malik',      'Malik Textiles',         'sana@maliktextiles.pk',    'Faisalabad', 'enterprise','2025-03-02T09:00:00Z'),
  ('C-1003', 'Usman Tariq',     'Tariq General Store',    'usman@tariqstore.pk',      'Multan',     'retail',    '2025-04-18T09:00:00Z'),
  ('C-1004', 'Mehwish Iqbal',   'Iqbal Pharma',           'mehwish@iqbalpharma.pk',   'Karachi',    'enterprise','2025-05-21T09:00:00Z'),
  ('C-1005', 'Faisal Raza',     'Raza Electronics',       'faisal@razaelec.pk',       'Islamabad',  'retail',    '2025-06-09T09:00:00Z'),
  ('C-1006', 'Nadia Hussain',   'Hussain Foods',          'nadia@hussainfoods.pk',    'Karachi',    'wholesale', '2025-07-14T09:00:00Z'),
  ('C-1007', 'Omar Siddiqui',   'Siddiqui Logistics',     'omar@siddiquilog.pk',      'Rawalpindi', 'enterprise','2025-08-30T09:00:00Z'),
  ('C-1008', 'Ayesha Farooq',   'Farooq Interiors',       'ayesha@farooqinteriors.pk','Lahore',     'retail',    '2025-09-12T09:00:00Z'),
  ('C-1009', 'Kamran Sheikh',   NULL,                     NULL,                       'Peshawar',   'retail',    '2025-10-05T09:00:00Z'),
  ('C-1010', 'Zainab Ali',      'Ali Construction',       'zainab@aliconstruction.pk','Quetta',     'enterprise','2025-11-20T09:00:00Z');

CREATE ROLE nexora_reader LOGIN PASSWORD :'reader_password';
ALTER ROLE nexora_reader SET default_transaction_read_only = on;
GRANT USAGE ON SCHEMA crm TO nexora_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA crm TO nexora_reader;
SQL
