#!/usr/bin/env bash
# Builds the package from the current commit and verifies it the way a user's machine
# would install it. It never uploads anything: publishing stays a separate, deliberate
# step. Run it from anywhere:  HEIMDALL_TEST_REDIS_URL=redis://localhost:6390/14 ./release.sh
# HEIMDALL_TEST_REDIS_URL must point at a throwaway Redis: the tests write and delete
# keys there, and one of them flushes the server's Lua script cache.

# Stop at the first failing command, unset variable or failing pipe.
set -euo pipefail

# Always run from the project folder, wherever the script is called from.
cd "$(dirname "$0")"

PYTHON_VERSION="3.14"
OLD_PYTHON_VERSION="3.13"

# A private temporary folder for the test environments. The cleanup is set up right
# after it is created, so it is deleted when the script ends, even when a later step
# fails. Then it is resolved to its real path (on macOS /var is a link to /private/var,
# and Python reports the real one); the trap reads WORK at exit, so it removes the same
# folder either way.
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
WORK="$(cd "$WORK" && pwd -P)"

step() { printf '\n==> %s\n' "$1"; }
fail() { printf '\nFAILED: %s\n' "$1" >&2; exit 1; }

# 1. The build must match a commit exactly.
#    uv build packages the files in the folder, not the commit, so refuse to build
#    with uncommitted changes, or with new files that would be packaged but are not
#    committed. Untracked files elsewhere (notes, this script) do not matter.
step "Checking the working tree"
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    git status --short --untracked-files=no
    fail "commit or stash these changes first, so the build matches a commit"
fi
UNTRACKED="$(git status --porcelain --untracked-files=all -- src pyproject.toml README.md LICENSE | grep '^??' || true)"
if [ -n "$UNTRACKED" ]; then
    echo "$UNTRACKED"
    fail "these files would be packaged but are not committed; git add them or remove them"
fi
COMMIT="$(git rev-parse --short HEAD)"
echo "building commit $COMMIT"

# The name and version come from pyproject.toml, so nothing here needs editing for
# the next release. The file names follow from them.
NAME="$(uv run --no-project --python "$PYTHON_VERSION" python -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["name"])')"
VERSION="$(uv run --no-project --python "$PYTHON_VERSION" python -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')"
MODULE="${NAME//-/_}"
WHEEL="dist/${MODULE}-${VERSION}-py3-none-any.whl"
SDIST="dist/${MODULE}-${VERSION}.tar.gz"
echo "package $NAME $VERSION"

# 2. Build from scratch.
#    Deleting dist/ first means no old file can ever be uploaded with the new ones.
#    --no-sources builds the way anyone else would, ignoring local-only settings.
step "Building from a clean dist/"
rm -rf dist
uv build --no-sources
[ -f "$WHEEL" ] || fail "missing $WHEEL"
[ -f "$SDIST" ] || fail "missing $SDIST"
[ "$(ls dist | wc -l | tr -d ' ')" = "2" ] || fail "dist/ should contain exactly the wheel and the source archive"

# 3. The same metadata validation PyPI runs on upload.
step "Checking the metadata (twine check)"
uv run --no-project --with twine twine check dist/*

# 4. The wheel may contain only the package and its metadata: no tests, docs, caches
#    or stray files.
step "Checking the wheel contains only the package"
UNEXPECTED="$(uv run --no-project --python "$PYTHON_VERSION" python - "$WHEEL" "$MODULE" "$VERSION" <<'PY'
import sys, zipfile
wheel, module, version = sys.argv[1:]
allowed = (f"{module}/", f"{module}-{version}.dist-info/")
for name in zipfile.ZipFile(wheel).namelist():
    if not name.startswith(allowed) or "__pycache__" in name or name.endswith(".pyc"):
        print(name)
PY
)"
[ -z "$UNEXPECTED" ] || { echo "$UNEXPECTED"; fail "the wheel contains files outside the package"; }
echo "only $MODULE/ and its dist-info"

# 5. Install the wheel the way a user would: a brand-new environment, dependencies from
#    PyPI. --reinstall --no-cache make sure an older build with the same version number
#    can never be tested by mistake.
#    The import runs with -P (the current folder is not searched), and must come from
#    this environment's site-packages: proof that the wheel is tested, not local code.
step "Installing the wheel in a brand-new Python $PYTHON_VERSION environment"
uv venv --quiet --python "$PYTHON_VERSION" "$WORK/env"
uv pip install --quiet --python "$WORK/env/bin/python" --reinstall --no-cache "$WHEEL" httpx pytest
LOCATION="$("$WORK/env/bin/python" -P -c "import $MODULE; print($MODULE.__file__)")"
case "$LOCATION" in
    "$WORK"/env/*/site-packages/*) echo "installed from $LOCATION" ;;
    *) fail "imported from $LOCATION, not the installed wheel" ;;
esac

# 6. A real app on the installed package: two requests allowed, the third rate limited.
step "Smoke test: a real app on the installed package"
"$WORK/env/bin/python" -P - <<'PY'
from fastapi import FastAPI
from fastapi.testclient import TestClient

import fastapi_heimdall
from fastapi_heimdall import RateLimiter
from fastapi_heimdall.identity import IP
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.rules import MinuteRule
from fastapi_heimdall.storage import InMemoryStorage

limiter = RateLimiter(InMemoryStorage(), "release-check")
app = FastAPI()


@app.get("/x")
@limiter.rate_limit(Policy(IP, MinuteRule(2)))
async def x():
    return {}


fastapi_heimdall.bind(app)
with TestClient(app, client=("203.0.113.5", 1)) as client:
    codes = [client.get("/x").status_code for _ in range(3)]
assert codes == [200, 200, 429], codes
print("requests:", codes)
PY

# 7. The whole test suite against the installed package. It runs from the temporary
#    folder, so the project's src/ is not on the import path. The Redis tests run only
#    when HEIMDALL_TEST_REDIS_URL points at a Redis.
#    A small pytest plugin, written to the temporary folder and loaded into the SAME
#    pytest run, checks before the first test where fastapi_heimdall was imported from;
#    anywhere but this environment's site-packages stops the run. PYTHONPATH only makes
#    the plugin file importable, it does not add src/.
step "Running the full test suite against the installed package"
cat > "$WORK/heimdall_location.py" <<'PY'
import os

import pytest

import fastapi_heimdall


def pytest_sessionstart(session):
    path = os.path.realpath(fastapi_heimdall.__file__)
    expected = os.path.realpath(os.environ["HEIMDALL_EXPECTED_SITE_PACKAGES"]) + os.sep
    if not path.startswith(expected):
        pytest.exit(f"fastapi_heimdall imported from {path}, not the installed wheel", returncode=3)
    session.config.pluginmanager.get_plugin("terminalreporter").write_line(f"tests import fastapi_heimdall from {path}")
PY
SITE_PACKAGES="$("$WORK/env/bin/python" -P -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
(cd "$WORK" && PYTHONPATH="$WORK" HEIMDALL_EXPECTED_SITE_PACKAGES="$SITE_PACKAGES" \
    "$WORK/env/bin/python" -m pytest -q -p no:cacheprovider -p heimdall_location "$OLDPWD/tests") \
    || fail "tests failed against the installed wheel"
if [ -z "${HEIMDALL_TEST_REDIS_URL:-}" ]; then
    echo "note: HEIMDALL_TEST_REDIS_URL is not set, so the Redis tests were skipped"
fi

# 8. An older Python must be refused at install time, for the right reason: the
#    requires-python check, not a network or other error. This is what keeps users
#    on unsupported versions from installing something that cannot run.
step "Checking Python $OLD_PYTHON_VERSION is refused at install time"
uv venv --quiet --python "$OLD_PYTHON_VERSION" "$WORK/old"
if OUTPUT="$(UV_NO_WRAP=1 uv pip install --python "$WORK/old/bin/python" "$WHEEL" 2>&1)"; then
    fail "the wheel installed on Python $OLD_PYTHON_VERSION; check requires-python"
fi
if ! grep -q "does not satisfy Python" <<<"$OUTPUT"; then
    echo "$OUTPUT"
    fail "the install failed, but not because of the Python version"
fi
echo "refused, as expected"

# 9. The checks take a while. If a commit or an edit happened meanwhile, the files in
#    dist/ no longer belong to the latest commit, so refuse to call them verified.
step "Checking the commit did not change during the run"
LATEST="$(git log --oneline -1)"
echo "git log --oneline -1: $LATEST"
if [ "$(git rev-parse --short HEAD)" != "$COMMIT" ]; then
    fail "built commit $COMMIT, but the latest commit is now ${LATEST%% *}: run the script again"
fi
if [ -n "$(git status --porcelain --untracked-files=no)" ] || [ -n "$(git status --porcelain --untracked-files=all -- src pyproject.toml README.md LICENSE | grep '^??' || true)" ]; then
    git status --short
    fail "files changed during the run: run the script again"
fi
echo "built commit $COMMIT is the latest commit"

# 10. Everything passed: show the files and the publishing commands. The token is read
#     without echoing it or saving it in the shell history; uv publish picks it up from
#     UV_PUBLISH_TOKEN. The tag goes on the exact commit that was built.
step "Done"
ls -la dist
cat <<EOF

$NAME $VERSION from commit $COMMIT is built and verified. Nothing was uploaded.

Next:
  Token:     read -rs UV_PUBLISH_TOKEN && export UV_PUBLISH_TOKEN
             (TestPyPI and PyPI use different tokens: run it again before switching)
  TestPyPI:  uv publish --publish-url https://test.pypi.org/legacy/ dist/*
  PyPI:      uv publish dist/*
  Then:      unset UV_PUBLISH_TOKEN
  Release:   git push && git tag -a v$VERSION $COMMIT -m "$NAME $VERSION" && git push origin v$VERSION
EOF
