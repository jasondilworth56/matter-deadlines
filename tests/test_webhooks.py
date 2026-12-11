import base64
import hashlib
import hmac
import json
from collections.abc import Iterator
from typing import Any

import pytest
import requests
import responses
from pytest_django import Settings
from requests import PreparedRequest
from rest_framework.test import APIClient

from deadlines.models import Deadline, Reminder
from deliveries.errors import RetryLater
from deliveries.models import Delivery, DeliveryStatus, WebhookEvent
from deliveries.services import DeliveryService

from .conftest import CHRISTMAS_SCENARIO_NOW

MESSAGES_URL = "http://localhost:8080/v1/messages"
WEBHOOK_URL = "/webhooks/provider/"
WEBHOOK_SECRET = "whsec_" + base64.b64encode(b"test-only-webhook-secret").decode()
FORGER_SECRET = "whsec_" + base64.b64encode(b"a-secret-the-provider-never-had").decode()
NOW_SECONDS = int(CHRISTMAS_SCENARIO_NOW.timestamp())
PROBLEM_JSON = "application/problem+json"


@pytest.fixture(autouse=True)
def webhook_settings(settings: Settings) -> None:
    """Fix the secret, the provider URL and the problem base URL, whatever the env says."""
    settings.WEBHOOK_SECRET = WEBHOOK_SECRET
    settings.PROVIDER_BASE_URL = "http://localhost:8080"
    settings.PROBLEM_TYPE_BASE_URL = "https://problems.test/"


@pytest.fixture
def provider() -> Iterator[responses.RequestsMock]:
    """Fake the provider's HTTP API. Each test registers the replies it needs."""
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


def accept(request: PreparedRequest) -> tuple[int, dict[str, str], str]:
    """Accept a message, with a message ID that is unique to its idempotency key."""
    message_id = f"msg_{request.headers['Idempotency-Key']}"
    return 202, {}, json.dumps({"id": message_id, "status": "accepted"})


def priya_delivery(deadline: Deadline) -> Delivery:
    """Make Priya's 5-day reminder into a pending delivery, as the dispatcher does."""
    reminder = Reminder.objects.get(deadline=deadline, offset_days=5, recipient__username="priya")
    return DeliveryService.dispatch_reminder(reminder=reminder)


@pytest.fixture
def accepted_delivery(christmas_deadline: Deadline, provider: responses.RequestsMock) -> Delivery:
    """Priya's 5-day reminder, sent and accepted by the provider."""
    provider.add_callback(responses.POST, MESSAGES_URL, callback=accept)
    delivery = priya_delivery(christmas_deadline)
    DeliveryService.send_delivery(delivery_id=delivery.id)
    delivery.refresh_from_db()
    return delivery


def sign(secret: str, event_id: str, timestamp: int, body: bytes) -> str:
    """Return a Standard Webhooks signature header, built apart from the app's own code."""
    key = base64.b64decode(secret.removeprefix("whsec_"))
    signed = f"{event_id}.{timestamp}.".encode() + body
    digest = hmac.new(key, signed, hashlib.sha256).digest()
    return "v1," + base64.b64encode(digest).decode()


def event_body(event_type: str, delivery: Delivery, message_id: str | None = None) -> bytes:
    """Return the raw JSON body of a provider status event about a delivery."""
    return json.dumps(
        {
            "type": event_type,
            "timestamp": "2026-12-10T10:00:00Z",
            "data": {
                "message_id": message_id or delivery.provider_message_id or "msg_unknown",
                "client_reference": str(delivery.id),
            },
        }
    ).encode()


def post_webhook(
    body: bytes,
    *,
    event_id: str = "evt_1",
    timestamp: int = NOW_SECONDS,
    signature: str | None = None,
) -> Any:
    """Post a callback to the webhook endpoint, signed with the test secret unless given."""
    return APIClient().post(
        WEBHOOK_URL,
        body,
        content_type="application/json",
        HTTP_WEBHOOK_ID=event_id,
        HTTP_WEBHOOK_TIMESTAMP=str(timestamp),
        HTTP_WEBHOOK_SIGNATURE=signature or sign(WEBHOOK_SECRET, event_id, timestamp, body),
    )


def test_a_delivered_event_moves_an_accepted_delivery_to_delivered(
    accepted_delivery: Delivery,
) -> None:
    """The provider's delivered report moves the delivery on and stores the event."""
    response = post_webhook(event_body("message.delivered", accepted_delivery))

    accepted_delivery.refresh_from_db()
    assert response.status_code == 200
    assert accepted_delivery.status == DeliveryStatus.DELIVERED
    event = WebhookEvent.objects.get(event_id="evt_1")
    assert event.delivery_id == accepted_delivery.id
    assert event.event_type == "message.delivered"
    assert event.payload["data"]["client_reference"] == str(accepted_delivery.id)
    assert event.received_at == CHRISTMAS_SCENARIO_NOW


def test_a_bounced_event_moves_an_accepted_delivery_to_bounced(
    accepted_delivery: Delivery,
) -> None:
    """A bounce report is final, as a delivered report is."""
    post_webhook(event_body("message.bounced", accepted_delivery))

    accepted_delivery.refresh_from_db()
    assert accepted_delivery.status == DeliveryStatus.BOUNCED


def test_a_forged_signature_gets_a_401_problem(accepted_delivery: Delivery) -> None:
    """A callback signed with another key changes nothing and gets a Problem Details 401."""
    body = event_body("message.delivered", accepted_delivery)

    response = post_webhook(body, signature=sign(FORGER_SECRET, "evt_1", NOW_SECONDS, body))

    accepted_delivery.refresh_from_db()
    assert response.status_code == 401
    assert response["Content-Type"] == PROBLEM_JSON
    assert response.json() == {
        "type": "https://problems.test/invalid-webhook-signature",
        "title": "Invalid webhook signature",
        "status": 401,
        "detail": "No webhook signature matches the request.",
        "instance": WEBHOOK_URL,
    }
    assert accepted_delivery.status == DeliveryStatus.ACCEPTED
    assert not WebhookEvent.objects.exists()


def test_a_signature_over_a_changed_body_gets_a_401(accepted_delivery: Delivery) -> None:
    """The signature covers the raw body, so a body changed after signing is refused."""
    signed_body = event_body("message.bounced", accepted_delivery)
    signature = sign(WEBHOOK_SECRET, "evt_1", NOW_SECONDS, signed_body)

    response = post_webhook(event_body("message.delivered", accepted_delivery), signature=signature)

    assert response.status_code == 401


@pytest.mark.parametrize("seconds_off", [-301, 301], ids=["stale", "future"])
def test_a_timestamp_more_than_5_minutes_off_gets_a_401(
    accepted_delivery: Delivery, seconds_off: int
) -> None:
    """A correctly signed callback is refused when its timestamp is outside the tolerance."""
    response = post_webhook(
        event_body("message.delivered", accepted_delivery), timestamp=NOW_SECONDS + seconds_off
    )

    accepted_delivery.refresh_from_db()
    assert response.status_code == 401
    assert response.json()["type"] == "https://problems.test/invalid-webhook-signature"
    assert accepted_delivery.status == DeliveryStatus.ACCEPTED


def test_a_timestamp_just_inside_5_minutes_is_accepted(accepted_delivery: Delivery) -> None:
    """A late callback inside the tolerance is processed."""
    response = post_webhook(
        event_body("message.delivered", accepted_delivery), timestamp=NOW_SECONDS - 300
    )

    assert response.status_code == 200


def test_a_missing_signature_header_gets_a_401(accepted_delivery: Delivery) -> None:
    """A callback without a signature is not authenticated."""
    response = APIClient().post(
        WEBHOOK_URL,
        event_body("message.delivered", accepted_delivery),
        content_type="application/json",
        HTTP_WEBHOOK_ID="evt_1",
        HTTP_WEBHOOK_TIMESTAMP=str(NOW_SECONDS),
    )

    assert response.status_code == 401
    assert response["Content-Type"] == PROBLEM_JSON
    assert not WebhookEvent.objects.exists()


def test_one_matching_signature_in_a_rotation_list_is_enough(
    accepted_delivery: Delivery,
) -> None:
    """During a secret rotation the header holds several signatures, and one match passes."""
    body = event_body("message.delivered", accepted_delivery)
    signatures = " ".join(
        [
            sign(FORGER_SECRET, "evt_1", NOW_SECONDS, body),
            sign(WEBHOOK_SECRET, "evt_1", NOW_SECONDS, body),
        ]
    )

    response = post_webhook(body, signature=signatures)

    assert response.status_code == 200


def test_a_duplicate_webhook_id_gets_200_and_changes_nothing(
    accepted_delivery: Delivery,
) -> None:
    """A second callback with a used event ID is taken as handled, whatever its body says."""
    post_webhook(event_body("message.sent", accepted_delivery), event_id="evt_1")

    response = post_webhook(event_body("message.delivered", accepted_delivery), event_id="evt_1")

    accepted_delivery.refresh_from_db()
    assert response.status_code == 200
    assert accepted_delivery.status == DeliveryStatus.ACCEPTED
    assert WebhookEvent.objects.get().event_type == "message.sent"


def test_a_sent_event_after_delivered_is_stored_but_does_not_move_the_status_back(
    accepted_delivery: Delivery,
) -> None:
    """Callbacks can arrive out of order, and the status only moves forward."""
    post_webhook(event_body("message.delivered", accepted_delivery), event_id="evt_delivered")

    response = post_webhook(event_body("message.sent", accepted_delivery), event_id="evt_sent")

    accepted_delivery.refresh_from_db()
    assert response.status_code == 200
    assert accepted_delivery.status == DeliveryStatus.DELIVERED
    assert set(WebhookEvent.objects.values_list("event_type", flat=True)) == {
        "message.delivered",
        "message.sent",
    }


def test_a_bad_body_with_a_good_signature_gets_a_422(accepted_delivery: Delivery) -> None:
    """An authentic callback that breaks the contract is a validation problem, not a 401."""
    body = json.dumps({"type": "message.opened", "data": {}}).encode()

    response = post_webhook(body)

    assert response.status_code == 422
    assert response["Content-Type"] == PROBLEM_JSON
    assert {error["field"] for error in response.json()["errors"]} == {
        "type",
        "timestamp",
        "data.message_id",
        "data.client_reference",
    }
    assert not WebhookEvent.objects.exists()


def test_an_unknown_client_reference_gets_a_422(db: None) -> None:
    """An event about a delivery that does not exist is a bad body."""
    body = json.dumps(
        {
            "type": "message.delivered",
            "timestamp": "2026-12-10T10:00:00Z",
            "data": {
                "message_id": "msg_unknown",
                "client_reference": "9d21c0de-0000-4000-8000-000000000001",
            },
        }
    ).encode()

    response = post_webhook(body)

    assert response.status_code == 422
    assert response.json()["type"] == "https://problems.test/unknown-delivery"
    assert not WebhookEvent.objects.exists()


def test_a_delivered_event_during_a_retry_wait_makes_the_retry_do_nothing(
    christmas_deadline: Deadline, provider: responses.RequestsMock
) -> None:
    """The provider took the message before our call failed, so the queued retry has no work."""
    provider.post(MESSAGES_URL, status=503)
    delivery = priya_delivery(christmas_deadline)
    with pytest.raises(RetryLater):
        DeliveryService.send_delivery(delivery_id=delivery.id)

    post_webhook(event_body("message.delivered", delivery, message_id="msg_late"))
    DeliveryService.send_delivery(delivery_id=delivery.id)

    delivery.refresh_from_db()
    assert len(provider.calls) == 1
    assert delivery.status == DeliveryStatus.DELIVERED


def test_an_event_stores_the_message_id_when_the_delivery_has_none(
    christmas_deadline: Deadline, provider: responses.RequestsMock
) -> None:
    """A delivery whose send never saw the provider's answer learns its message ID here."""
    provider.post(MESSAGES_URL, status=503)
    delivery = priya_delivery(christmas_deadline)
    with pytest.raises(RetryLater):
        DeliveryService.send_delivery(delivery_id=delivery.id)

    post_webhook(event_body("message.sent", delivery, message_id="msg_late"))

    delivery.refresh_from_db()
    assert delivery.provider_message_id == "msg_late"
    assert delivery.status == DeliveryStatus.ACCEPTED


def test_a_delivered_event_during_a_timed_out_send_keeps_the_delivery_delivered(
    christmas_deadline: Deadline, provider: responses.RequestsMock
) -> None:
    """The callback lands while our call hangs, and the timeout after it starts no retry."""
    delivery = priya_delivery(christmas_deadline)

    def deliver_then_time_out(request: PreparedRequest) -> Exception:
        post_webhook(event_body("message.delivered", delivery, message_id="msg_slow"))
        return requests.ReadTimeout()

    provider.add_callback(responses.POST, MESSAGES_URL, callback=deliver_then_time_out)

    DeliveryService.send_delivery(delivery_id=delivery.id)

    delivery.refresh_from_db()
    assert delivery.status == DeliveryStatus.DELIVERED
    assert delivery.provider_message_id == "msg_slow"


@pytest.mark.parametrize(
    ("event_type", "expected_status"),
    [
        pytest.param("message.delivered", DeliveryStatus.DELIVERED, id="delivered"),
        pytest.param("message.bounced", DeliveryStatus.BOUNCED, id="bounced"),
    ],
)
def test_a_late_report_moves_a_failed_delivery_to_what_the_provider_saw(
    event_type: str,
    expected_status: str,
    christmas_deadline: Deadline,
    provider: responses.RequestsMock,
) -> None:
    """Every attempt timed out, but the provider took the message, so its report wins."""
    provider.post(MESSAGES_URL, body=requests.ReadTimeout())
    delivery = priya_delivery(christmas_deadline)
    Delivery.objects.filter(id=delivery.id).update(attempts=DeliveryService.MAX_ATTEMPTS - 1)
    DeliveryService.send_delivery(delivery_id=delivery.id)
    delivery.refresh_from_db()
    assert delivery.status == DeliveryStatus.FAILED

    post_webhook(event_body(event_type, delivery, message_id="msg_late"))

    delivery.refresh_from_db()
    assert delivery.status == expected_status


def test_a_late_sent_report_leaves_a_failed_delivery_failed(
    christmas_deadline: Deadline, provider: responses.RequestsMock
) -> None:
    """A `sent` report says less than the failure, so only a final report moves it on."""
    provider.post(MESSAGES_URL, json={"detail": "Bad address."}, status=400)
    delivery = priya_delivery(christmas_deadline)
    DeliveryService.send_delivery(delivery_id=delivery.id)

    post_webhook(event_body("message.sent", delivery, message_id="msg_late"))

    delivery.refresh_from_db()
    assert delivery.status == DeliveryStatus.FAILED
