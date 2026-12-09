"""Settings from a TOML file. Precedence: command line > environment > file > built-in default."""
import os
import re
import tomllib
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

SYSTEM_CONFIG = "/etc/trainsdr/trainsdr.toml"
PASSWORD_ENV = "TRAINSDR_MQTT_PASSWORD"


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Listener:
    id: str = "home"
    name: str = ""


@dataclass(frozen=True)
class Sdr:
    freq_hz: int = 457_937_500
    ppm: int = 0
    gain: object = "calibrated"  # "calibrated", "auto" or dB
    clip_stepdown: bool = False


@dataclass(frozen=True)
class Detect:
    snr_threshold: float = 6.0


@dataclass(frozen=True)
class Mqtt:
    host: str = ""
    port: int = 1883
    username: str = ""
    password: str = ""
    discovery_prefix: str = "homeassistant"
    topic_prefix: str = "trainsdr"


@dataclass(frozen=True)
class Health:
    heartbeat_s: float = 60.0


@dataclass(frozen=True)
class Recovery:
    usb_reset_after_s: float = 60.0
    reboot_after_s: float = 1800.0
    reboot_command: str = ""


@dataclass(frozen=True)
class Storage:
    state_dir: str = "."


@dataclass(frozen=True)
class Config:
    listener: Listener = field(default_factory=Listener)
    sdr: Sdr = field(default_factory=Sdr)
    detect: Detect = field(default_factory=Detect)
    mqtt: Mqtt = field(default_factory=Mqtt)
    health: Health = field(default_factory=Health)
    recovery: Recovery = field(default_factory=Recovery)
    storage: Storage = field(default_factory=Storage)
    path: object = None  # the file that was read, if any

    @property
    def gain_file(self):
        return Path(self.storage.state_dir) / "gain.txt"

    def describe(self):
        """Effective settings as text, with the password masked."""
        lines = [f"# from {self.path or 'built-in defaults'}"]
        for f in fields(self):
            if f.name == "path":
                continue
            section = getattr(self, f.name)
            lines.append(f"[{f.name}]")
            for k in fields(section):
                v = getattr(section, k.name)
                if k.name == "password":
                    v = "********" if v else ""
                lines.append(f"{k.name} = {v!r}")
        return "\n".join(lines)


def find(explicit=None, env=os.environ):
    if explicit or env.get("TRAINSDR_CONFIG"):
        p = Path(explicit or env["TRAINSDR_CONFIG"])
        if not p.is_file():
            raise ConfigError(f"config file not found: {p}")
        return p
    for p in (Path("trainsdr.toml"), Path(SYSTEM_CONFIG)):
        if p.is_file():
            return p
    return None


def _check(where, key, value, default):
    if key == "gain":
        if value in ("calibrated", "auto") or (isinstance(value, (int, float)) and not isinstance(value, bool)):
            return value
        raise ConfigError(f'{where}: gain must be "calibrated", "auto" or a number, not {value!r}')
    want = type(default)
    if want is float and type(value) is int:
        return float(value)
    if type(value) is not want:
        raise ConfigError(f"{where}: {key} must be {want.__name__}, not {value!r}")
    return value


def load(explicit=None, env=os.environ):
    path = find(explicit, env)
    cfg = Config(path=path)
    if path:
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{path}: {e}") from None
        sections = {f.name for f in fields(Config)} - {"path"}
        for name, values in data.items():
            if name not in sections or not isinstance(values, dict):
                raise ConfigError(f"{path}: unknown section [{name}]")
            section = getattr(cfg, name)
            known = {f.name for f in fields(section)}
            changes = {}
            for key, value in values.items():
                if key not in known:
                    raise ConfigError(f"{path}: unknown key {key!r} in [{name}]")
                changes[key] = _check(f"{path} [{name}]", key, value, getattr(section, key))
            cfg = replace(cfg, **{name: replace(section, **changes)})
    if env.get(PASSWORD_ENV):
        cfg = replace(cfg, mqtt=replace(cfg.mqtt, password=env[PASSWORD_ENV]))
    if not re.fullmatch(r"[a-z0-9_]+", cfg.listener.id):
        raise ConfigError(f"listener.id may only contain a-z, 0-9 and _: {cfg.listener.id!r}")
    # A relative state folder is relative to the config file, not to wherever the program was started.
    base = path.resolve().parent if path else Path.cwd()
    cfg = replace(cfg, storage=replace(cfg.storage, state_dir=str(base / cfg.storage.state_dir)))
    if not cfg.listener.name:
        cfg = replace(cfg, listener=replace(cfg.listener, name=f"TrainSDR {cfg.listener.id}"))
    return cfg
