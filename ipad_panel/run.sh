#!/usr/bin/with-contenv bashio
# /config is this app's own folder (addon_configs/<slug> on the host): it survives
# rebuilds and updates, and is reachable through the Samba share "addon_configs".
bashio::log.info "Starting iPad wall panel on port 8099"
exec python3 /app/app.py --config /config/panel.yaml --port 8099
