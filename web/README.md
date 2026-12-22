# Web dashboard

The original Wi-Fi module on the tested LAM01 answers local sensor requests. Run the server on a computer that can reach the meter. Ethernet worked here while the computer’s Wi-Fi was disconnected. You can leave the NanoDAP unplugged. This path uses no vendor account, router integration, firmware update or ESP32.

![Web dashboard showing a simulated 24-hour history](demo.png)

The screenshot uses simulated data. The server only displays readings from the meter.

## Start on the computer

1. Check that the meter has joined your network. See [Wi-Fi setup](../README.md#connect-the-original-radio-without-a-phone) if necessary. Find its IPv4 address in your router’s connected devices. A DHCP reservation helps keep the address stable. The server saves the MAC address from the first successful poll in the history database and rejects a different meter at that IP after restart. For databases created before identity tracking, verify the IP before the first upgraded run. To replace a meter, stop the server and archive the previous `.private/air-METER_IP.sqlite` file before restarting.
2. From the repository root, use Python 3.12 with `venv` and install the client. Replace `METER_IP` with the meter’s address. The computer can use Ethernet or Wi-Fi.

   ```bash
   python3 -m venv .private/web
   .private/web/bin/python -m pip install -r web/requirements.txt
   .private/web/bin/python air_web.py METER_IP
   ```

3. Open [the local dashboard](http://127.0.0.1:8765/). The first reading normally arrives within a few seconds. Leave the process running to record history. Stop it with Ctrl-C before servicing the meter or changing Wi-Fi.

## Allow phones on a trusted LAN

The default is loopback only. To share the page, stop the first process and supply the **computer’s** LAN IPv4 address with its actual prefix length. For example, if the computer has `192.168.10.5/24`, run the following command and open `http://192.168.10.5:8765/` on the phone.

```bash
.private/web/bin/python air_web.py METER_IP --lan 192.168.10.5/24
```

This enables read-only HTTP access without a password for the specified subnet. Anyone there can read the stored measurements. Use a trusted home network. Keep the port private and avoid port forwarding. The server binds to the two specific addresses and checks client addresses and Host headers. A firewall or guest isolation can still prevent access. Use `--port` to change the default 8765.

## Home Assistant

Use [home-assistant.yaml](home-assistant.yaml) with Home Assistant’s [RESTful integration](https://www.home-assistant.io/integrations/rest/). One request every 10 seconds supplies five measurements and a connectivity indicator. The endpoint reads the latest cached sample without requesting a new radio measurement or loading chart history.

1. Start the dashboard with [LAN access](#allow-phones-on-a-trusted-lan). Check that Home Assistant can reach `http://DASHBOARD_IP:8765/api/ha`. Use the dashboard computer's address, not the meter's.
2. Replace the example address in the YAML. Copy the block into Home Assistant's `configuration.yaml`. If you already have a `rest:` section, append only the list item starting with `- resource:` under it. Keep the sensors indented beneath that resource.
3. Check Home Assistant's configuration and restart Home Assistant. Look for entities named **LAM01**. If you have multiple meters, give each group distinct names and unique IDs.

Example response to `GET /api/ha`

```json
{"online":true,"time":1767225600,"pm25":14,"co2":965,"hcho":0.0,"pm1":13,"pm10":16}
```

`time` is the computer's Unix sample time in seconds. PM1, PM2.5 and PM10 use μg/m³, CO₂ uses ppm and formaldehyde uses mg/m³. An individual missing measurement is `null`. The server returns HTTP 200 with `online: false` and all other fields set to `null` before the first live sample, on a failed poll or when the latest sample is over 15 seconds old. The templates keep valid zero readings and mark missing measurements unavailable.

## Explore the readings

- The computer polls every five seconds, even if the browser is closed. It shows the latest 24 hours from a local SQLite database under `.private/`, one file per meter IP. Cleanup waits for five minutes of stable host time after startup or a clock jump. Future-dated rows stay on disk until the clock catches up. If the clock repeats a second, the latest reading is shown. Earlier readings from that second stay in the SQLite table `superseded` under the same retention policy. History begins when collection starts. Polling can wake active sampling on a meter in duty-cycle mode and increase battery use.
- Select 5 minutes, 1 hour, 6 hours or 24 hours. Drag a chart or use the arrows to move through history. Tap a point to inspect all sensors at the closest sample. Use **Back to live** or Escape to return. **Export CSV** downloads the visible samples with UTC timestamps.
- Charts use the browser’s local timezone and the computer’s sample timestamps. **Connected** means the server recently received a valid reading. Missing data shows as dashes. A connection loss triggers retries with backoff. The meter’s Wi-Fi name and signal strength are absent from this reply.
- The read-only endpoint `GET /api/readings` returns `online`, `now`, `current`, `fields` and `rows`. Times are Unix seconds. Add `?since=UNIX_SECONDS` to request only newer rows. PM1, PM2.5 and PM10 use µg/m³, CO₂ uses ppm and HCHO uses mg/m³.

## Compatibility and checks

The server uses the standard BroadLink client session with the tested product ID `0x4ec2`. It refuses locked devices and checks the address and product type before asking for status. A different radio, disabled local control or an isolated guest network can prevent a connection. A direct IP request succeeded on the wired PC even when broadcast discovery found nothing.

The [LIFAair integration proposal](https://github.com/mjg59/python-broadlink/pull/807) identified the status request. The LAM01 STM32 routine at `0x4dc0` builds the reply. The client checks the embedded length, operation and checksum, then reads five values. PM2.5 is the corrected average. PM1 and PM10 are instantaneous. The stock MCU and installed UART bridge retain this path. The standalone sensor extension filters it. The original radio can still contact vendor services independently.

Run `.private/web/bin/python -m unittest test_air_web` to test the parser, session checks and storage offline.
