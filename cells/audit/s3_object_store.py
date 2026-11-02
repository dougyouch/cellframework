from pathlib import Path

from cells.aws.client_factory import ClientFactory


class S3ObjectStore:
    """Uploads files to one S3 bucket, with server-side encryption requested on every object."""

    def __init__(self, client_factory: ClientFactory, bucket: str, kms_key_id: str):
        self._client_factory = client_factory
        self._bucket = bucket
        self._kms_key_id = kms_key_id

    async def put(self, key: str, path: Path) -> None:
        async with self._client_factory() as client:
            await client.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=path.read_bytes(),
                ServerSideEncryption="aws:kms",
                SSEKMSKeyId=self._kms_key_id,
            )
