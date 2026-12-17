"""End-to-end NightShield traveller-to-contact demo & latency benchmark runner.

Executes against either an in-process ThreadingHTTPServer (zero external deps, mock providers only)
or a running local dev server URL (e.g. --base-url http://127.0.0.1:8000).
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.shared.local_dev_server import LocalApiHandler  # noqa: E402


def _make_local_jwt(sub: str, email: str, name: str) -> str:
    payload = {
        "sub": sub,
        "email": email,
        "name": name,
        "exp": int(datetime.now(UTC).timestamp()) + 3600,
    }
    encoded = (
        base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("utf-8").rstrip("=")
    )
    return f"local.{encoded}"


def _http_json(
    base_url: str,
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any], float]:
    req_headers: dict[str, str] = {"Content-Type": "application/json"}
    if token:
        req_headers["Authorization"] = f"Bearer {token}"
    if headers:
        req_headers.update(headers)

    raw_body = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        data=raw_body,
        method=method,
        headers=req_headers,
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            payload = json.loads(response.read().decode("utf-8"))
            return int(response.status), payload, elapsed_ms
    except urllib.error.HTTPError as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        payload = json.loads(exc.read().decode("utf-8"))
        return int(exc.code), payload, elapsed_ms


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = max(0, min(len(sorted_vals) - 1, math.ceil(pct * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 2)


def run_demo_cycle(base_url: str, run_index: int) -> dict[str, Any]:
    latencies: list[float] = []
    sub = f"demo-traveller-{run_index}"
    token = _make_local_jwt(sub, f"asha+{run_index}@example.com", "Asha Demo")

    # 1. Health & profile initialization
    status, health, ms = _http_json(base_url, "GET", "/api/v1/health/ready")
    assert status == 200 and health["status"] == "ok", health
    latencies.append(ms)

    status, profile, ms = _http_json(base_url, "GET", "/api/v1/me", token=token)
    assert status == 200 and profile["user_id"] == sub, profile
    latencies.append(ms)

    # 2. Android device registration
    status, reg, ms = _http_json(
        base_url,
        "POST",
        "/api/v1/me/devices",
        token=token,
        body={
            "device_id": f"android-demo-{run_index}",
            "platform": "ANDROID",
            "fcm_token": f"demo-fcm-token-0123456789-{run_index}",
            "app_version": "0.1.0",
        },
    )
    assert status == 200 and reg["enabled"] is True, reg
    latencies.append(ms)

    # 3. Trusted contact creation & OTP verification
    status, contact, ms = _http_json(
        base_url,
        "POST",
        "/api/v1/contacts",
        token=token,
        body={
            "name": "Priya",
            "relationship": "Sister",
            "notification_channels": ["EMAIL"],
            "email": "priya.demo@example.com",
        },
    )
    assert status in (200, 201), contact
    latencies.append(ms)
    contact_id = contact["contact_id"]

    status, verifs, ms = _http_json(base_url, "GET", "/api/v1/dev/mock-verifications")
    assert status == 200
    latencies.append(ms)
    otp = [c["code"] for c in verifs["items"] if c["contact_id"] == contact_id][-1]

    status, verified, ms = _http_json(
        base_url,
        "POST",
        f"/api/v1/contacts/{contact_id}/verify",
        token=token,
        body={"code": otp},
    )
    assert status == 200 and verified["verification_status"] == "VERIFIED", verified
    latencies.append(ms)

    # 4. Idempotent active journey creation (and replay verification)
    arrival_iso = (datetime.now(UTC) + timedelta(minutes=45)).isoformat().replace("+00:00", "Z")
    idem_key = f"demo-jrn-{run_index}-{int(time.time() * 1000)}"
    j_body = {
        "origin_label": "Office Campus",
        "destination_label": "Indiranagar Metro",
        "expected_arrival_at": arrival_iso,
        "checkin_interval_seconds": 900,
        "grace_period_seconds": 180,
        "contact_ids": [contact_id],
        "location_sharing_enabled": False,
        "start_immediately": True,
    }
    status, journey, ms = _http_json(
        base_url,
        "POST",
        "/api/v1/journeys",
        token=token,
        body=j_body,
        headers={"Idempotency-Key": idem_key},
    )
    assert status in (200, 201) and journey["status"] == "ACTIVE", journey
    latencies.append(ms)
    journey_id = journey["journey_id"]

    status, replay_j, ms = _http_json(
        base_url,
        "POST",
        "/api/v1/journeys",
        token=token,
        body=j_body,
        headers={"Idempotency-Key": idem_key},
    )
    assert status in (200, 201) and replay_j["journey_id"] == journey_id
    latencies.append(ms)

    # 5. Check-in confirmation & location consent + Android/PWA telemetry
    status, checked, ms = _http_json(
        base_url,
        "POST",
        f"/api/v1/journeys/{journey_id}/check-ins",
        token=token,
        body={"checkin_id": journey["current_checkin"]["checkin_id"]},
    )
    assert status == 200 and checked["current_checkin"]["sequence"] == 2, checked
    latencies.append(ms)

    status, consented, ms = _http_json(
        base_url,
        "PATCH",
        f"/api/v1/journeys/{journey_id}/location-consent",
        token=token,
        body={"enabled": True},
    )
    assert status == 200 and consented["location_sharing_enabled"] is True
    latencies.append(ms)

    now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    status, loc_ack, ms = _http_json(
        base_url,
        "POST",
        f"/api/v1/journeys/{journey_id}/location",
        token=token,
        body={
            "latitude": 12.9716,
            "longitude": 77.5946,
            "accuracy_meters": 12.0,
            "recorded_at": now_iso,
            "source": "ANDROID",
        },
    )
    assert status == 200 and loc_ack["accepted"] is True
    latencies.append(ms)

    # 6. Temporary share link -> public read -> immediate revocation
    status, share_created, ms = _http_json(
        base_url,
        "POST",
        f"/api/v1/journeys/{journey_id}/shares",
        token=token,
        body={"expires_in_seconds": 3600, "include_location": True, "include_destination": True},
    )
    assert status in (200, 201) and share_created["token"]
    latencies.append(ms)
    share_token = share_created["token"]
    share_id = share_created["share_id"]

    status, pub_view, ms = _http_json(base_url, "GET", f"/api/v1/public/shares/{share_token}")
    assert (
        status == 200
        and "email" not in json.dumps(pub_view)
        and pub_view["location"]["latitude"] == 12.9716
    )
    latencies.append(ms)

    status, _, ms = _http_json(
        base_url, "DELETE", f"/api/v1/journeys/{journey_id}/shares/{share_id}", token=token
    )
    assert status == 200
    latencies.append(ms)

    status, revoked_read, ms = _http_json(base_url, "GET", f"/api/v1/public/shares/{share_token}")
    assert status in (404, 410), revoked_read
    latencies.append(ms)

    # 7. Missed deadline push + explicit SOS + false-alarm cancellation + device deregistration
    status, deadline_sim, ms = _http_json(
        base_url,
        "POST",
        "/api/v1/dev/simulate-deadline",
        token=token,
        body={"journey_id": journey_id},
    )
    assert status == 200 and deadline_sim["processed"] is True
    latencies.append(ms)

    status, sos_j, ms = _http_json(
        base_url,
        "POST",
        f"/api/v1/journeys/{journey_id}/sos",
        token=token,
        body={"confirmed": True, "note": "Demo SOS check"},
        headers={"Idempotency-Key": f"demo-sos-{run_index}"},
    )
    assert status == 200 and sos_j["status"] == "ESCALATING"
    latencies.append(ms)

    status, cancelled, ms = _http_json(
        base_url,
        "POST",
        f"/api/v1/journeys/{journey_id}/cancel",
        token=token,
        body={"reason": "False alarm - demo check complete"},
        headers={"Idempotency-Key": f"demo-cancel-{run_index}"},
    )
    assert status == 200 and cancelled["status"] == "CANCELLED"
    latencies.append(ms)

    status, deleted_dev, ms = _http_json(
        base_url, "DELETE", f"/api/v1/me/devices/android-demo-{run_index}", token=token
    )
    assert status == 200 and deleted_dev["deleted"] is True
    latencies.append(ms)

    return {"journey_id": journey_id, "requests": len(latencies), "latencies_ms": latencies}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run NightShield local E2E demo & benchmark")
    parser.add_argument(
        "--base-url", default="", help="Optional running API URL (starts in-process if omitted)"
    )
    parser.add_argument("--iterations", type=int, default=5, help="Benchmark workflow iterations")
    args = parser.parse_args()

    server: ThreadingHTTPServer | None = None
    base_url = args.base_url.strip()
    if not base_url:
        server = ThreadingHTTPServer(("127.0.0.1", 0), LocalApiHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base_url = f"http://127.0.0.1:{port}"

    all_latencies: list[float] = []
    started_wall = time.perf_counter()
    try:
        for idx in range(args.iterations):
            res = run_demo_cycle(base_url, idx + 1)
            all_latencies.extend(res["latencies_ms"])
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()

    total_wall_s = round(time.perf_counter() - started_wall, 3)
    sorted_vals = sorted(all_latencies)
    summary = {
        "iterations": args.iterations,
        "total_http_requests": len(sorted_vals),
        "total_wall_seconds": total_wall_s,
        "latency_ms": {
            "min": round(sorted_vals[0], 2),
            "p50": _percentile(sorted_vals, 0.50),
            "p95": _percentile(sorted_vals, 0.95),
            "max": round(sorted_vals[-1], 2),
        },
        "notification_provider": "mock",
        "real_sms_sent": False,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
