CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    email         VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    created_at    TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS models (
    id         SERIAL PRIMARY KEY,
    name       VARCHAR(100) NOT NULL,
    version    VARCHAR(50)  NOT NULL,
    n_features INT,
    file_path  VARCHAR(255),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (name, version)
);

CREATE TABLE IF NOT EXISTS predictions (
    id            SERIAL PRIMARY KEY,
    user_id       INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    model_id      INT REFERENCES models(id),
    features      JSONB NOT NULL,
    prediction    INT,
    latency_ms    FLOAT,
    status        VARCHAR(20) NOT NULL DEFAULT 'success',
    error_message TEXT,
    created_at    TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_predictions_created_at ON predictions (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_predictions_model_id   ON predictions (model_id);

INSERT INTO models (name, version, n_features, file_path)
VALUES
    ('iris_rf', '1.0.0', 4, 'iris_rf/1.0.0/model.joblib'),
    ('iris_logreg', '1.0.0', 4, 'iris_logreg/1.0.0/model.joblib')
ON CONFLICT (name, version) DO NOTHING;
