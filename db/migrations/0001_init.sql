-- 0001_init.sql — initial RecoveryJet schema
-- Canonical source of truth for the database. The SQLAlchemy models in app/models
-- mirror this; they never create tables themselves.

-- Enum types ---------------------------------------------------------------
CREATE TYPE recovery_result AS ENUM (
    'not_answered', 'hung_up', 'accepted', 'denied', 'voicemail'
);

CREATE TYPE call_direction AS ENUM ('incoming', 'outgoing');

-- updated_at maintenance ---------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- client -------------------------------------------------------------------
CREATE TABLE client (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          VARCHAR(255) NOT NULL,
    minutes_saved INTEGER NOT NULL DEFAULT 0,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_client_updated BEFORE UPDATE ON client
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- customer -----------------------------------------------------------------
CREATE TABLE customer (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name            VARCHAR(255) NOT NULL,
    salutation      VARCHAR(50),
    birthdate       DATE,
    flexibility     DOUBLE PRECISION NOT NULL DEFAULT 0.5
                        CHECK (flexibility >= 0 AND flexibility <= 1),
    agent_learnings TEXT,
    phone_number    VARCHAR(32),
    client_id       BIGINT NOT NULL REFERENCES client(id) ON DELETE CASCADE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX ix_customer_client_id ON customer(client_id);

CREATE TRIGGER trg_customer_updated BEFORE UPDATE ON customer
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- appointment --------------------------------------------------------------
CREATE TABLE appointment (
    id                     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    start_time             TIMESTAMPTZ NOT NULL,
    end_time               TIMESTAMPTZ NOT NULL,
    earliest_possible_date DATE,
    cancelled              BOOLEAN NOT NULL DEFAULT FALSE,
    recovering             BOOLEAN NOT NULL DEFAULT FALSE,
    customer_id            BIGINT NOT NULL REFERENCES customer(id) ON DELETE CASCADE,
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at             TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX ix_appointment_customer_id ON appointment(customer_id);

CREATE TRIGGER trg_appointment_updated BEFORE UPDATE ON appointment
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- recovery_call ------------------------------------------------------------
CREATE TABLE recovery_call (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    result         recovery_result NOT NULL,
    direction      call_direction NOT NULL,
    start_time     TIMESTAMPTZ NOT NULL,
    end_time       TIMESTAMPTZ,
    transcript     TEXT,
    appointment_id BIGINT NOT NULL REFERENCES appointment(id) ON DELETE CASCADE,
    customer_id    BIGINT NOT NULL REFERENCES customer(id) ON DELETE CASCADE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX ix_recovery_call_appointment_id ON recovery_call(appointment_id);
CREATE INDEX ix_recovery_call_customer_id ON recovery_call(customer_id);

CREATE TRIGGER trg_recovery_call_updated BEFORE UPDATE ON recovery_call
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
