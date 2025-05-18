# JK-BMS to DAXTROMN Inverter Bridge

A small Python serial bridge for sending battery telemetry from a JK-BMS to a DAXTROMN inverter. The polling loop is designed to read and print the BMS telemetry, send a battery status frame to the inverter, and wait 10 seconds before the next poll.

## Setup

On Linux, use Python 3 and two accessible serial devices. Install the pinned `pyserial` dependency from the repository root.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The serial device paths and polling delay are set in [`app.py`](app.py).

| Setting | Default | Purpose |
| --- | --- | --- |
| `JK_BMS_DEVICE` | `/dev/ttyUSB0` | JK-BMS serial port |
| `INVERTER_DEVICE` | `/dev/ttyUSB1` | Inverter serial port |
| `SLEEP_TIME` | `10` seconds | Delay after each poll |

Both ports use 115200 baud. Update the device paths in `app.py` if your adapters appear under different names.

Start the bridge from the activated environment. Press `Ctrl+C` to stop it.

```bash
python app.py
```

## Telemetry

The BMS parser reads individual cell voltages, pack voltage, pack current, remaining capacity as a percentage, and three temperatures (MOSFET and two probes). The inverter frame carries pack voltage, current, remaining capacity, cell count, and individual cell voltages. Its alarm byte is currently a fixed `0x00` placeholder.

For serial diagnostics, open the BMS port in Minicom while the bridge is stopped. The bridge sends a status request to elicit each BMS response.

```bash
minicom -D /dev/ttyUSB0 -b 115200
```

## License

[MIT](LICENSE)
