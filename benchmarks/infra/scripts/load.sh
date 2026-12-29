WRK_COMMIT="a211dd5a7050b1f9e8a9870b95513060e72ac4a0"
WRK2_COMMIT="44a94c17d8e6a0bac8559b53da76848e430cb7a7"

build_tool() {
    local name="$1" repository="$2" commit="$3"
    rm -rf "/opt/$name"
    git clone --quiet "$repository" "/opt/$name"
    git -C "/opt/$name" checkout --quiet "$commit"
    make -C "/opt/$name" -j"$(nproc)" >"/opt/$name.build.log" 2>&1
    install -m 755 "/opt/$name/wrk" "/usr/local/bin/$name"
}

if [ ! -f "$STATE/tools-built" ]; then
    step "building wrk"
    build_tool wrk https://github.com/wg/wrk.git "$WRK_COMMIT"
    step "building wrk2"
    if ! build_tool wrk2 https://github.com/giltene/wrk2.git "$WRK2_COMMIT"; then
        step "wrk2 did not build (see /opt/wrk2.build.log): the rate runs and the soak will be skipped"
    fi
    touch "$STATE/tools-built"
fi

install -m 600 -o "$SERVICE_USER" -g "$SERVICE_USER" /dev/null "$CONFIG/cloud.json"
attr hb-cloud-config > "$CONFIG/cloud.json"
install -d -m 700 -o "$SERVICE_USER" -g "$SERVICE_USER" "$STATE/results" "$STATE/home"
cat > "$STATE/results/source.json" <<SOURCE
{"kind": "$SOURCE_KIND", "commit": "$SOURCE_COMMIT", "dirty": $(attr hb-source-dirty), "run_id": "$(attr hb-run-id)"}
SOURCE
chown "$SERVICE_USER:$SERVICE_USER" "$STATE/results/source.json"

healthy() {
    curl -sf -H @- "http://$1:9000/health" >/dev/null <<<"authorization: Bearer $(attr hb-control-token)"
}

step "waiting for the app and redis control services"
for _ in $(seq 1 240); do
    if healthy "$APP_IP" && healthy "$REDIS_IP"; then
        break
    fi
    sleep 5
done
healthy "$APP_IP" || { step "the app control service never answered"; exit 1; }
healthy "$REDIS_IP" || { step "the redis control service never answered"; exit 1; }

if [ -f "$STATE/orchestrator-started" ]; then
    step "the orchestrator was started before this boot; it resumes"
fi
touch "$STATE/orchestrator-started"
read -ra ARGS <<< "$(attr hb-orchestrator-args)"
step "starting the orchestrator: ${ARGS[*]}"
systemd-run --unit heimdall-orchestrator --collect \
    --uid "$SERVICE_USER" --gid "$SERVICE_USER" \
    --property WorkingDirectory="$BENCH" --property LimitNOFILE=1048576 --property NoNewPrivileges=yes \
    --property StandardOutput=journal+console --property StandardError=journal+console \
    --setenv PATH="/usr/local/bin:/usr/bin:/bin:/snap/bin" \
    --setenv HOME="$STATE/home" --setenv CLOUDSDK_CONFIG="$STATE/home/gcloud" \
    "$BENCH/.venv/bin/python" -m orchestrator --target cloud --cloud-config "$CONFIG/cloud.json" \
    --results "$STATE/results" --sync "gs://$BUCKET/results" "${ARGS[@]}"
step "the orchestrator is running; its progress goes to gs://$BUCKET/results"
