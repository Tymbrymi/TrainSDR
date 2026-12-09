"""Operating-system hooks: systemd notifications, USB reset, reboot and version."""
import logging
import os
import shlex
import socket
import subprocess
import sys
import time
from pathlib import Path

from . import __file__ as _package_file

log = logging.getLogger("trainsdr.system")

RTL_IDS = {("0bda", "2838"), ("0bda", "2832")}
USBDEVFS_RESET = 0x5514  # _IO('U', 20) from linux/usbdevice_fs.h
REBOOT_MIN_INTERVAL = 6 * 3600


def sd_notify(message):
    """Tell systemd READY=1 or WATCHDOG=1. Does nothing when not run by systemd."""
    address = os.environ.get("NOTIFY_SOCKET")
    if not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(message.encode(), address)
    except OSError as e:
        log.warning("sd_notify failed: %s", e)


def find_rtl_devices(sysfs="/sys/bus/usb/devices", devfs="/dev/bus/usb"):
    found = []
    for d in sorted(Path(sysfs).glob("*")):
        try:
            ids = ((d / "idVendor").read_text().strip(), (d / "idProduct").read_text().strip())
            if ids in RTL_IDS:
                bus, dev = int((d / "busnum").read_text()), int((d / "devnum").read_text())
                found.append(Path(devfs) / f"{bus:03d}" / f"{dev:03d}")
        except (OSError, ValueError):
            continue
    return found


def usb_reset():
    """Reset the dongle's USB port (Linux only). Needs write access to the device node (udev rule)."""
    if not sys.platform.startswith("linux"):
        log.info("USB reset is only supported on Linux")
        return False
    import fcntl
    devices = find_rtl_devices()
    if not devices:
        log.warning("USB reset: no RTL-SDR on the bus")
        return False
    ok = True
    for node in devices:
        try:
            with open(node, "wb") as f:
                fcntl.ioctl(f, USBDEVFS_RESET, 0)
            log.warning("reset USB device %s", node)
        except OSError as e:
            log.error("USB reset of %s failed: %s", node, e)
            ok = False
    return ok


def reboot(command, state_dir, now=None):
    """Run the reboot command, at most once per 6 hours so a missing dongle cannot cause a reboot loop."""
    if not command:
        return False
    now = time.time() if now is None else now
    stamp = Path(state_dir) / "last_reboot.txt"
    try:
        if now - float(stamp.read_text()) < REBOOT_MIN_INTERVAL:
            return False
    except (OSError, ValueError):
        pass
    try:
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(str(now))  # recorded first: without a record we must not reboot
        log.warning("rebooting to recover the SDR: %s", command)
        subprocess.Popen(shlex.split(command))
    except OSError as e:
        log.error("reboot failed: %s", e)
        return False
    return True


def version():
    try:
        return subprocess.run(["git", "describe", "--tags", "--always", "--dirty"], cwd=Path(_package_file).parent,
                              capture_output=True, text=True, check=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        from . import __version__
        return __version__
