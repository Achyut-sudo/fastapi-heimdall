#!/bin/bash
set -Eeuo pipefail
export PATH="$PATH:/snap/bin"
exec > >(tee -a /var/log/heimdall-bench.log) 2>&1

UV_VERSION="0.13.6"
UV_SHA256="f29c3e94ffabd7e6f3ba521dba169a9b7ec12100bf3257087f0f24f6123f3645"
SERVICE_USER=heimdall
REPOSITORY="https://github.com/Achyut-sudo/fastapi-heimdall.git"
STATE=/var/lib/heimdall-bench
CONFIG=/etc/heimdall-bench
SOURCE=/opt/heimdall-bench
BENCH="$SOURCE/benchmarks"

attr() {
    curl -sf -H "Metadata-Flavor: Google" "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$1" || true
}

step() {
    echo "heimdall-bench $(date -u +%FT%TZ) [$(attr hb-role)] $*"
}

ROLE="$(attr hb-role)"
BUCKET="$(attr hb-bucket)"
SOURCE_KIND="$(attr hb-source-kind)"
SOURCE_COMMIT="$(attr hb-source-commit)"
APP_IP="$(attr hb-app-ip)"
REDIS_IP="$(attr hb-redis-ip)"
LOAD_IP="$(attr hb-load-ip)"
mkdir -p "$STATE" "$CONFIG"

boot_failed() {
    step "FAILED at line $1 (exit $2); see /var/log/heimdall-bench.log"
    if [ "$ROLE" = "load" ]; then
        printf '{"state": "failed", "reason": "the load VM set-up failed at line %s (exit %s)", "total": 0, "completed": 0, "resumed": 0, "failed": 0, "skipped": 0, "checks_failed": 0, "layers_failed": 1, "current": null}\n' "$1" "$2" \
            | gcloud storage cp - "gs://$BUCKET/results/status.json" || true
    fi
}
trap 'boot_failed "$LINENO" "$?"' ERR

export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l NEEDRESTART_SUSPEND=1
APT=(apt-get -y -q -o DPkg::Lock::Timeout=600)

if [ ! -f "$STATE/installed" ]; then
    step "tuning the kernel for many connections"
    cat > /etc/sysctl.d/90-heimdall-bench.conf <<'SYSCTL'
net.core.somaxconn = 4096
net.ipv4.tcp_max_syn_backlog = 4096
net.ipv4.ip_local_port_range = 1024 65000
net.ipv4.tcp_tw_reuse = 1
fs.file-max = 2097152
SYSCTL
    sysctl --system >/dev/null

    step "installing the system packages"
    "${APT[@]}" update
    "${APT[@]}" install build-essential git curl unzip libssl-dev zlib1g-dev

    step "creating the unprivileged $SERVICE_USER user"
    id -u "$SERVICE_USER" >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin "$SERVICE_USER"

    step "installing uv $UV_VERSION (checksum verified)"
    UV_ARCHIVE=uv-x86_64-unknown-linux-gnu.tar.gz
    curl -sSfL -o "$STATE/$UV_ARCHIVE" "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/$UV_ARCHIVE"
    echo "$UV_SHA256  $STATE/$UV_ARCHIVE" | sha256sum --check --strict --quiet
    tar -xzf "$STATE/$UV_ARCHIVE" -C "$STATE"
    install -m 755 "$STATE/uv-x86_64-unknown-linux-gnu/uv" /usr/local/bin/uv

    step "fetching the benchmark code ($SOURCE_KIND, $SOURCE_COMMIT)"
    rm -rf "$SOURCE"
    if [ "$SOURCE_KIND" = "github" ]; then
        git clone --quiet "$REPOSITORY" "$SOURCE"
        git -C "$SOURCE" checkout --quiet "$SOURCE_COMMIT"
    else
        mkdir -p "$SOURCE"
        gcloud storage cp "gs://$BUCKET/code.tar.gz" "$STATE/code.tar.gz"
        tar -xzf "$STATE/code.tar.gz" -C "$SOURCE"
    fi

    step "installing Python 3.14 and the locked packages"
    export UV_PYTHON_INSTALL_DIR=/opt/uv-python UV_CACHE_DIR=/var/cache/uv UV_PYTHON=3.14
    (cd "$BENCH" && uv sync --frozen)
    chmod -R a+rX "$SOURCE" /opt/uv-python
    touch "$STATE/installed"
fi

CA="$(attr hb-memorystore-ca)"
if [ -n "$CA" ]; then
    printf '%s\n' "$CA" > "$CONFIG/memorystore-ca.pem"
    chmod 644 "$CONFIG/memorystore-ca.pem"
fi

install -m 600 -o root -g root /dev/null "$CONFIG/control.env"
printf 'HEIMDALL_CONTROL_TOKEN=%s\n' "$(attr hb-control-token)" > "$CONFIG/control.env"

NO_NEW_PRIVILEGES=yes

control_service() {
    cat > /etc/systemd/system/heimdall-control.service <<UNIT
[Unit]
Description=heimdall benchmark control service ($ROLE)
After=network-online.target
Wants=network-online.target

[Service]
User=$SERVICE_USER
WorkingDirectory=$BENCH
EnvironmentFile=$CONFIG/control.env
ExecStart=$BENCH/.venv/bin/python -m control $*
Restart=on-failure
NoNewPrivileges=$NO_NEW_PRIVILEGES
ProtectSystem=full
ProtectHome=yes
PrivateTmp=yes
LimitNOFILE=1048576

[Install]
WantedBy=multi-user.target
UNIT
    systemctl daemon-reload
    systemctl enable --now heimdall-control.service
    step "the control service is running"
}
