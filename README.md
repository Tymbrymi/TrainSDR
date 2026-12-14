# TrainSDR

Get a Home Assistant notification when a train goes by.

North American trains carry an **end-of-train (EOT) device** on the last car that radios its unit ID, brake pipe
pressure, motion state, and other information on 457.9375 MHz. TrainSDR listens for it with an inexpensive RTL-SDR dongle, decodes
it, and publishes it over MQTT. Home Assistant does the alerting.

## What you need
- An RTL-SDR dongle (developed with an RTL-SDR Blog V4) and an antenna.
- A computer near the tracks, running Windows or Linux, with Python 3.11 or newer.
- Home Assistant with an MQTT broker (for example the Mosquitto add-on).

Check that receiving these signals is allowed where you live.

## Installation
Follow the section for your computer: install the dongle's driver, then TrainSDR. Then continue with
[Configuration](#configuration).

### Windows
1. Install the WinUSB driver for the dongle with [Zadig](https://zadig.akeo.ie/).
2. Download the [RTL-SDR Blog driver release](https://github.com/rtlsdrblog/rtl-sdr-blog/releases) and add the
   folder with its DLLs to your `PATH`.
3. In PowerShell, with [Git](https://git-scm.com/) and Python installed:

       git clone https://github.com/Tymbrymi/TrainSDR
       cd TrainSDR
       py -m venv .venv
       .venv\Scripts\Activate.ps1
       pip install -e .

Run the `trainsdr` commands below from the `TrainSDR` folder. In a new window, activate the environment
again first (`.venv\Scripts\Activate.ps1`). If PowerShell will not run that script, use Command Prompt and
`.venv\Scripts\activate.bat` instead.

### Linux (Debian or Ubuntu)
**Driver.** The V4 dongle needs the [RTL-SDR Blog driver](https://github.com/rtlsdrblog/rtl-sdr-blog).

    sudo apt update
    sudo apt install -y git python3-venv cmake build-essential libusb-1.0-0-dev pkg-config
    sudo apt purge '^librtlsdr'

The last command removes the distribution's driver **and any programs that depend on it**. apt lists them and asks
first. If you have installed RTL-SDR drivers from source before, remove those too, as described on the driver's page.

    git clone https://github.com/rtlsdrblog/rtl-sdr-blog
    mkdir rtl-sdr-blog/build && cd rtl-sdr-blog/build
    cmake .. -DINSTALL_UDEV_RULES=ON
    make
    sudo make install
    sudo cp ../rtl-sdr.rules /etc/udev/rules.d/
    sudo ldconfig
    cd ~

Stop the kernel's TV driver from claiming the dongle, let your user use it, and reboot. Then check that the dongle
is found (Ctrl-C ends the test).

    echo 'blacklist dvb_usb_rtl28xxu' | sudo tee /etc/modprobe.d/blacklist-dvb_usb_rtl28xxu.conf
    sudo usermod -aG plugdev $USER
    sudo reboot
    rtl_test

**TrainSDR.** Install it in `/opt/trainsdr`, owned by your user:

    sudo mkdir /opt/trainsdr
    sudo chown $USER /opt/trainsdr
    git clone https://github.com/Tymbrymi/TrainSDR /opt/trainsdr
    cd /opt/trainsdr
    python3 -m venv .venv
    . .venv/bin/activate
    pip install -e .

Run the `trainsdr` commands below from that folder. In a new terminal, go there and activate the environment
again first (`cd /opt/trainsdr` and `. .venv/bin/activate`).

## Configuration
Copy `trainsdr.example.toml` to `trainsdr.toml` and fill in the listener name and MQTT broker. On Linux, also run
`chmod 600 trainsdr.toml`, since it holds your MQTT password. Then:

    trainsdr config       # shows the settings in use, password hidden
    trainsdr test-mqtt    # sends a test message to the broker
    trainsdr calibrate    # suggests a gain; see Gain calibration

In Home Assistant, add the automations in `ha/automations.yaml` (instructions are at the top of the file).

## Running
TrainSDR is now installed. You can run it by hand on either system, or on Linux as a service.

### By hand

    trainsdr run

It runs until you press Ctrl-C. You get alerts only while it is running and the computer is awake.
`trainsdr run --no-mqtt` only logs what it hears.

Other commands: `decode-file` (decode a saved capture) and `benchmark`. A config file elsewhere can be given with
`--config PATH`, which goes before the command.

### As a service (Linux)
A service runs unattended and starts at boot. Stop any `trainsdr run` first, then:

    sudo bash /opt/trainsdr/deploy/install.sh

The service has its own config, `/etc/trainsdr/trainsdr.toml`. The first time, it is copied from your
`trainsdr.toml` and the service starts. If you have not made one, fill in the service's config, test it and start
the service:

    sudo nano /etc/trainsdr/trainsdr.toml
    sudo -u trainsdr /opt/trainsdr/.venv/bin/trainsdr --config /etc/trainsdr/trainsdr.toml test-mqtt
    sudo systemctl enable --now trainsdr

Watch it with `journalctl -u trainsdr -f`. After this, change settings in the service's config, then run
`sudo systemctl restart trainsdr`.

Only one program can use the dongle at a time, so stop the service before running TrainSDR or `rtl_test` by hand
(`sudo systemctl stop trainsdr`).

To update later, run `git -C /opt/trainsdr pull`, then the installer again. It keeps your service config.

#### Without the install script
These commands set up the same service by hand. First create the account and the service's config:

    sudo useradd --system --groups plugdev trainsdr
    sudo mkdir -p /etc/trainsdr
    sudo cp /opt/trainsdr/trainsdr.toml /etc/trainsdr/trainsdr.toml
    sudo chown trainsdr /etc/trainsdr/trainsdr.toml
    sudo chmod 600 /etc/trainsdr/trainsdr.toml

If you have no `trainsdr.toml` yet, copy `/opt/trainsdr/trainsdr.example.toml` instead and fill it in with
`sudo nano /etc/trainsdr/trainsdr.toml`. Then test the connection, install the service and start it:

    sudo -u trainsdr /opt/trainsdr/.venv/bin/trainsdr --config /etc/trainsdr/trainsdr.toml test-mqtt
    sudo git config --system --add safe.directory /opt/trainsdr
    sudo cp /opt/trainsdr/deploy/trainsdr.service /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl enable --now trainsdr

The `git config` line lets the service report its version to Home Assistant. To update a service set up this way:

    cd /opt/trainsdr
    git pull
    .venv/bin/pip install -e .
    sudo cp deploy/trainsdr.service /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl restart trainsdr

#### What the installer changes on your machine
It runs as root, so read this (and the script) first.

| Change | Detail |
|---|---|
| **New account** | `trainsdr`, a system account with no password, in the `plugdev` group; the service runs as it |
| Python | updates the virtual environment in `/opt/trainsdr/.venv`, with packages downloaded from PyPI |
| Config | `/etc/trainsdr/trainsdr.toml`, readable only by `trainsdr` (and root); never overwritten |
| Service | `/etc/systemd/system/trainsdr.service`; it keeps its state in `/var/lib/trainsdr` |
| Git setting | marks `/opt/trainsdr` as a safe directory for all users |

Once the service config has your settings, running the installer also enables the service at boot and restarts
it. It does not install or remove any package or driver, reboot the machine, open any ports, or give the `trainsdr` account
any `sudo` rights.

To remove TrainSDR and its account, however you set it up (this deletes your config files too):

    sudo systemctl disable --now trainsdr
    sudo rm /etc/systemd/system/trainsdr.service
    sudo systemctl daemon-reload
    sudo userdel trainsdr
    sudo rm -rf /opt/trainsdr /etc/trainsdr /var/lib/trainsdr
    sudo git config --system --unset-all safe.directory '^/opt/trainsdr$'

The driver and system packages are not touched.

For a listener away from home, a VPN such as Tailscale lets it reach your broker without exposing anything to
the internet.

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

## Health and recovery
The listener reports whether the SDR is delivering data and sends a heartbeat; the broker marks it offline if it
disappears. While the SDR is down it resets the USB device (Linux) and, if `recovery.reboot_command` is set,
reboots after 30 minutes, at most once per 6 hours.

## Gain calibration
Run once per location, with no train passing, and again if you move the antenna:

    trainsdr calibrate

It steps through the tuner gains, measures the quiet noise power at each, picks the lowest gain whose noise
reaches about 1 ADC count rms (or the highest step if none does), and prints it. Put it in the config as
`gain` under `[sdr]`. Without that, the dongle's automatic gain is used.

While running, a warning is logged if more than 0.1% of samples saturate. Set `sdr.clip_stepdown = true` to have
the gain lowered one step after about 1.5 s of sustained clipping.

## Changing the code
You only need this if you modify TrainSDR. It can be checked without a dongle or a train: `samples/` holds short
radio recordings of real EOT transmissions, and `samples/truth.csv` lists what each one should decode to. From
the repository folder:

    pip install -e ".[test]"
    python -m pytest       # runs the automated tests
    trainsdr benchmark     # decodes the recordings and reports how many were right

## Acknowledgements
TrainSDR was inspired and made possible by Eric Reuter's [PyEOT](https://github.com/ereuter/PyEOT), a GNU Radio
and Python decoder for EOT packets (GPL-3.0). Thank you, Eric.

## License
Copyright (c) 2026 Tymbrymi. GPL-3.0-or-later; see `LICENSE`.
