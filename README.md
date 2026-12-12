# TrainSDR

Get a Home Assistant notification when a train goes by.

North American trains carry an **end-of-train (EOT) device** on the last car that radios its unit ID, brake pipe
pressure and motion state on 457.9375 MHz. TrainSDR listens for it with an inexpensive RTL-SDR dongle, decodes
it, and publishes it over MQTT. Home Assistant does the alerting.

> **Status: early.** The decoder has been proven on live trains. The MQTT publishing, Home Assistant files,
> Linux service and automatic recovery are covered by tests with stand-ins but have **not yet been run against a
> real broker, Home Assistant or a Linux machine**.

## What you need
- An RTL-SDR dongle (developed with an RTL-SDR Blog V4) and an antenna for UHF. A quarter wave at this frequency
  is about 16 cm; mount it vertically, high up, with a view toward the tracks.
- A computer near the tracks with Python 3.11 or newer (Linux for unattended use; Windows works for trying it).
- Home Assistant with an MQTT broker (for example the Mosquitto add-on).

Check that receiving these signals is allowed where you live.

## Setup
1. `pip install -e .`
2. Copy `trainsdr.example.toml` to `trainsdr.toml` and fill in the listener name and MQTT broker.
   Check it with `trainsdr config`.
3. In Home Assistant, add the automations in `ha/automations.yaml` (instructions are at the top of the file).
4. `trainsdr calibrate` (with no train passing) and put the gain it suggests in the config.
5. `trainsdr test-mqtt`, then `trainsdr run`.

Commands: `run` (`--no-mqtt` only logs), `calibrate`, `config`, `test-mqtt`, `decode-file`, `benchmark`.
`--config PATH` goes before the command.

On Windows, install the WinUSB driver for the dongle with [Zadig](https://zadig.akeo.ie/), then download the
[RTL-SDR Blog driver release](https://github.com/rtlsdrblog/rtl-sdr-blog/releases) and put the folder with its DLLs
on your `PATH`.

## What gets published
Sensors appear in Home Assistant automatically (MQTT discovery), one device per listener.

Each transmission is published once, as soon as it decodes, to `trainsdr/<id>/event`:

| Field | Meaning |
|---|---|
| `unit_id` | the EOT device's ID |
| `brake_pressure` | psi |
| `motion` | true while moving |
| `snr` | signal strength; background noise is about 4.6 |
| `count` | separate transmissions of this unit received so far; restarts after 30 minutes without it |
| `ts` | when it was decoded |

The alert automation notifies once per unit per 30 minutes, across all listeners. `ha/dashboard.yaml` is a card
showing the latest unit, its count and signal strength.

Only packets that pass the protocol's error check are published. That check is not perfect: expect a false unit
very rarely (in a test on pure noise, 1 in 6,000 one-second windows reaching the decoder).

## Linux, unattended
For Debian or Ubuntu with Python 3.11 or newer (`python3 --version`).

1. Install the [RTL-SDR Blog driver](https://github.com/rtlsdrblog/rtl-sdr-blog). The V4 dongle needs it, and the
   distribution's `librtlsdr0` package is not a substitute, so remove that first.

       sudo apt update
       sudo apt install -y git python3-venv cmake build-essential libusb-1.0-0-dev pkg-config
       sudo apt purge -y '^librtlsdr'
       git clone https://github.com/rtlsdrblog/rtl-sdr-blog
       mkdir rtl-sdr-blog/build && cd rtl-sdr-blog/build
       cmake .. -DINSTALL_UDEV_RULES=ON
       make
       sudo make install
       sudo cp ../rtl-sdr.rules /etc/udev/rules.d/
       sudo ldconfig

   If you have installed RTL-SDR drivers from source before, remove those as described on the driver's page.
2. Stop the kernel's TV driver from claiming the dongle, reboot, and check that the dongle is found (Ctrl-C ends
   the test).

       echo 'blacklist dvb_usb_rtl28xxu' | sudo tee /etc/modprobe.d/blacklist-dvb_usb_rtl28xxu.conf
       sudo reboot
       rtl_test
3. Put the repository in `/opt/trainsdr`, create `.venv` there and `pip install -e .`. So that the version shows
   in Home Assistant: `sudo git config --system --add safe.directory /opt/trainsdr`.
4. `sudo useradd --system --groups plugdev trainsdr`; put the config in `/etc/trainsdr/trainsdr.toml`, mode 600,
   owned by `trainsdr`, with `state_dir = "/var/lib/trainsdr"`.
5. Install `deploy/trainsdr.service`, then `sudo systemctl enable --now trainsdr`.

For a listener away from home, a VPN such as Tailscale lets it reach your broker without exposing anything to
the internet. Do not put a Home Assistant access token on the listener; it does not need one.

## Health and recovery
The listener reports whether the SDR is delivering data and sends a heartbeat; the broker marks it offline if it
disappears. While the SDR is down it resets the USB device (Linux) and, if `recovery.reboot_command` is set,
reboots after 30 minutes, at most once per 6 hours.

## Gain calibration
Run once per location, and again if you move the antenna:

    trainsdr calibrate

It steps through the tuner gains, measures the quiet noise power at each, picks the lowest gain whose noise
reaches about 1 ADC count rms (or the highest step if none does), and prints it. Put it in the config as
`gain` under `[sdr]`. Without that, the dongle's automatic gain is used.

While running, a warning is logged if more than 0.1% of samples saturate. Set `sdr.clip_stepdown = true` to have
the gain lowered one step after about 1.5 s of sustained clipping.

## Development
    pip install -e .[test]
    python -m pytest
    trainsdr benchmark

`samples/` holds short IQ captures of real transmissions (complex64, 1.024 Msps) and `truth.csv` with the
expected results.

## License
Copyright (c) 2026 John. GPL-3.0-or-later; see `LICENSE`.
