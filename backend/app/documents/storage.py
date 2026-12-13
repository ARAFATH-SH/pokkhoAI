"""Object storage for case documents and profile photos (MinIO/B2 via the minio client).

Document keys are cases/{case_id}/documents/{document_id}; profile photos are
users/{user_id}/avatar/{avatar_id}-{size}.webp (app.lawyer.avatar). Bucket and credentials
come from Settings (environment). Missing configuration raises
StorageNotConfigured, which endpoints report as NOT_CONFIGURED.
"""

import io
from typing import Protocol
from uuid import UUID

from app.config import Settings


class StorageNotConfigured(RuntimeError):
    pass


class ObjectStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...

    def get(self, key: str) -> bytes: ...

    def put_file(self, key: str, path: str, content_type: str) -> None: ...

    def get_file(self, key: str, path: str) -> None: ...

    def delete(self, key: str) -> None: ...


def document_key(case_id: UUID, document_id: UUID) -> str:
    return f"cases/{case_id}/documents/{document_id}"


class MinioStore:
    def __init__(self, settings: Settings):
        from minio import Minio

        if not all((settings.minio_endpoint, settings.minio_access_key, settings.minio_secret_key,
                    settings.minio_bucket)):
            raise StorageNotConfigured("MinIO endpoint, credentials, and bucket are required")
        endpoint = settings.minio_endpoint
        if "://" in endpoint or "/" in endpoint:
            # The minio client rejects paths; B2 wants e.g. s3.us-west-004.backblazeb2.com
            raise StorageNotConfigured("MINIO_ENDPOINT must be host[:port] only (no https://, no path)")
        self.bucket = settings.minio_bucket
        self.client = Minio(
            endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key.get_secret_value(),
            secure=settings.minio_secure,
            region=settings.minio_region or None,
        )
        self._create_bucket = settings.app_env != "production"
        self._bucket_ready = False

    def _ensure_bucket(self) -> None:
        if self._bucket_ready:
            return
        if not self.client.bucket_exists(self.bucket):
            if not self._create_bucket:
                raise StorageNotConfigured("Document bucket does not exist")
            self.client.make_bucket(self.bucket)
        self._bucket_ready = True

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self._ensure_bucket()
        self.client.put_object(self.bucket, key, io.BytesIO(data), len(data), content_type=content_type)

    def put_file(self, key: str, path: str, content_type: str) -> None:
        """Streams the file from disk in parts; the whole file is never held in memory."""
        self._ensure_bucket()
        self.client.fput_object(self.bucket, key, path, content_type=content_type)

    def get_file(self, key: str, path: str) -> None:
        self.client.fget_object(self.bucket, key, path)

    def get(self, key: str) -> bytes:
        response = self.client.get_object(self.bucket, key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    def delete(self, key: str) -> None:
        self.client.remove_object(self.bucket, key)


def get_store(settings: Settings) -> ObjectStore:
    return MinioStore(settings)
