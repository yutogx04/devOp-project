import os
import time
from typing import Protocol

from minio import Minio
from minio.error import S3Error
from urllib3.exceptions import HTTPError


class ModelArtifactStore(Protocol):
    def object_name(self, name: str, version: str) -> str: ...

    def ensure_bucket(self) -> None: ...

    def exists(self, name: str, version: str) -> bool: ...

    def upload_if_missing(self, path: str, name: str, version: str) -> None: ...

    def download(self, name: str, version: str) -> str | None: ...


class MinioModelStore:
    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        bucket: str,
        secure: bool = False,
        cache_dir: str = "/tmp/mlops-model-cache",
    ) -> None:
        self.client = Minio(
            endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
        )
        self.bucket = bucket
        self.cache_dir = os.path.abspath(cache_dir)

    @staticmethod
    def object_name(name: str, version: str) -> str:
        return f"{name}/{version}/model.joblib"

    def ensure_bucket(self) -> None:
        for attempt in range(30):
            try:
                if self.client.bucket_exists(self.bucket):
                    return
                try:
                    self.client.make_bucket(self.bucket)
                except S3Error as exc:
                    if exc.code not in {"BucketAlreadyExists", "BucketAlreadyOwnedByYou"}:
                        raise
                    if not self.client.bucket_exists(self.bucket):
                        raise
                return
            except HTTPError as exc:
                if attempt == 29:
                    raise RuntimeError(
                        "S3-compatible storage endpoint unavailable while ensuring "
                        f"bucket '{self.bucket}'"
                    ) from exc
                time.sleep(1)

    def exists(self, name: str, version: str) -> bool:
        self.ensure_bucket()
        try:
            self.client.stat_object(self.bucket, self.object_name(name, version))
            return True
        except S3Error as exc:
            if exc.code in {"NoSuchKey", "NoSuchObject"}:
                return False
            raise

    def upload_if_missing(self, path: str, name: str, version: str) -> None:
        if not self.exists(name, version):
            self.client.fput_object(
                self.bucket,
                self.object_name(name, version),
                path,
                content_type="application/octet-stream",
            )

    def download(self, name: str, version: str) -> str | None:
        object_name = self.object_name(name, version)
        if not self.exists(name, version):
            return None

        destination = os.path.join(self.cache_dir, name, version, "model.joblib")
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        if os.path.isfile(destination) and os.path.getsize(destination) > 0:
            return destination

        temporary = f"{destination}.{os.getpid()}.tmp"
        try:
            self.client.fget_object(self.bucket, object_name, temporary)
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)
        return destination
