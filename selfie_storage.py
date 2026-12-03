import base64
import binascii
import io
import os
import re
from pathlib import Path

from PIL import Image, UnidentifiedImageError


MAX_SELFIE_BYTES = 512 * 1024
JPEG_PREFIX = "data:image/jpeg;base64,"


def clean_selfie(value):
    if not isinstance(value, str) or not value.startswith(JPEG_PREFIX):
        raise ValueError("A JPEG selfie is required")
    try:
        data = base64.b64decode(value[len(JPEG_PREFIX):], validate=True)
        if len(data) > MAX_SELFIE_BYTES:
            raise ValueError("Selfie exceeds the size limit")
        with Image.open(io.BytesIO(data), formats=["JPEG"]) as photo:
            if not all(160 <= side <= 1280 for side in photo.size):
                raise ValueError("Selfie dimensions are invalid")
            photo.load()
            with io.BytesIO() as output:
                # Re-encode pixels only and discard the original image metadata.
                photo.convert("RGB").save(output, format="JPEG", quality=86)
                return output.getvalue()
    except (binascii.Error, UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("Invalid selfie") from error


class StorageUnavailable(Exception):
    pass


def selfie_writer(database_path, *, local_demo, demo):
    values = [os.environ.get(name) for name in (
        "R2_ENDPOINT", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"
    )]
    prefix = "demo" if demo else "event"
    if all(values):
        import boto3
        from botocore.config import Config
        from botocore.exceptions import BotoCoreError, ClientError

        endpoint, bucket, access_key, secret_key = values
        if not re.fullmatch(r"https://[0-9a-f]{32}(?:\.(?:eu|us|fedramp))?\.r2\.cloudflarestorage\.com/?", endpoint):
            raise ValueError("Invalid R2_ENDPOINT")
        client = boto3.client(
            "s3", endpoint_url=endpoint, region_name="auto",
            aws_access_key_id=access_key, aws_secret_access_key=secret_key,
            config=Config(connect_timeout=3, read_timeout=6, retries={"total_max_attempts": 2},
                          request_checksum_calculation="when_required"),
        )

        def save(token, employee_id, photo):
            try:
                client.put_object(Bucket=bucket, Key=f"{prefix}/{token}.jpg", Body=photo,
                                  ContentType="image/jpeg", CacheControl="private, no-store",
                                  Metadata={"registration": base64.urlsafe_b64encode(employee_id.encode()).decode()})
            except (BotoCoreError, ClientError) as error:
                raise StorageUnavailable(type(error).__name__) from error

        return save

    if not any(values) and local_demo:
        folder = Path(database_path).parent / (Path(database_path).stem + "-selfies")

        def save(token, employee_id, photo):
            try:
                folder.mkdir(parents=True, exist_ok=True)
                (folder / f"{token}.jpg").write_bytes(photo)
            except OSError as error:
                raise StorageUnavailable(type(error).__name__) from error

        return save

    def unavailable(token, employee_id, photo):
        raise StorageUnavailable("R2 credentials are missing or incomplete")

    return unavailable
