"""Train and export versioned Iris classification models as joblib artifacts."""

import os
import joblib
from sklearn.datasets import load_iris
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.getenv("MODELS_DIR", os.path.join(BASE_DIR, "model"))


def train_and_save_models(output_dir: str = MODELS_DIR) -> list[str]:
    """Train sample models on the Iris dataset and save them as joblib files."""
    features, target = load_iris(return_X_y=True)

    catalog = [
        (
            "iris_rf",
            "1.0.0",
            RandomForestClassifier(n_estimators=50, random_state=42),
        ),
        (
            "iris_logreg",
            "1.0.0",
            LogisticRegression(max_iter=300, random_state=42),
        ),
    ]

    saved_paths: list[str] = []
    for name, version, estimator in catalog:
        estimator.fit(features, target)
        model_dir = os.path.join(output_dir, name, version)
        os.makedirs(model_dir, exist_ok=True)
        artifact_path = os.path.join(model_dir, "model.joblib")
        joblib.dump(estimator, artifact_path)
        saved_paths.append(artifact_path)
        print(f"Saved {name}:{version} -> {artifact_path}")

    legacy_path = os.path.join(output_dir, "model.joblib")
    if not os.path.exists(legacy_path):
        rf_model = catalog[0][2]
        joblib.dump(rf_model, legacy_path)
        saved_paths.append(legacy_path)
        print(f"Saved default legacy artifact -> {legacy_path}")

    return saved_paths


if __name__ == "__main__":
    train_and_save_models()
