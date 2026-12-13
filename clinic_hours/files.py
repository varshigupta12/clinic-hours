"""Private, immutable objects. DB rows contain opaque keys only."""

import os
import re
from io import BytesIO
from uuid import uuid4

from PIL import Image, UnidentifiedImageError
from pillow_heif import register_heif_opener

from .db import root


def store(data: bytes, suffix: str):
    key = uuid4().hex + "." + suffix
    if bucket := os.getenv("CLINIC_BUCKET"):
        import boto3

        boto3.client("s3").put_object(Bucket=bucket, Key=key, Body=data, ServerSideEncryption="AES256")
    else:
        folder = root() / "objects"
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        (folder / key).write_bytes(data)
    return key


def fetch(key: str):
    if not re.fullmatch(r"[0-9a-f]{32}\.(png|pdf|jpg|heic)", key):
        raise ValueError("Invalid document reference.")
    if bucket := os.getenv("CLINIC_BUCKET"):
        import boto3

        return boto3.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read()
    return (root() / "objects" / key).read_bytes()


def receipt(data: bytes):
    if len(data) > 10 * 1024 * 1024:
        raise ValueError("Choose an image smaller than 10 MB.")
    register_heif_opener()
    try:
        with Image.open(BytesIO(data)) as image:
            fmt = {"JPEG": "jpg", "PNG": "png", "HEIF": "heic"}.get(image.format or "")
            if not fmt or image.width * image.height > 30_000_000:
                raise ValueError("Choose a JPEG, PNG or HEIC image under 30 megapixels.")
            image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("That file could not be read as a receipt image.") from exc
    return store(data, fmt)
