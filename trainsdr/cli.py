import argparse, logging, signal, sys
from .decode import decode_iq
from .decode.demod import load_cf32


def main(argv=None):
    ap = argparse.ArgumentParser(prog="trainsdr", description="EOT telemetry -> MQTT -> Home Assistant")
    ap.add_argument("--config", help="settings file (default: ./trainsdr.toml or /etc/trainsdr/trainsdr.toml)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="listen with the RTL-SDR and publish")
    r.add_argument("--no-mqtt", action="store_true", help="log packets only")
    d = sub.add_parser("decode-file", help="decode .cf32 captures")
    d.add_argument("files", nargs="+")
    d.add_argument("--rate", type=float, default=1_024_000)
    b = sub.add_parser("benchmark", help="decode the sample captures and compare with truth.csv")
    b.add_argument("dir", nargs="?", default="samples")
    c = sub.add_parser("calibrate", help="measure the noise floor per gain step and suggest a gain")
    c.add_argument("--target", type=float, default=None, help="target quiet noise power (default ~1.2e-4)")
    sub.add_parser("config", help="show the effective settings")
    sub.add_parser("test-mqtt", help="publish a test message")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if a.cmd == "decode-file":
        for f in a.files:
            ps = decode_iq(load_cf32(f), a.rate)
            print(f, "->", "; ".join(p.summary() for p in ps) or "no valid packet")
        return 0
    if a.cmd == "benchmark":
        from . import benchmark
        det, tot, wrong = benchmark.run(a.dir, verbose=True)
        print(f"detected {det}/{tot}, wrong {wrong}")
        return 0

    from . import config
    try:
        cfg = config.load(a.config)
        if (a.cmd == "test-mqtt" or (a.cmd == "run" and not a.no_mqtt)) and not cfg.mqtt.host:
            raise config.ConfigError(f"mqtt.host is not set (config file: {cfg.path or 'none found'})")
    except config.ConfigError as e:
        print(f"configuration error: {e}", file=sys.stderr)
        return 2

    if a.cmd == "config":
        print(cfg.describe())
    elif a.cmd == "test-mqtt":
        from .notify import send_test
        try:
            ok = send_test(cfg)
        except OSError as e:
            print(f"cannot reach {cfg.mqtt.host}:{cfg.mqtt.port}: {e}", file=sys.stderr)
            ok = False
        print("sent" if ok else "FAILED")
        return 0 if ok else 1
    elif a.cmd == "calibrate":
        from . import calibrate
        rows = calibrate.measure(cfg.sdr.freq_hz, ppm=cfg.sdr.ppm)
        g = calibrate.pick(rows, a.target or calibrate.TARGET_POWER)
        print()
        print(f"Suggested gain: {g} dB. To use it, set this under [sdr] in your config file:")
        print()
        print(f"    gain = {g}")
    elif a.cmd == "run":
        listen(cfg, publish=not a.no_mqtt)
    return 0


def listen(cfg, publish=True):
    from . import service, system
    from .health import HealthMonitor
    from .sources import RtlSdrSource

    log = logging.getLogger("trainsdr")
    gain = cfg.sdr.gain
    log.info("listener %s, gain %s, version %s", cfg.listener.id, gain, system.version())

    publisher = None
    if publish:
        from .notify import MqttPublisher
        publisher = MqttPublisher(cfg, system.version())
        publisher.start()

    source = RtlSdrSource(cfg.sdr.freq_hz, gain=gain, ppm=cfg.sdr.ppm, clip_stepdown=cfg.sdr.clip_stepdown)
    rec = cfg.recovery
    source.monitor = monitor = HealthMonitor(
        publisher.health if publisher else None, heartbeat=cfg.health.heartbeat_s, version=system.version(),
        status=lambda: {"gain": source.gain, "clipping": source.clipping},
        usb_reset=system.usb_reset, usb_reset_after=rec.usb_reset_after_s,
        reboot=lambda: system.reboot(rec.reboot_command, cfg.storage.state_dir), reboot_after=rec.reboot_after_s)

    def stop(*_):  # systemd stops services with SIGTERM
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    system.sd_notify("READY=1")
    try:
        service.run(source, publisher, monitor, snr_threshold=cfg.detect.snr_threshold)
    except KeyboardInterrupt:
        pass
    finally:
        if publisher:
            publisher.stop()


if __name__ == "__main__":
    sys.exit(main())
