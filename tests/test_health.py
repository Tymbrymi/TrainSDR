from trainsdr import system
from trainsdr.health import HealthMonitor


class Rig:
    def __init__(self, **kw):
        self.t, self.sent, self.resets, self.reboots, self.pings = 0.0, [], 0, 0, 0
        self.m = HealthMonitor(self.sent.append, clock=lambda: self.t, notify=self.ping,
                               usb_reset=self.reset, reboot=self.reboot, **kw)

    def ping(self, message):
        self.pings += message == "WATCHDOG=1"

    def reset(self):
        self.resets += 1

    def reboot(self):
        self.reboots += 1

    def run(self, seconds, every=None):
        """Advance one second at a time; deliver a chunk every `every` seconds."""
        for i in range(int(seconds)):
            self.t += 1
            self.m.data() if every and i % every == 0 else self.m.tick()

    def states(self):
        out = []
        for h in self.sent:
            if not out or out[-1] != h["sdr"]:
                out.append(h["sdr"])
        return out


def test_healthy_stream_heartbeats_and_short_dropout_is_ignored():
    r = Rig(heartbeat=60, usb_reset_after=60)
    r.run(100, every=1)
    r.run(4)
    r.run(100, every=1)
    assert r.states() == ["ok"] and 3 <= len(r.sent) <= 5 and r.resets == 0


def test_outage_then_recovery():
    r = Rig()
    r.run(10, every=1)
    r.run(100)
    r.run(40, every=1)
    assert r.states() == ["ok", "down", "ok"]


def test_missing_dongle_at_startup_is_down():
    r = Rig()
    r.run(10)
    assert r.states() == ["down"]


def test_occasional_chunk_does_not_count_as_recovery():
    r = Rig()
    r.run(10, every=1)
    r.run(200, every=16)
    assert r.states() == ["ok", "down"]


def test_watchdog_is_pinged_during_an_outage():
    r = Rig()
    r.run(50)
    assert r.pings == 50


def test_reset_repeats_then_reboot():
    r = Rig(usb_reset_after=60, reboot_after=1800)
    r.run(10, every=1)
    r.run(200)
    assert r.resets == 3 and r.reboots == 0
    r.run(1700)
    assert r.reboots >= 1


def test_bursts_counted_per_day():
    day = [1]
    r = Rig(today=lambda: day[0], heartbeat=1)
    r.m.burst()
    r.m.burst()
    r.run(2, every=1)
    assert r.sent[-1]["bursts_today"] == 2
    day[0] = 2
    r.run(2, every=1)
    assert r.sent[-1]["bursts_today"] == 0


def test_reboot_is_rate_limited(tmp_path, monkeypatch):
    runs = []
    monkeypatch.setattr(system.subprocess, "Popen", runs.append)
    assert not system.reboot("", tmp_path, now=1000)
    assert system.reboot("do reboot", tmp_path, now=100_000)
    assert not system.reboot("do reboot", tmp_path, now=100_000 + 3600)
    assert system.reboot("do reboot", tmp_path, now=100_000 + 7 * 3600)
    assert runs == [["do", "reboot"]] * 2


def test_find_rtl_devices(tmp_path):
    for name, vendor, product, dev in (("1-1", "0bda", "2838", 7), ("1-2", "1d6b", "0002", 1)):
        d = tmp_path / name
        d.mkdir()
        for f, v in (("idVendor", vendor), ("idProduct", product), ("busnum", 1), ("devnum", dev)):
            (d / f).write_text(f"{v}\n")
    assert [p.as_posix() for p in system.find_rtl_devices(tmp_path, "/dev/bus/usb")] == ["/dev/bus/usb/001/007"]
