# iPad Wall Panel

A very light wall panel for old tablets (for example an old iPad) whose browser
can no longer load the Home Assistant frontend. A small server inside this app
talks to Home Assistant and serves plain HTML, ES5 JavaScript and float-based CSS.
The Home Assistant token never reaches the tablet.

## Use

Open `http://<home-assistant-ip>:8099` on the tablet. On an iPad: Share >
Add to Home Screen (full screen), Settings > Display > Auto-Lock > Never, and
Guided Access to keep the panel in front.

## Configuration

On first start the app writes `panel.yaml` into its own config folder
(`/addon_configs/<slug>/panel.yaml`, visible through the Samba share
`addon_configs`). It proposes room target temperatures (or thermostats),
temperature sensors, lights, switches, covers, scenes and scripts.
Edit the file to keep what you want on the wall, then restart the app.

```yaml
title: Zuhause
language: de        # de or es
sections:
  - name: Heizung
    entities:
      - id: input_number.wunschtemperatur_wohnzimmer
        name: Wohnzimmer
      - sensor.salon_wohnzimmer_temperatura
```

Supported: light, switch, fan, input_boolean, input_number, climate, cover,
scene, script, button, media_player (play/pause); read-only sensor,
binary_sensor, weather. Locks and alarms are unsupported by design.

## Security

The panel has no login: anyone on the local network can control the entities
listed in `panel.yaml`. Never forward port 8099 to the internet.
