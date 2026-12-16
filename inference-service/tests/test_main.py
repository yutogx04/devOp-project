"""Unit and integration tests for inference-service endpoints and ModelFactory."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient
import joblib
import numpy as np
import pytest
from sklearn.datasets import load_iris
from sklearn.linear_model import LinearRegression, LogisticRegression

from app import main as app_main
from app.model_factory import (
    ModelFactory,
    ModelLoadError,
    SklearnClassifierModel,
    SklearnRegressorModel,
    SqlModelRegistry,
)
from app.model_store import MinioModelStore

client = TestClient(app_main.app)


def _create_sample_artifacts(models_dir: Path) -> None:
    features, target = load_iris(return_X_y=True)

    clf = LogisticRegression(max_iter=300, random_state=42)
    clf.fit(features, target)
    clf_dir = models_dir / "iris_logreg" / "1.0.0"
    clf_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(clf, clf_dir / "model.joblib")

    reg = LinearRegression()
    reg_x = np.array([[1.0, 2.0], [2.0, 4.0], [3.0, 6.0], [4.0, 8.0]])
    reg_y = np.array([3.0, 6.0, 9.0, 12.0])
    reg.fit(reg_x, reg_y)
    reg_dir = models_dir / "linreg" / "1.0.0"
    reg_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(reg, reg_dir / "model.joblib")


def test_factory_uses_garage_defaults_for_minio_backend(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    settings = {}

    class CapturingStore:
        def __init__(self, **kwargs):
            settings.update(kwargs)

        def ensure_bucket(self):
            pass

    monkeypatch.setattr(app_main, "MODEL_STORAGE_BACKEND", "minio")
    monkeypatch.setattr(app_main, "MODELS_DIR", str(tmp_path / "empty-models"))
    monkeypatch.setattr(app_main, "MODEL_PATH", str(tmp_path / "missing-model.joblib"))
    for key in (
        "MINIO_ENDPOINT",
        "MINIO_ACCESS_KEY",
        "MINIO_SECRET_KEY",
        "MINIO_BUCKET",
        "MINIO_SECURE",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(app_main, "MinioModelStore", CapturingStore)

    app_main.build_factory(database_url="")

    assert settings == {
        "endpoint": "garage:3900",
        "access_key": "GK00000000000000000000000000000000",
        "secret_key": "0000000000000000000000000000000000000000000000000000000000000000",
        "bucket": "mlops-models",
        "secure": False,
    }


def test_health():
    """Verify liveness endpoint returns ok."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_metrics_endpoint():
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "ml_model_loads_total" in response.text
    assert "http_requests_total" in response.text


def test_factory_loads_artifact_from_object_store(tmp_path: Path):
    _create_sample_artifacts(tmp_path)

    class FakeArtifactStore:
        def __init__(self):
            self.objects = {}
            self.cache_dir = tmp_path / "cache"

        @staticmethod
        def object_name(name, version):
            return f"{name}/{version}/model.joblib"

        def ensure_bucket(self):
            return None

        def exists(self, name, version):
            return self.object_name(name, version) in self.objects

        def upload_if_missing(self, path, name, version):
            key = self.object_name(name, version)
            self.objects.setdefault(key, Path(path).read_bytes())

        def download(self, name, version):
            key = self.object_name(name, version)
            content = self.objects.get(key)
            if content is None:
                return None
            destination = self.cache_dir / name / version / "model.joblib"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
            return str(destination)

    store = FakeArtifactStore()
    factory = ModelFactory(
        models_dir=str(tmp_path),
        default_model_name="iris_logreg",
        default_model_version="1.0.0",
        artifact_store=store,
    )
    factory.sync_registry()

    (tmp_path / "iris_logreg" / "1.0.0" / "model.joblib").unlink()
    loaded = factory.get_model("iris_logreg", "1.0.0")

    assert loaded.predict([5.1, 3.5, 1.4, 0.2]) in (0, 1, 2)


def test_minio_store_downloads_and_caches_artifact(tmp_path: Path):
    store = MinioModelStore(
        endpoint="localhost:9000",
        access_key="test",
        secret_key="test",
        bucket="models",
        cache_dir=str(tmp_path / "cache"),
    )

    class FakeClient:
        downloads = 0

        def bucket_exists(self, bucket):
            assert bucket == "models"
            return True

        def stat_object(self, bucket, object_name):
            assert bucket == "models"
            assert object_name == "iris_rf/1.0.0/model.joblib"
            return object()

        def fget_object(self, bucket, object_name, path):
            assert bucket == "models"
            assert object_name == "iris_rf/1.0.0/model.joblib"
            self.downloads += 1
            Path(path).write_bytes(b"model artifact")

    client = FakeClient()
    store.client = client

    artifact_path = store.download("iris_rf", "1.0.0")

    assert artifact_path is not None
    assert Path(artifact_path).read_bytes() == b"model artifact"
    assert store.download("iris_rf", "1.0.0") == artifact_path
    assert client.downloads == 1


def test_model_info():
    """Verify default model metadata endpoint remains backward compatible."""
    response = client.get("/model-info")
    assert response.status_code == 200
    body = response.json()
    assert body["n_features"] == 4
    assert body["model"] == "RandomForestClassifier"


def test_predict_valid():
    """Verify default prediction returns an Iris class index."""
    response = client.post("/predict", json={"features": [5.1, 3.5, 1.4, 0.2]})
    assert response.status_code == 200
    body = response.json()
    assert body["prediction"] in (0, 1, 2)
    assert body["model_name"] == "iris_rf"


def test_predict_wrong_feature_count():
    """Verify mismatched feature vector length returns HTTP 422."""
    response = client.post("/predict", json={"features": [1.0, 2.0]})
    assert response.status_code == 422


def test_factory_selects_classifier_and_regressor(tmp_path: Path):
    """Verify ModelFactory instantiates different subclasses for classifier vs regressor."""
    _create_sample_artifacts(tmp_path)
    factory = ModelFactory(
        models_dir=str(tmp_path),
        default_model_name="iris_logreg",
        default_model_version="1.0.0",
    )

    classifier = factory.get_model("iris_logreg", "1.0.0")
    assert isinstance(classifier, SklearnClassifierModel)
    assert classifier.predict([5.1, 3.5, 1.4, 0.2]) in (0, 1, 2)

    regressor = factory.get_model("linreg", "1.0.0")
    assert isinstance(regressor, SklearnRegressorModel)
    pred = regressor.predict([5.0, 10.0])
    assert isinstance(pred, float)
    assert abs(pred - 15.0) < 1e-5


def test_factory_lazy_load_cache_and_unload(tmp_path: Path, monkeypatch):
    """Verify dynamic on-demand load, listing, unload, and lazy reload via HTTP."""
    _create_sample_artifacts(tmp_path)
    db_path = tmp_path / "models.db"
    registry = SqlModelRegistry(f"sqlite:///{db_path}")
    temp_factory = ModelFactory(
        models_dir=str(tmp_path),
        default_model_name="iris_logreg",
        default_model_version="1.0.0",
        registry=registry,
    )
    temp_factory.sync_registry()
    monkeypatch.setattr(app_main, "factory", temp_factory)

    listing = client.get("/models")
    assert listing.status_code == 200
    models_by_name = {m["name"]: m for m in listing.json()["models"]}
    assert models_by_name["iris_logreg"]["loaded"] is False
    assert models_by_name["linreg"]["loaded"] is False

    load_resp = client.post(
        "/models/load",
        json={"model_name": "iris_logreg", "version": "1.0.0"},
    )
    assert load_resp.status_code == 200
    assert load_resp.json()["model"]["n_features"] == 4

    after_load = {m["name"]: m for m in client.get("/models").json()["models"]}
    assert after_load["iris_logreg"]["loaded"] is True

    unload_resp = client.post(
        "/models/unload",
        json={"model_name": "iris_logreg", "version": "1.0.0"},
    )
    assert unload_resp.status_code == 200
    assert unload_resp.json()["status"] == "unloaded"

    pred_resp = client.post(
        "/predict",
        json={"features": [5.0, 10.0], "model_name": "linreg", "version": "1.0.0"},
    )
    assert pred_resp.status_code == 200
    assert abs(pred_resp.json()["prediction"] - 15.0) < 1e-5


def test_sql_metadata_mismatch_and_invalid_identifiers(tmp_path: Path, monkeypatch):
    """Verify SQL n_features mismatch, missing model 404, and path traversal rejection."""
    _create_sample_artifacts(tmp_path)
    registry = SqlModelRegistry(f"sqlite:///{tmp_path / 'meta.db'}")
    registry.upsert_metadata(
        name="iris_logreg",
        version="1.0.0",
        n_features=99,
        file_path=os.path.join("iris_logreg", "1.0.0", "model.joblib"),
    )
    temp_factory = ModelFactory(
        models_dir=str(tmp_path),
        default_model_name="iris_logreg",
        default_model_version="1.0.0",
        registry=registry,
    )
    monkeypatch.setattr(app_main, "factory", temp_factory)

    with pytest.raises(ModelLoadError):
        temp_factory.get_model("iris_logreg", "1.0.0")

    missing = client.post(
        "/predict",
        json={"features": [1.0, 2.0], "model_name": "does_not_exist", "version": "1.0.0"},
    )
    assert missing.status_code == 404

    traversal = client.post(
        "/predict",
        json={"features": [1.0, 2.0], "model_name": "../../etc/passwd", "version": "1.0.0"},
    )
    assert traversal.status_code == 400


def test_register_model_endpoint(tmp_path: Path, monkeypatch):
    """Verify explicit model registration records SQL metadata without loading eagerly."""
    _create_sample_artifacts(tmp_path)
    registry = SqlModelRegistry(f"sqlite:///{tmp_path / 'reg.db'}")
    temp_factory = ModelFactory(
        models_dir=str(tmp_path),
        default_model_name="iris_logreg",
        default_model_version="1.0.0",
        registry=registry,
    )
    monkeypatch.setattr(app_main, "factory", temp_factory)

    resp = client.post(
        "/models/register",
        json={"model_name": "linreg", "version": "1.0.0", "n_features": 2},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "registered"
    assert body["model"]["id"] is not None
    assert body["model"]["n_features"] == 2

    listed = {m["name"]: m for m in client.get("/models").json()["models"]}
    assert listed["linreg"]["loaded"] is False
    assert listed["linreg"]["n_features"] == 2
