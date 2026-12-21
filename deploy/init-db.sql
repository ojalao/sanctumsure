-- Creates the two database roles. Run once as a superuser; change passwords.
CREATE ROLE sanctumsure_owner LOGIN PASSWORD 'devowner';
CREATE ROLE sanctumsure_app LOGIN PASSWORD 'devapp';   -- no BYPASSRLS, not table owner
CREATE DATABASE sanctumsure OWNER sanctumsure_owner;
\c sanctumsure
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
