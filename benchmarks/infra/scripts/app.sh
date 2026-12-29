install -d -m 700 -o "$SERVICE_USER" -g "$SERVICE_USER" "$STATE/app"
control_service --role app --listen "$APP_IP:9000" --app-host "$APP_IP" --app-port 8000 --trusted-proxy "$LOAD_IP" --work "$STATE/app"
