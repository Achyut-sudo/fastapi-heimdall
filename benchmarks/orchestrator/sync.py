import shutil
import subprocess
from pathlib import Path


def make_sync(destination : str | None) :
    if destination is None :
        return None

    def sync(results : Path) -> str | None :
        try :
            if destination.startswith("gs://") :
                completed = subprocess.run(["gcloud", "storage", "rsync", "--recursive", str(results), destination], capture_output=True, text=True)
                if completed.returncode != 0 :
                    return f"gcloud storage rsync failed: {completed.stderr.strip()[-300:]}"
            else :
                shutil.copytree(results, destination, dirs_exist_ok=True)
        except Exception as error :
            return f"{type(error).__name__}: {error}"
        return None

    return sync
