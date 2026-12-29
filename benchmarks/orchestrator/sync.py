import json
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

METADATA_TOKEN = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
UPLOAD = "https://storage.googleapis.com/upload/storage/v1/b/{bucket}/o?uploadType=media&name={name}"


class BucketUploader :

    def __init__(self, destination : str, opener=urllib.request.urlopen) :
        bucket, _, prefix = destination.removeprefix("gs://").partition("/")
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self.opener = opener
        self.uploaded = {}
        self._token = None
        self._expires = 0.0

    def _access_token(self) -> str :
        if self._token is None or time.monotonic() > self._expires :
            request = urllib.request.Request(METADATA_TOKEN, headers={"Metadata-Flavor": "Google"})
            with self.opener(request, timeout=10) as response :
                data = json.loads(response.read())
            self._token = data["access_token"]
            self._expires = time.monotonic() + max(60, int(data.get("expires_in", 300)) - 60)
        return self._token

    def _upload(self, path : Path, name : str) -> None :
        url = UPLOAD.format(bucket=self.bucket, name=urllib.parse.quote(name, safe=""))
        request = urllib.request.Request(url, data=path.read_bytes(), method="POST", headers={
            "authorization": f"Bearer {self._access_token()}",
            "content-type": "application/octet-stream",
        })
        with self.opener(request, timeout=60) as response :
            response.read()

    def __call__(self, results : Path) -> str | None :
        try :
            for path in sorted(results.rglob("*")) :
                if not path.is_file() :
                    continue
                stat = path.stat()
                key = (stat.st_size, stat.st_mtime_ns)
                relative = path.relative_to(results).as_posix()
                if self.uploaded.get(relative) == key :
                    continue
                self._upload(path, f"{self.prefix}/{relative}" if self.prefix else relative)
                self.uploaded[relative] = key
        except (urllib.error.URLError, OSError, KeyError, ValueError) as error :
            return f"{type(error).__name__}: {error}"
        return None


def make_sync(destination : str | None) :
    if destination is None :
        return None
    if destination.startswith("gs://") :
        return BucketUploader(destination)

    def sync(results : Path) -> str | None :
        try :
            shutil.copytree(results, destination, dirs_exist_ok=True)
        except Exception as error :
            return f"{type(error).__name__}: {error}"
        return None

    return sync
