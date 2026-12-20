CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    is_test BOOLEAN NOT NULL DEFAULT FALSE,
    bonus INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO users (email, is_test, bonus) VALUES
    ('alice@example.com', FALSE, 100),
    ('bob@example.com',   FALSE, 50),
    ('carol@example.com', FALSE, 0)
ON CONFLICT (email) DO NOTHING;

INSERT INTO users (email, is_test, bonus) VALUES
    ('test1@example.com', TRUE, 0),
    ('test2@example.com', TRUE, 0),
    ('test3@example.com', TRUE, 0),
    ('test4@example.com', TRUE, 0),
    ('test5@example.com', TRUE, 0)
ON CONFLICT (email) DO NOTHING;
