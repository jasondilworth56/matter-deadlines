import base64
import dataclasses
import hashlib
import hmac
import json
import queue
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
import requests

from provider.config import ProviderConfig
from provider.server import FakeProviderServer

WEBHOOK_SECRET = "whsec_" + base64.b64encode(b"test-only-webhook-secret").decode()


class CapturedWebhook:
    """One callback as the receiving app saw it."""

    def __init__(self, headers: dict[str, str], body: bytes) -> None:
        self.headers = headers
        self.body = body
        self.payload: dict[str, Any] = json.loads(body)


@pytest.fixture
def webhooks() -> Iterator[tuple[str, "queue.Queue[CapturedWebhook]"]]:
    """A stand-in for the app's webhook endpoint. It records each callback."""
    received: queue.Queue[CapturedWebhook] = queue.Queue()

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.put(CapturedWebhook({k.lower(): v for k, v in self.headers.items()}, body))
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/webhooks/provider/", received
    server.shutdown()


def make_config(webhook_url: str, **overrides: Any) -> ProviderConfig:
    """A provider that never fails and calls back at once, unless a test says otherwise."""
    defaults: dict[str, Any] = {
        "failure_rate": 0.0,
        "timeout_rate": 0.0,
        "webhook_delay_seconds": 0.0,
        "key_retention_seconds": 3600.0,
        "webhook_url": webhook_url,
        "webhook_secret": WEBHOOK_SECRET,
    }
    return ProviderConfig(**{**defaults, **overrides})


@pytest.fixture
def start_provider() -> Iterator[Any]:
    """Start a fake provider on a free port, and return its server and base URL."""
    servers: list[FakeProviderServer] = []

    def start(config: ProviderConfig) -> tuple[FakeProviderServer, str]:
        server = FakeProviderServer(("127.0.0.1", 0), config)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server, f"http://127.0.0.1:{server.server_address[1]}"

    yield start
    for server in servers:
        server.shutdown()


def send(base_url: str, key: str | None, timeout: float = 5.0) -> requests.Response:
    """Send the Christmas scenario reminder through the provider contract."""
    headers = {"Authorization": "Bearer any-key"}
    if key is not None:
        headers["Idempotency-Key"] = key
    message = {
        "to": "priya@harrowfinch.example",
        "subject": "Reminder: File defence due Mon 4 Jan 2027 (HF-2026-0142)",
        "body": "File defence is due on Monday 4 January 2027.",
        "client_reference": "9d21c0de-0000-4000-8000-000000000001",
    }
    return requests.post(f"{base_url}/v1/messages", json=message, headers=headers, timeout=timeout)


def test_the_same_idempotency_key_twice_gives_one_message(
    webhooks: Any, start_provider: Any
) -> None:
    """A repeated key replays the first response with a 200, and sends nothing new."""
    webhook_url, _ = webhooks
    server, base_url = start_provider(make_config(webhook_url))

    first = send(base_url, "key-1")
    second = send(base_url, "key-1")

    assert first.status_code == 202
    assert second.status_code == 200
    assert second.json() == first.json() == {"id": first.json()["id"], "status": "accepted"}
    assert len(server.messages) == 1


def test_callbacks_carry_a_valid_standard_webhooks_signature(
    webhooks: Any, start_provider: Any
) -> None:
    """Each callback is signed with HMAC-SHA256 over the ID, the timestamp and the raw body."""
    webhook_url, received = webhooks
    _, base_url = start_provider(make_config(webhook_url))

    message_id = send(base_url, "key-1").json()["id"]
    callbacks = [received.get(timeout=5), received.get(timeout=5)]

    secret = base64.b64decode(WEBHOOK_SECRET.removeprefix("whsec_"))
    for callback in callbacks:
        signed = f"{callback.headers['webhook-id']}.{callback.headers['webhook-timestamp']}."
        digest = hmac.new(secret, signed.encode() + callback.body, hashlib.sha256).digest()
        assert callback.headers["webhook-signature"] == "v1," + base64.b64encode(digest).decode()
        assert callback.payload["data"] == {
            "message_id": message_id,
            "client_reference": "9d21c0de-0000-4000-8000-000000000001",
        }
    assert [callback.payload["type"] for callback in callbacks] == [
        "message.sent",
        "message.delivered",
    ]
    assert callbacks[0].headers["webhook-id"] != callbacks[1].headers["webhook-id"]


def test_a_timed_out_send_is_kept_so_a_retry_with_the_same_key_replays_it(
    webhooks: Any, start_provider: Any
) -> None:
    """The provider accepts the message before it hangs, as a real timeout can."""
    webhook_url, _ = webhooks
    server, base_url = start_provider(make_config(webhook_url, timeout_rate=1.0, hang_seconds=1.0))

    with pytest.raises(requests.Timeout):
        send(base_url, "key-1", timeout=0.2)
    retry = send(base_url, "key-1")

    assert retry.status_code == 200
    assert len(server.messages) == 1


def test_a_simulated_failure_returns_503_and_keeps_no_message(
    webhooks: Any, start_provider: Any
) -> None:
    """A failed send leaves no record, so a retry with the same key sends the message."""
    webhook_url, _ = webhooks
    server, base_url = start_provider(make_config(webhook_url, failure_rate=1.0))

    failed = send(base_url, "key-1")
    server.config = dataclasses.replace(server.config, failure_rate=0.0)
    retry = send(base_url, "key-1")

    assert failed.status_code == 503
    assert retry.status_code == 202
    assert len(server.messages) == 1


def test_a_send_without_an_idempotency_key_returns_400(webhooks: Any, start_provider: Any) -> None:
    """The contract makes the key required, so the provider never guesses."""
    webhook_url, _ = webhooks
    server, base_url = start_provider(make_config(webhook_url))

    assert send(base_url, None).status_code == 400
    assert server.messages == {}


def test_a_key_older_than_the_retention_window_counts_as_new(
    webhooks: Any, start_provider: Any
) -> None:
    """The provider forgets a key after the window, so a late retry sends again."""
    webhook_url, _ = webhooks
    _, base_url = start_provider(make_config(webhook_url, key_retention_seconds=0.0))

    first = send(base_url, "key-1")
    second = send(base_url, "key-1")

    assert second.status_code == 202
    assert second.json()["id"] != first.json()["id"]


def test_environment_variables_set_the_provider_knobs() -> None:
    """Compose sets the failure rate, timeout rate, webhook delay and key window by env."""
    config = ProviderConfig.from_env(
        {
            "PROVIDER_FAILURE_RATE": "0.2",
            "PROVIDER_TIMEOUT_RATE": "0.1",
            "PROVIDER_WEBHOOK_DELAY_SECONDS": "2",
            "PROVIDER_KEY_RETENTION_SECONDS": "86400",
            "PROVIDER_WEBHOOK_URL": "http://web:8000/webhooks/provider/",
            "WEBHOOK_SECRET": WEBHOOK_SECRET,
        }
    )

    assert (config.failure_rate, config.timeout_rate) == (0.2, 0.1)
    assert (config.webhook_delay_seconds, config.key_retention_seconds) == (2.0, 86400.0)


def test_a_missing_provider_variable_stops_startup() -> None:
    """The provider refuses to start rather than run with a guessed value."""
    with pytest.raises(KeyError, match="PROVIDER_FAILURE_RATE"):
        ProviderConfig.from_env({})
