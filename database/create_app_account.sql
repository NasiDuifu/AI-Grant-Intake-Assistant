-- =========================================================
-- Grant Intake & Readiness Assistant - limited database account
-- =========================================================
-- The program connects with this account, not with the postgres superuser (SRS NFR-SEC-3). The
-- account can log in and read and write the four tables of database/schema.sql, and nothing
-- else: it is not a superuser, cannot create databases or roles, cannot change or drop tables,
-- and cannot truncate them.
--
-- Run it as the database owner (for example postgres) AFTER database/schema.sql, in the database
-- the program uses. It is safe to run more than once; running it again changes the password and
-- repairs the privileges. Run it again whenever schema.sql adds a table.
--
--   psql -U postgres -d grant_db -v app_password="<a long random password>" -f database/create_app_account.sql
--
-- Optional: -v app_role=<name> uses another account name (the default is grant_app).
-- The password is only given on the command line and is never stored in this file. Put the same
-- password in backend/.env as DB_PASSWORD, and set DB_USER to the account name.
--
-- A note on the server log: if the server logs statements (log_statement = 'ddl' or 'all'), the
-- CREATE ROLE statement below, with its password, is written to that log. Turn that off while
-- running this file, or set the password afterwards with psql's \password command.
--
-- What the privileges are for:
--   SELECT                    the dashboard, the download and the read-back of a saved request
--   INSERT, UPDATE            saving a request, and saving it again from the same session
--   DELETE                    a repeated submit replaces the goals, budget items and partners
--   the id sequences          the SERIAL ids of new rows
-- Not given: TRUNCATE, REFERENCES, TRIGGER, CREATE on the schema, and ownership of anything.
-- (Every account can create temporary tables, which PostgreSQL grants to everyone by default;
-- they exist only for one connection and are not a change to the schema.)
-- =========================================================

\set ON_ERROR_STOP on

\if :{?app_password}
\else
    \echo 'app_password is required: -v app_password="<password>"'
    \quit
\endif

\if :{?app_role}
\else
    \set app_role grant_app
\endif

-- The account: created when it is missing, otherwise its settings are put back as they should be
SELECT format(
    '%s ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD %L',
    CASE WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_role') THEN 'ALTER' ELSE 'CREATE' END,
    :'app_role',
    :'app_password'
) \gexec

-- Nobody but the owner may create objects in the schema (older PostgreSQL versions allowed
-- everyone to)
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- Start from nothing, so running this again also takes back anything given by mistake
SELECT format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', :'app_role') \gexec
SELECT format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', :'app_role') \gexec
SELECT format('REVOKE ALL ON SCHEMA public FROM %I', :'app_role') \gexec

-- What the program needs
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), :'app_role') \gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'app_role') \gexec
SELECT format(
    'GRANT SELECT, INSERT, UPDATE, DELETE ON intake_requests, goals, budget, partners TO %I', :'app_role'
) \gexec
SELECT format(
    'GRANT USAGE, SELECT ON SEQUENCE intake_requests_id_seq, goals_id_seq, budget_id_seq, partners_id_seq TO %I',
    :'app_role'
) \gexec
