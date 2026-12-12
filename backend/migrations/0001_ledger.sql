-- The three tables Milestone 1 reads and writes (decision 67).
-- Money is integer cents. Every table keeps an account column.

CREATE TABLE accounts (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- One row per file taken in: its hash, dates and counts.
-- Never its name or its text, which can carry an account number (decision 61).
CREATE TABLE imports (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id     bigint NOT NULL REFERENCES accounts (id),
    source         text NOT NULL CHECK (source IN ('csv', 'statement')),
    sha256         text NOT NULL,
    first_date     date,
    last_date      date,
    rows_total     integer NOT NULL,
    rows_new       integer NOT NULL,
    rows_matched   integer NOT NULL,
    rows_enriched  integer NOT NULL,
    rows_unmatched integer NOT NULL,
    rows_ignored   integer NOT NULL,
    gaps           jsonb NOT NULL DEFAULT '[]',
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (account_id, sha256)
);

CREATE TABLE transactions (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id         bigint NOT NULL REFERENCES accounts (id),
    posted_date        date NOT NULL,
    purchase_date      date,
    amount_cents       bigint NOT NULL,
    balance_cents      bigint NOT NULL,
    description        text NOT NULL,
    raw_description    text,
    created_by_import  bigint NOT NULL REFERENCES imports (id),
    enriched_by_import bigint REFERENCES imports (id),
    created_at         timestamptz NOT NULL DEFAULT now()
);

-- For the identity rule. Not unique: a balance can return to the same figure
-- in one day, and both rows are real (decision 63).
CREATE INDEX transactions_account_amount_balance_idx
    ON transactions (account_id, amount_cents, balance_cents);

CREATE INDEX transactions_account_posted_date_idx
    ON transactions (account_id, posted_date);
