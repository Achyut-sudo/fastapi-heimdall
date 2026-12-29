if [ ! -f "$STATE/redis-installed" ]; then
    step "installing Redis"
    apt-get install -y -q redis-server
    cat > /etc/redis/heimdall-bench.conf <<REDIS
bind $REDIS_IP 127.0.0.1
protected-mode no
save ""
appendonly no
maxclients 10000
tcp-backlog 4096
REDIS
    grep -q "include /etc/redis/heimdall-bench.conf" /etc/redis/redis.conf || echo "include /etc/redis/heimdall-bench.conf" >> /etc/redis/redis.conf
    mkdir -p /etc/systemd/system/redis-server.service.d
    cat > /etc/systemd/system/redis-server.service.d/heimdall-bench.conf <<'UNIT'
[Service]
LimitNOFILE=65536
UNIT
    systemctl daemon-reload
    systemctl restart redis-server
    touch "$STATE/redis-installed"
fi
step "Redis $(redis-server --version | grep -o 'v=[0-9.]*') is running"

cat > /etc/sudoers.d/heimdall-bench <<SUDOERS
$SERVICE_USER ALL=(root) NOPASSWD: /usr/bin/systemctl stop redis-server, /usr/bin/systemctl start redis-server
$SERVICE_USER ALL=(redis) NOPASSWD: /usr/bin/kill -STOP *, /usr/bin/kill -CONT *
SUDOERS
chmod 440 /etc/sudoers.d/heimdall-bench
visudo -cf /etc/sudoers.d/heimdall-bench

NO_NEW_PRIVILEGES=no
control_service --role redis --listen "$REDIS_IP:9000" --redis-backend systemd:redis-server --redis-url "redis://$REDIS_IP:6379/0"
