-- Create user if not exists (idempotent)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'scraping_user') THEN
        CREATE USER scraping_user WITH PASSWORD 'scraping_pass';
    END IF;
END
$$;

-- Create database if not exists
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_database WHERE datname = 'scraping_db') THEN
        CREATE DATABASE scraping_db OWNER scraping_user;
    END IF;
END
$$;

GRANT ALL PRIVILEGES ON DATABASE scraping_db TO scraping_user;