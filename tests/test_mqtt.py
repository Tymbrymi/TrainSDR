import json
from types import SimpleNamespace

import pytest

from trainsdr import cli, config
from trainsdr.notify import MqttPublisher, send_test


class Client:
    """Stands in for paho: records what would be sent."""
    def __init__(self, connected=True):
        self.connected, self.sent, self.subs, self.will = connected, [], [], None

    def will_set(self, topic, payload, qos, retain): self.will = (topic, payload, retain)
    def subscribe(self, topic): self.subs.append(topic)
    def is_connected(self): return self.connected
    def connect(self, host, port, keepalive): pass
    def disconnect(self): pass
    def loop_start(self): pass
    def loop_stop(self): pass

    def publish(self, topic, payload, qos=0, retain=False):
        self.sent.append((topic, payload, retain))
        return SimpleNamespace(wait_for_publish=lambda t=None: None, is_published=lambda: True)


def make(tmp_path, text='[listener]\nid = "remote1"\n[mqtt]\nhost = "ha"\npassword = "s3cret"\n'):
    f = tmp_path / "trainsdr.toml"
    f.write_text(text)
    return config.load(f, env={})


PACKET = SimpleNamespace(unit_id=5831, brake_pressure=90, motion=1)


def test_connect_announces_discovery_and_online(tmp_path):
    c = Client()
    p = MqttPublisher(make(tmp_path), "abc123", client=c)
    assert c.will == ("trainsdr/remote1/status", "offline", True)
    p._on_connect(c, None, None, SimpleNamespace(is_failure=False))
    assert c.subs == ["homeassistant/status"]
    assert all(retain for _, _, retain in c.sent)
    configs = {t: json.loads(v) for t, v, _ in c.sent if t.endswith("/config")}
    assert len(configs) == 10
    assert "homeassistant/event/trainsdr_remote1/packet/config" in configs
    for topic, payload in configs.items():
        assert payload["device"]["identifiers"] == ["trainsdr_remote1"]
        assert payload["device"]["sw_version"] == "abc123"
        assert payload["unique_id"].startswith("trainsdr_remote1_")
        assert ("availability_topic" in payload) == (not topic.endswith("/online/config"))
    assert ("trainsdr/remote1/status", "online", True) in c.sent


def test_home_assistant_restart_republishes(tmp_path):
    c = Client()
    p = MqttPublisher(make(tmp_path), "v", client=c)
    p._on_message(c, None, SimpleNamespace(payload=b"offline"))
    assert c.sent == []
    p._on_message(c, None, SimpleNamespace(payload=b"online"))
    assert len(c.sent) == 11


def test_event_payload_and_no_queueing_when_disconnected(tmp_path):
    c = Client()
    p = MqttPublisher(make(tmp_path), "v", client=c)
    assert p.event(PACKET, 6.34, 3)
    topic, payload, retain = c.sent[-1]
    data = json.loads(payload)
    assert (topic, retain) == ("trainsdr/remote1/event", False)
    assert data["unit_id"] == 5831 and data["motion"] is True and data["snr"] == 6.3 and data["count"] == 3
    assert data["ts"][-6] in "+-"  # carries a timezone
    c.connected, n = False, len(c.sent)
    assert not p.event(PACKET, 7.0, 4) and len(c.sent) == n


def test_test_message_leaves_status_alone(tmp_path):
    c = Client()
    assert send_test(make(tmp_path), client=c)
    assert [t for t, _, _ in c.sent] == ["trainsdr/remote1/test"] and c.will is None


def test_config_precedence_and_masking(tmp_path):
    cfg = make(tmp_path)
    assert cfg.detect.snr_threshold == 6.0 and cfg.listener.name == "TrainSDR remote1"
    assert cfg.sdr.gain == "auto"
    assert "s3cret" not in cfg.describe()
    env = {"TRAINSDR_MQTT_PASSWORD": "from-env"}
    assert config.load(tmp_path / "trainsdr.toml", env=env).mqtt.password == "from-env"


@pytest.mark.parametrize("text, word", [
    ("[detect]\nsnr_treshold = 6\n", "snr_treshold"),
    ("[detcet]\nsnr_threshold = 6\n", "detcet"),
    ('[mqtt]\nport = "1883"\n', "port"),
    ('[sdr]\ngain = "high"\n', "gain"),
    ('[sdr]\ngain = "calibrated"\n', "gain"),
    ('[listener]\nid = "my box"\n', "listener.id"),
])
def test_config_mistakes_are_named(tmp_path, text, word):
    with pytest.raises(config.ConfigError, match=word):
        make(tmp_path, text)


def test_example_config_is_valid():
    cfg = config.load("trainsdr.example.toml", env={})
    assert cfg.listener.id == "remote1" and cfg.mqtt.host and cfg.recovery.reboot_command == ""


def test_run_without_broker_setting_fails_clearly(tmp_path, capsys):
    f = tmp_path / "trainsdr.toml"
    f.write_text("")
    assert cli.main(["--config", str(f), "run"]) == 2
    assert "mqtt.host" in capsys.readouterr().err
