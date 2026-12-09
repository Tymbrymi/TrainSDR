"""MQTT publisher with Home Assistant discovery. HA does the alerting and the cooldown."""
import json
import logging
import time
from datetime import datetime

log = logging.getLogger("trainsdr.mqtt")


def new_client(cfg, client_id):
    import paho.mqtt.client as paho
    client = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id=client_id)
    if cfg.mqtt.username:
        client.username_pw_set(cfg.mqtt.username, cfg.mqtt.password)
    client.reconnect_delay_set(1, 60)
    return client


def timestamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def discovery(cfg, version):
    """[(topic, payload dict)] for every entity of this listener."""
    lid, prefix = cfg.listener.id, f"{cfg.mqtt.topic_prefix}/{cfg.listener.id}"
    status, event, health = f"{prefix}/status", f"{prefix}/event", f"{prefix}/health"
    device = {"identifiers": [f"trainsdr_{lid}"], "name": cfg.listener.name, "manufacturer": "TrainSDR",
              "model": "RTL-SDR EOT listener", "sw_version": version}
    entities = [
        ("binary_sensor", "online", {"name": "Online", "state_topic": status, "payload_on": "online",
                                     "payload_off": "offline", "device_class": "connectivity",
                                     "entity_category": "diagnostic"}),
        ("binary_sensor", "sdr", {"name": "SDR receiving", "state_topic": health,
                                  "value_template": "{{ value_json.sdr }}", "payload_on": "ok", "payload_off": "down",
                                  "device_class": "running", "entity_category": "diagnostic"}),
        ("event", "packet", {"name": "EOT packet", "state_topic": event, "event_types": ["eot"],
                             "value_template": "{{ {'event_type': 'eot', 'unit_id': value_json.unit_id, "
                                               "'brake_pressure': value_json.brake_pressure, "
                                               "'motion': value_json.motion, 'snr': value_json.snr, "
                                               "'count': value_json.count} | tojson }}"}),
        ("sensor", "unit_id", {"name": "Last unit ID", "state_topic": event,
                               "value_template": "{{ value_json.unit_id }}"}),
        ("sensor", "brake_pressure", {"name": "Last brake pressure", "state_topic": event,
                                      "value_template": "{{ value_json.brake_pressure }}",
                                      "unit_of_measurement": "psi", "device_class": "pressure",
                                      "state_class": "measurement"}),
        ("sensor", "last_seen", {"name": "Last seen", "state_topic": event,
                                 "value_template": "{{ value_json.ts }}", "device_class": "timestamp"}),
        ("sensor", "count", {"name": "Times received", "state_topic": event,
                             "value_template": "{{ value_json.count }}", "state_class": "measurement"}),
        ("sensor", "snr", {"name": "Signal strength", "state_topic": event,
                           "value_template": "{{ value_json.snr }}", "state_class": "measurement"}),
        ("sensor", "bursts_today", {"name": "Bursts today", "state_topic": health,
                                    "value_template": "{{ value_json.bursts_today }}",
                                    "entity_category": "diagnostic"}),
        ("sensor", "gain", {"name": "Gain", "state_topic": health, "value_template": "{{ value_json.gain }}",
                            "entity_category": "diagnostic"}),
    ]
    out = []
    for component, obj, payload in entities:
        payload = dict(payload, unique_id=f"trainsdr_{lid}_{obj}", device=device)
        if obj != "online":
            payload["availability_topic"] = status
        out.append((f"{cfg.mqtt.discovery_prefix}/{component}/trainsdr_{lid}/{obj}/config", payload))
    return out


class MqttPublisher:
    def __init__(self, cfg, version, client=None):
        self.cfg, self.version = cfg, version
        self.prefix = f"{cfg.mqtt.topic_prefix}/{cfg.listener.id}"
        self.client = client or new_client(cfg, f"trainsdr_{cfg.listener.id}")
        self.client.will_set(f"{self.prefix}/status", "offline", qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.last_health = None

    def start(self):
        """Connect in the background; paho keeps retrying if the broker is unreachable."""
        self.client.connect_async(self.cfg.mqtt.host, self.cfg.mqtt.port, keepalive=60)
        self.client.loop_start()

    def stop(self):
        # A clean disconnect does not trigger the Last Will, so say goodbye explicitly.
        if self.client.is_connected():
            self.client.publish(f"{self.prefix}/status", "offline", qos=1, retain=True).wait_for_publish(5)
        self.client.disconnect()
        self.client.loop_stop()

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if getattr(reason_code, "is_failure", False):
            log.error("MQTT connection refused: %s", reason_code)
            return
        log.info("MQTT connected to %s:%s", self.cfg.mqtt.host, self.cfg.mqtt.port)
        client.subscribe(f"{self.cfg.mqtt.discovery_prefix}/status")
        self._announce()

    def _on_message(self, client, userdata, msg):
        if msg.payload == b"online":  # Home Assistant restarted
            self._announce()

    def _announce(self):
        for topic, payload in discovery(self.cfg, self.version):
            self.client.publish(topic, json.dumps(payload), qos=1, retain=True)
        self.client.publish(f"{self.prefix}/status", "online", qos=1, retain=True)
        if self.last_health:
            self.client.publish(f"{self.prefix}/health", self.last_health, qos=1, retain=True)

    def event(self, packet, snr, count):
        """Publish one decoded packet. Dropped, not queued, while disconnected: a late alert is useless."""
        if not self.client.is_connected():
            log.warning("MQTT not connected; dropped event for unit %s", packet.unit_id)
            return False
        payload = {"unit_id": packet.unit_id, "brake_pressure": packet.brake_pressure,
                   "motion": bool(packet.motion), "snr": round(snr, 1), "count": count, "ts": timestamp()}
        self.client.publish(f"{self.prefix}/event", json.dumps(payload), qos=1, retain=False)
        return True

    def health(self, data):
        self.last_health = json.dumps(data)
        if self.client.is_connected():
            self.client.publish(f"{self.prefix}/health", self.last_health, qos=1, retain=True)


def send_test(cfg, timeout=10, client=None):
    """Publish a test message on its own topic. Uses a separate client ID and no Last Will, so it never
    disturbs a running listener."""
    client = client or new_client(cfg, f"trainsdr_{cfg.listener.id}_test")
    client.connect(cfg.mqtt.host, cfg.mqtt.port, keepalive=30)
    client.loop_start()
    try:
        deadline = time.monotonic() + timeout
        while not client.is_connected():
            if time.monotonic() > deadline:
                return False
            time.sleep(0.1)
        info = client.publish(f"{cfg.mqtt.topic_prefix}/{cfg.listener.id}/test",
                              json.dumps({"ts": timestamp()}), qos=1, retain=False)
        info.wait_for_publish(timeout)
        return info.is_published()
    finally:
        client.disconnect()
        client.loop_stop()
