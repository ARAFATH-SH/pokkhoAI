"""Streams an uploaded file to a temp file on disk while hashing it (sha256) and counting bytes.

The whole file is never held in memory: it is read in CHUNK-sized parts, so a 100 MB upload
costs about one chunk of RAM. The count is checked as it grows and the upload is aborted the moment
it passes the limit, whatever Content-Length claimed.
"""

import asyncio
import hashlib
import os
from dataclasses import dataclass

from fastapi import UploadFile

from app.documents.validation import DocumentRejected

CHUNK = 1024 * 1024


@dataclass(frozen=True)
class SpooledUpload:
    path: str
    size: int
    sha256: bytes


async def spool_upload(file: UploadFile, directory: str, max_bytes: int) -> SpooledUpload:
    declared = file.size
    if declared is not None and declared > max_bytes:  # declared size first: refuse before reading
        raise DocumentRejected("file_too_large", _too_large(max_bytes), status_code=413)
    path = os.path.join(directory, "upload")
    digest = hashlib.sha256()
    size = 0
    with open(path, "wb") as out:
        while chunk := await file.read(CHUNK):
            size += len(chunk)
            if size > max_bytes:  # running count: abort, never finish reading
                raise DocumentRejected("file_too_large", _too_large(max_bytes), status_code=413)
            digest.update(chunk)
            await asyncio.to_thread(out.write, chunk)
    return SpooledUpload(path, size, digest.digest())


def _too_large(max_bytes: int) -> str:
    return f"Files may be at most {max_bytes // (1024 * 1024)} MB."
