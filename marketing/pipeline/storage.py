"""Julkinen mediasäilö. Instagram ja TikTok hakevat kuvat/videot julkisesta URL:sta,
joten tiedostot ladataan S3-yhteensopivaan säilöön (suositus: Cloudflare R2 + oma
aliverkkotunnus, esim. media.brändi.fi, joka vahvistetaan myös TikTokissa)."""
from __future__ import annotations

import mimetypes
from pathlib import Path

from .settings import env


def configured() -> bool:
    return bool(env("MEDIA_S3_BUCKET") and env("MEDIA_PUBLIC_BASE_URL"))


_s3 = None


def _client():
    global _s3
    if _s3 is None:
        import boto3
        _s3 = boto3.client(
            "s3",
            endpoint_url=env("MEDIA_S3_ENDPOINT"),  # R2: https://<accountid>.r2.cloudflarestorage.com
            aws_access_key_id=env("MEDIA_S3_ACCESS_KEY_ID"),
            aws_secret_access_key=env("MEDIA_S3_SECRET_ACCESS_KEY"),
            region_name=env("MEDIA_S3_REGION", "auto"),
        )
    return _s3


def upload(path: str | Path, key: str) -> str:
    path = Path(path)
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    _client().upload_file(str(path), env("MEDIA_S3_BUCKET"), key,
                          ExtraArgs={"ContentType": ctype, "CacheControl": "public, max-age=31536000"})
    return f"{env('MEDIA_PUBLIC_BASE_URL').rstrip('/')}/{key}"


def upload_many(paths: list[str], prefix: str) -> list[str]:
    return [upload(p, f"{prefix}/{Path(p).name}") for p in paths]
