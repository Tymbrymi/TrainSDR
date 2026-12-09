"""Track whether the SDR is delivering samples; report it, ping the watchdog and try to recover."""
import logging
import time
from datetime import date

from . import system

log = logging.getLogger("trainsdr.health")


class HealthMonitor:
    """Call data() for every chunk received and tick() whenever none is waiting.

    The SDR is "down" after a gap of more than `gap` seconds and "ok" again only after `stable` seconds of
    uninterrupted data, so a dongle that delivers the odd chunk between errors still counts as down.
    Health is published on every change and every `heartbeat` seconds. Home Assistant decides when to alert.
    """
    def __init__(self, publish=None, heartbeat=60, version="", status=None, usb_reset=None, usb_reset_after=0,
                 reboot=None, reboot_after=0, notify=system.sd_notify, gap=5, stable=30,
                 clock=time.monotonic, today=date.today):
        self.publish, self.heartbeat, self.version = publish, heartbeat, version
        self.status = status or (lambda: {})
        self.usb_reset, self.usb_reset_after = usb_reset, usb_reset_after
        self.reboot, self.reboot_after = reboot, reboot_after
        self.notify, self.gap, self.stable, self.clock, self.today = notify, gap, stable, clock, today
        self.started = self.last = clock()
        self.sdr = None              # None until the first chunk or the first gap
        self.good_since = None       # start of the current uninterrupted run of data
        self.bad_since = None        # start of the current outage
        self.next_publish = self.next_reset = self.next_reboot = 0.0
        self.day, self.bursts = today(), 0

    def burst(self):
        self._new_day()
        self.bursts += 1

    def data(self):
        now = self.clock()
        self._check_gap(now)
        self.last = now
        if self.good_since is None:
            self.good_since = now
        if self.sdr is None:
            self._set("ok", now)
        elif self.sdr == "down" and now - self.good_since >= self.stable:
            log.warning("SDR recovered after %.0f s without steady data", self.good_since - self.bad_since)
            self.bad_since = None
            self._set("ok", now)
        self._housekeeping(now)

    def tick(self):
        now = self.clock()
        self._check_gap(now)
        self._housekeeping(now)

    def _check_gap(self, now):
        if now - self.last <= self.gap:
            return
        self.good_since = None
        if self.bad_since is None:
            self.bad_since = self.last
            self.next_reset = self.bad_since + self.usb_reset_after
            self.next_reboot = self.bad_since + self.reboot_after
        if self.sdr != "down":
            log.warning("SDR is not delivering data")
            self._set("down", now)

    def _housekeeping(self, now):
        # The watchdog is for a hung program, so it is pinged during an SDR outage too.
        self.notify("WATCHDOG=1")
        if self.sdr is not None and now >= self.next_publish:
            self._publish(now)
        if self.sdr != "down" or self.good_since is not None:
            return
        if self.usb_reset and self.usb_reset_after and now >= self.next_reset:
            self.next_reset = now + self.usb_reset_after
            self.usb_reset()
        if self.reboot and self.reboot_after and now >= self.next_reboot:
            self.next_reboot = now + 60  # the reboot command itself limits how often it really runs
            self.reboot()

    def _set(self, state, now):
        self.sdr = state
        self._publish(now)

    def _new_day(self):
        if self.today() != self.day:
            self.day, self.bursts = self.today(), 0

    def _publish(self, now):
        self.next_publish = now + self.heartbeat
        self._new_day()
        if self.publish:
            self.publish(dict({"sdr": self.sdr, "bursts_today": self.bursts, "uptime_s": int(now - self.started),
                               "version": self.version}, **self.status()))
