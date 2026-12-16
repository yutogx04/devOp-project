"""Factory pattern implementation for dynamic ML model loading and SQL metadata tracking."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import os
import re
import threading
from typing import Any

import joblib
from prometheus_client import Counter
from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    and_,
    create_engine,
    inspect,
    select,
    text,
)
from sqlalchemy.sql import func

from app.model_store import ModelArtifactStore

SAFE_IDENTIFIER_RE = re.compile(r"^[a-zA-Z0-9._-]+$")
MODEL_LOADS_TOTAL = Counter(
    "ml_model_loads_total",
    "Number of model artifacts loaded into the inference cache.",
)


class InvalidModelIdentifierError(ValueError):
    """Raised when a requested model name or version fails validation."""


class ModelNotFoundError(LookupError):
    """Raised when no registered or on-disk artifact matches the requested model."""


class ModelLoadError(RuntimeError):
    """Raised when a model artifact cannot be loaded or violates metadata."""


class FeatureCountError(ValueError):
    """Raised when input feature length does not match the model expectation."""

    def __init__(self, expected: int, got: int) -> None:
        self.expected = expected
        self.got = got
        super().__init__(f"Expected {expected} features, got {got}")


@dataclass(frozen=True)
class ModelMetadata:
    """Metadata describing a persisted ML model artifact."""

    name: str
    version: str
    file_path: str | None = None
    n_features: int | None = None
    model_id: int | None = None


class BaseMLModel(ABC):
    """Abstract base product produced by ModelFactory."""

    def __init__(self, metadata: ModelMetadata, raw_model: Any) -> None:
        self.metadata = metadata
        self.raw_model = raw_model
        self.model_type = type(raw_model).__name__

    @property
    def n_features(self) -> int:
        """Return expected input feature count."""
        inferred = getattr(self.raw_model, "n_features_in_", self.metadata.n_features)
        if inferred is None:
            raise ModelLoadError(
                f"Model '{self.metadata.name}:{self.metadata.version}' does not expose n_features_in_"
            )
        return int(inferred)

    def validate_features(self, features: list[float]) -> None:
        """Verify input vector length matches the loaded model."""
        expected = self.n_features
        if len(features) != expected:
            raise FeatureCountError(expected=expected, got=len(features))

    @abstractmethod
    def predict(self, features: list[float]) -> int | float:
        """Run inference on a single feature vector."""

    @abstractmethod
    def info(self) -> dict[str, Any]:
        """Return model metadata and runtime capabilities."""


class SklearnClassifierModel(BaseMLModel):
    """Concrete model wrapper for scikit-learn classifiers."""

    def predict(self, features: list[float]) -> int:
        self.validate_features(features)
        prediction = self.raw_model.predict([features])[0]
        return int(prediction)

    def info(self) -> dict[str, Any]:
        classes = [int(c) for c in getattr(self.raw_model, "classes_", [])]
        return {
            "id": self.metadata.model_id,
            "name": self.metadata.name,
            "model": self.model_type,
            "task": "classification",
            "version": self.metadata.version,
            "n_features": self.n_features,
            "classes": classes,
            "file_path": self.metadata.file_path,
        }


class SklearnRegressorModel(BaseMLModel):
    """Concrete model wrapper for scikit-learn regressors."""

    def predict(self, features: list[float]) -> float:
        self.validate_features(features)
        prediction = self.raw_model.predict([features])[0]
        return float(prediction)

    def info(self) -> dict[str, Any]:
        return {
            "id": self.metadata.model_id,
            "name": self.metadata.name,
            "model": self.model_type,
            "task": "regression",
            "version": self.metadata.version,
            "n_features": self.n_features,
            "classes": [],
            "file_path": self.metadata.file_path,
        }


class SqlModelRegistry:
    """SQLAlchemy-backed metadata store synced with the `models` SQL table."""

    def __init__(self, database_url: str) -> None:
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        self.engine = create_engine(database_url, connect_args=connect_args, pool_pre_ping=True)
        self.metadata = MetaData()
        self.models_table = Table(
            "models",
            self.metadata,
            Column("id", Integer, primary_key=True),
            Column("name", String(100), nullable=False),
            Column("version", String(50), nullable=False),
            Column("n_features", Integer, nullable=True),
            Column("file_path", String(255), nullable=True),
            Column("created_at", DateTime(timezone=True), server_default=func.now()),
            UniqueConstraint("name", "version"),
        )
        self.ensure_schema()

    def ensure_schema(self) -> None:
        """Create the models table if missing and ensure optional file_path column exists."""
        self.metadata.create_all(self.engine)
        existing_cols = {col["name"] for col in inspect(self.engine).get_columns("models")}
        if "file_path" not in existing_cols:
            with self.engine.begin() as conn:
                conn.execute(text("ALTER TABLE models ADD COLUMN file_path VARCHAR(255)"))

    @staticmethod
    def _row_to_metadata(row: Any) -> ModelMetadata:
        return ModelMetadata(
            model_id=int(row.id),
            name=row.name,
            version=row.version,
            n_features=int(row.n_features) if row.n_features is not None else None,
            file_path=row.file_path,
        )

    def get_metadata(self, name: str, version: str) -> ModelMetadata | None:
        """Fetch metadata for (name, version), or None if absent."""
        stmt = select(self.models_table).where(
            and_(self.models_table.c.name == name, self.models_table.c.version == version)
        )
        with self.engine.connect() as conn:
            row = conn.execute(stmt).first()
        return self._row_to_metadata(row) if row is not None else None

    def list_metadata(self) -> list[ModelMetadata]:
        """List all model metadata records ordered by id."""
        stmt = select(self.models_table).order_by(self.models_table.c.id.asc())
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).all()
        return [self._row_to_metadata(row) for row in rows]

    def upsert_metadata(
        self,
        name: str,
        version: str,
        n_features: int | None = None,
        file_path: str | None = None,
    ) -> ModelMetadata:
        """Insert or update metadata for (name, version) and return the stored record."""
        existing = self.get_metadata(name, version)
        if existing is None:
            stmt = self.models_table.insert().values(
                name=name,
                version=version,
                n_features=n_features,
                file_path=file_path,
            )
            with self.engine.begin() as conn:
                conn.execute(stmt)
            created = self.get_metadata(name, version)
            if created is None:
                raise ModelLoadError(f"Failed to persist metadata for {name}:{version}")
            return created

        updates: dict[str, Any] = {}
        if n_features is not None and existing.n_features != n_features:
            updates["n_features"] = n_features
        if file_path is not None and existing.file_path != file_path:
            updates["file_path"] = file_path

        if updates:
            stmt = (
                self.models_table.update()
                .where(self.models_table.c.id == existing.model_id)
                .values(**updates)
            )
            with self.engine.begin() as conn:
                conn.execute(stmt)
            refreshed = self.get_metadata(name, version)
            return refreshed if refreshed is not None else existing
        return existing


class ModelFactory:
    """Factory that discovers, resolves via SQL metadata, lazily loads, and caches ML models."""

    def __init__(
        self,
        models_dir: str,
        default_model_name: str = "iris_rf",
        default_model_version: str = "1.0.0",
        legacy_model_path: str | None = None,
        registry: SqlModelRegistry | None = None,
        artifact_store: ModelArtifactStore | None = None,
    ) -> None:
        self.models_dir = os.path.abspath(models_dir)
        self.default_model_name = default_model_name
        self.default_model_version = default_model_version
        self.legacy_model_path = os.path.abspath(legacy_model_path) if legacy_model_path else None
        self.registry = registry
        self.artifact_store = artifact_store
        self._cache: dict[tuple[str, str], BaseMLModel] = {}
        self._lock = threading.RLock()

    @staticmethod
    def validate_identifier(value: str, field_name: str) -> str:
        """Validate model names and versions to prevent path traversal."""
        if not value or value in {".", ".."} or not SAFE_IDENTIFIER_RE.match(value):
            raise InvalidModelIdentifierError(
                f"Invalid {field_name} '{value}'. Allowed characters: [a-zA-Z0-9._-]"
            )
        return value

    def _is_within_models_dir(self, path: str) -> bool:
        real_dir = os.path.realpath(self.models_dir)
        real_target = os.path.realpath(path)
        return real_target == real_dir or real_target.startswith(real_dir + os.sep)

    def _resolve_explicit_path(self, explicit_path: str) -> str | None:
        candidate = (
            explicit_path
            if os.path.isabs(explicit_path)
            else os.path.join(self.models_dir, explicit_path)
        )
        real_candidate = os.path.realpath(candidate)
        allowed_legacy = (
            self.legacy_model_path is not None
            and real_candidate == os.path.realpath(self.legacy_model_path)
        )
        if not (self._is_within_models_dir(real_candidate) or allowed_legacy):
            raise InvalidModelIdentifierError(
                f"Model file path '{explicit_path}' is outside the configured models directory"
            )
        return real_candidate if os.path.isfile(real_candidate) else None

    def resolve_path(
        self,
        name: str,
        version: str,
        explicit_path: str | None = None,
    ) -> str:
        """Resolve a (name, version) pair to an existing `.joblib` file path."""
        self.validate_identifier(name, "model_name")
        self.validate_identifier(version, "version")

        if explicit_path:
            resolved = self._resolve_explicit_path(explicit_path)
            if resolved:
                return resolved

        candidates = [
            os.path.join(self.models_dir, name, version, "model.joblib"),
            os.path.join(self.models_dir, name, f"{version}.joblib"),
            os.path.join(self.models_dir, f"{name}-{version}.joblib"),
            os.path.join(self.models_dir, f"{name}_{version}.joblib"),
            os.path.join(self.models_dir, f"{name}.joblib"),
        ]
        for candidate in candidates:
            if self._is_within_models_dir(candidate) and os.path.isfile(candidate):
                return os.path.realpath(candidate)

        if (
            name == self.default_model_name
            and version == self.default_model_version
            and self.legacy_model_path
            and os.path.isfile(self.legacy_model_path)
        ):
            return os.path.realpath(self.legacy_model_path)

        raise ModelNotFoundError(
            f"No joblib artifact found for model '{name}' version '{version}'"
        )

    def _to_stored_path(self, resolved_path: str) -> str:
        if self._is_within_models_dir(resolved_path):
            return os.path.relpath(resolved_path, self.models_dir).replace("\\", "/")
        return resolved_path

    def _resolve_artifact_path(
        self,
        name: str,
        version: str,
        explicit_path: str | None = None,
    ) -> str:
        if self.artifact_store is None:
            return self.resolve_path(name, version, explicit_path)

        cached_path = self.artifact_store.download(name, version)
        if cached_path is not None:
            return cached_path

        local_path = self.resolve_path(name, version, explicit_path)
        self.artifact_store.upload_if_missing(local_path, name, version)
        cached_path = self.artifact_store.download(name, version)
        if cached_path is None:
            raise ModelLoadError(
                f"Model artifact '{name}:{version}' was not available from the "
                "configured object store after upload"
            )
        return cached_path

    @staticmethod
    def _instantiate(raw_model: Any, metadata: ModelMetadata) -> BaseMLModel:
        """Factory dispatch returning the concrete BaseMLModel subclass for the loaded artifact."""
        if not hasattr(raw_model, "predict"):
            raise ModelLoadError(
                f"Loaded object for '{metadata.name}:{metadata.version}' has no predict() method"
            )

        actual_features = getattr(raw_model, "n_features_in_", None)
        if (
            metadata.n_features is not None
            and actual_features is not None
            and int(actual_features) != int(metadata.n_features)
        ):
            raise ModelLoadError(
                f"Metadata mismatch for '{metadata.name}:{metadata.version}': "
                f"SQL n_features={metadata.n_features}, artifact expects {int(actual_features)}"
            )

        if hasattr(raw_model, "classes_"):
            return SklearnClassifierModel(metadata=metadata, raw_model=raw_model)
        return SklearnRegressorModel(metadata=metadata, raw_model=raw_model)

    def get_model(self, name: str | None = None, version: str | None = None) -> BaseMLModel:
        """Return a cached model or dynamically load it from disk/SQL metadata on demand."""
        resolved_name = self.validate_identifier(name or self.default_model_name, "model_name")
        resolved_version = self.validate_identifier(version or self.default_model_version, "version")
        cache_key = (resolved_name, resolved_version)

        with self._lock:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached

            sql_meta = (
                self.registry.get_metadata(resolved_name, resolved_version)
                if self.registry is not None
                else None
            )
            artifact_path = self._resolve_artifact_path(
                resolved_name,
                resolved_version,
                explicit_path=sql_meta.file_path if sql_meta else None,
            )

            try:
                raw_model = joblib.load(artifact_path)
            except Exception as exc:
                raise ModelLoadError(
                    f"Failed to load joblib file '{artifact_path}': {exc}"
                ) from exc

            stored_path = (
                sql_meta.file_path
                if self.artifact_store is not None and sql_meta and sql_meta.file_path
                else (
                    self.artifact_store.object_name(resolved_name, resolved_version)
                    if self.artifact_store is not None
                    else self._to_stored_path(artifact_path)
                )
            )
            inferred_features = getattr(raw_model, "n_features_in_", None)
            n_features_val = int(inferred_features) if inferred_features is not None else None

            base_meta = ModelMetadata(
                model_id=sql_meta.model_id if sql_meta else None,
                name=resolved_name,
                version=resolved_version,
                n_features=(
                    sql_meta.n_features
                    if (sql_meta and sql_meta.n_features is not None)
                    else n_features_val
                ),
                file_path=stored_path,
            )

            instance = self._instantiate(raw_model, base_meta)

            if self.registry is not None:
                persisted = self.registry.upsert_metadata(
                    name=resolved_name,
                    version=resolved_version,
                    n_features=instance.n_features,
                    file_path=stored_path,
                )
                instance.metadata = persisted

            self._cache[cache_key] = instance
            MODEL_LOADS_TOTAL.inc()
            return instance

    def load_model(
        self,
        name: str | None = None,
        version: str | None = None,
        force_reload: bool = False,
    ) -> BaseMLModel:
        """Explicitly load (or reload) a model into the factory cache."""
        resolved_name = self.validate_identifier(name or self.default_model_name, "model_name")
        resolved_version = self.validate_identifier(version or self.default_model_version, "version")
        with self._lock:
            if force_reload:
                self._cache.pop((resolved_name, resolved_version), None)
            return self.get_model(resolved_name, resolved_version)

    def unload_model(self, name: str, version: str | None = None) -> bool:
        """Evict a loaded model from memory cache."""
        resolved_name = self.validate_identifier(name, "model_name")
        resolved_version = self.validate_identifier(version or self.default_model_version, "version")
        with self._lock:
            return self._cache.pop((resolved_name, resolved_version), None) is not None

    def register_model(
        self,
        name: str,
        version: str,
        n_features: int | None = None,
        file_path: str | None = None,
    ) -> ModelMetadata:
        """Register or update model metadata in SQL without loading it into memory."""
        self.validate_identifier(name, "model_name")
        self.validate_identifier(version, "version")
        resolved = self.resolve_path(name, version, explicit_path=file_path)
        stored_path = self._to_stored_path(resolved)
        if self.artifact_store is not None:
            self.artifact_store.upload_if_missing(resolved, name, version)
        if self.registry is None:
            return ModelMetadata(
                name=name,
                version=version,
                n_features=n_features,
                file_path=stored_path,
            )
        return self.registry.upsert_metadata(
            name=name,
            version=version,
            n_features=n_features,
            file_path=stored_path,
        )

    def discover_disk_models(self) -> list[ModelMetadata]:
        """Discover `.joblib` model artifacts present under `models_dir`."""
        discovered: dict[tuple[str, str], ModelMetadata] = {}

        if os.path.isdir(self.models_dir):
            for entry in sorted(os.listdir(self.models_dir)):
                entry_path = os.path.join(self.models_dir, entry)
                if os.path.isdir(entry_path) and SAFE_IDENTIFIER_RE.match(entry):
                    for sub in sorted(os.listdir(entry_path)):
                        sub_path = os.path.join(entry_path, sub)
                        if os.path.isdir(sub_path):
                            artifact = os.path.join(sub_path, "model.joblib")
                            if os.path.isfile(artifact) and SAFE_IDENTIFIER_RE.match(sub):
                                discovered[(entry, sub)] = ModelMetadata(
                                    name=entry,
                                    version=sub,
                                    file_path=self._to_stored_path(artifact),
                                )
                        elif sub.endswith(".joblib"):
                            version = sub[: -len(".joblib")]
                            if SAFE_IDENTIFIER_RE.match(version):
                                discovered.setdefault(
                                    (entry, version),
                                    ModelMetadata(
                                        name=entry,
                                        version=version,
                                        file_path=self._to_stored_path(sub_path),
                                    ),
                                )

        default_key = (self.default_model_name, self.default_model_version)
        if (
            default_key not in discovered
            and self.legacy_model_path
            and os.path.isfile(self.legacy_model_path)
        ):
            discovered[default_key] = ModelMetadata(
                name=self.default_model_name,
                version=self.default_model_version,
                file_path=self._to_stored_path(self.legacy_model_path),
            )

        return list(discovered.values())

    def sync_registry(self) -> list[ModelMetadata]:
        """Register any discovered on-disk models into the SQL metadata store."""
        disk_models = self.discover_disk_models()
        if self.artifact_store is not None:
            self.artifact_store.ensure_bucket()
            for meta in disk_models:
                local_path = self.resolve_path(
                    meta.name,
                    meta.version,
                    explicit_path=meta.file_path,
                )
                self.artifact_store.upload_if_missing(local_path, meta.name, meta.version)
        if self.registry is None:
            return disk_models

        synced: list[ModelMetadata] = []
        for meta in disk_models:
            existing = self.registry.get_metadata(meta.name, meta.version)
            if existing is None or existing.file_path is None:
                synced.append(
                    self.registry.upsert_metadata(
                        name=meta.name,
                        version=meta.version,
                        n_features=existing.n_features if existing else meta.n_features,
                        file_path=meta.file_path,
                    )
                )
            else:
                synced.append(existing)
        return synced

    def list_models(self) -> list[dict[str, Any]]:
        """List all known models across SQL metadata and disk, with load state."""
        with self._lock:
            combined: dict[tuple[str, str], ModelMetadata] = {}
            for disk_meta in self.discover_disk_models():
                combined[(disk_meta.name, disk_meta.version)] = disk_meta

            if self.registry is not None:
                for sql_meta in self.registry.list_metadata():
                    combined[(sql_meta.name, sql_meta.version)] = sql_meta

            results: list[dict[str, Any]] = []
            for key in sorted(combined):
                meta = combined[key]
                loaded_model = self._cache.get(key)
                resolved_path = meta.file_path
                if self.artifact_store is not None:
                    file_exists = self.artifact_store.exists(meta.name, meta.version)
                else:
                    file_exists = False
                    try:
                        resolved_path = self._to_stored_path(
                            self.resolve_path(
                                meta.name,
                                meta.version,
                                explicit_path=meta.file_path,
                            )
                        )
                        file_exists = True
                    except (ModelNotFoundError, InvalidModelIdentifierError):
                        file_exists = False

                results.append(
                    {
                        "id": meta.model_id,
                        "name": meta.name,
                        "version": meta.version,
                        "n_features": loaded_model.n_features if loaded_model else meta.n_features,
                        "model": loaded_model.model_type if loaded_model else None,
                        "file_path": resolved_path,
                        "file_exists": file_exists,
                        "loaded": loaded_model is not None,
                    }
                )
            return results
