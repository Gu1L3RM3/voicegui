import asyncio
import time

import httpx
import pytest

from voicegui.api.app import create_app
from voicegui.composition import build_container
from voicegui.settings import Settings


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def api(tmp_path):
    settings = Settings(data_dir=tmp_path, token="secret", fake=True)
    container = build_container(settings)
    transport = httpx.ASGITransport(app=create_app(container, settings))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        yield client
    container.close()


@pytest.mark.anyio
async def test_rejects_bad_host_and_missing_token(api):
    assert (await api.get("/api/health")).status_code == 401
    response = await api.get(
        "/api/health", headers={"host": "example.com", "authorization": "Bearer secret"}
    )
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_request"


@pytest.mark.anyio
async def test_cors_preflight_does_not_require_a_token(api):
    response = await api.options(
        "/api/health",
        headers={
            "origin": "tauri://localhost",
            "access-control-request-method": "GET",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "tauri://localhost"


@pytest.mark.anyio
async def test_messages_follow_the_accept_language_header(api):
    headers = {"authorization": "Bearer secret", "accept-language": "pt-BR,pt;q=0.9,en;q=0.8"}
    invalid = await api.post("/api/recording/start", headers=headers, json={"device_id": 12})
    assert invalid.json()["message"] == "Pedido inválido."

    languages = (await api.get("/api/languages", headers=headers)).json()
    assert {"code": "pt", "label": "Português"} in languages
    checks = (await api.get("/api/diagnostics", headers=headers)).json()["checks"]
    assert checks[0]["label"] == "Placa de vídeo NVIDIA"

    english = {"authorization": "Bearer secret", "accept-language": "de-DE"}
    checks = (await api.get("/api/diagnostics", headers=english)).json()["checks"]
    assert checks[0]["label"] == "NVIDIA graphics card"


@pytest.mark.anyio
async def test_validation_and_domain_errors_use_the_public_shape(api):
    headers = {"authorization": "Bearer secret"}
    invalid = await api.post("/api/recording/start", headers=headers, json={"device_id": 12})
    assert invalid.status_code == 422
    assert invalid.json() == {"code": "invalid_request", "message": "Invalid request."}

    missing = await api.get("/api/voices/not-an-id/audio", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["code"] == "voice_not_found"


@pytest.mark.anyio
async def test_fake_recording_voice_and_generation_flow(api):
    headers = {"authorization": "Bearer secret"}
    assert (await api.post("/api/recording/start", headers=headers, json={})).status_code == 200
    source_response = await api.post("/api/recording/stop", headers=headers)
    assert source_response.status_code == 201
    source = source_response.json()

    voice_response = await api.post(
        "/api/voices",
        headers=headers,
        json={
            "source_id": source["id"],
            "segment": source["suggested"],
            "name": "Test voice",
            "language": "pt",
            "transcript": "This is a synthetic voice.",
            "consent": True,
        },
    )
    assert voice_response.status_code == 201
    voice = voice_response.json()

    job_response = await api.post(
        "/api/generations",
        headers=headers,
        json={"voice_id": voice["id"], "text": "Olá, mundo.", "language": "pt", "seed": 7},
    )
    assert job_response.status_code == 202
    job = job_response.json()
    deadline = time.monotonic() + 5
    while job["state"] not in {"done", "failed", "cancelled"} and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
        job = (await api.get(f"/api/jobs/{job['id']}", headers=headers)).json()
    assert job["state"] == "done", job

    audio = await api.get(f"/api/generations/{job['generation_id']}/audio?token=secret")
    assert audio.status_code == 200
    assert audio.headers["content-type"] == "audio/wav"
    assert audio.content.startswith(b"RIFF")
