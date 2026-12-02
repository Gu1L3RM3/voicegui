"""HTTP contract: signatures without implementation. Generates contracts/openapi.json.

The real application (voicegui.api.app) must expose exactly these operations;
tests/contract checks it. Usage: python -m voicegui.api.contract
"""

import json
from pathlib import Path

from fastapi import FastAPI, File, Query, UploadFile
from fastapi.responses import FileResponse

from ..domain.models import ExportFormat
from . import schemas as s

OUTPUT = Path(__file__).resolve().parents[4] / "contracts/openapi.json"
AUDIO = {"response_class": FileResponse}


def _stub():
    raise NotImplementedError


def build_contract_app() -> FastAPI:
    app = FastAPI(title="VoiceGui Engine", version="1", docs_url=None, redoc_url=None)

    @app.get("/api/health", response_model=s.Health)
    def health():
        _stub()

    @app.get("/api/diagnostics", response_model=s.Diagnostics)
    def diagnostics():
        _stub()

    @app.get("/api/languages", response_model=list[s.LanguageOut])
    def languages():
        _stub()

    @app.get("/api/storage", response_model=s.StorageOut)
    def storage():
        _stub()

    # audio sources
    @app.post("/api/sources", response_model=s.SourceOut, status_code=201)
    def upload_source(file: UploadFile = File(...)):
        _stub()

    @app.get("/api/sources/{source_id}", response_model=s.SourceOut)
    def get_source(source_id: str):
        _stub()

    @app.delete("/api/sources/{source_id}", status_code=204)
    def delete_source(source_id: str):
        _stub()

    @app.get("/api/sources/{source_id}/audio", **AUDIO)
    def source_audio(source_id: str):
        _stub()

    @app.post("/api/sources/{source_id}/transcribe", response_model=s.TranscriptOut)
    def transcribe_source(source_id: str, body: s.TranscribeIn):
        _stub()

    # recording
    @app.get("/api/recording/devices", response_model=list[s.InputDeviceOut])
    def recording_devices():
        _stub()

    @app.get("/api/recording", response_model=s.RecordingStatusOut)
    def recording_status():
        _stub()

    @app.post("/api/recording/start", response_model=s.RecordingStatusOut)
    def recording_start(body: s.RecordingStartIn):
        _stub()

    @app.post("/api/recording/stop", response_model=s.SourceOut, status_code=201)
    def recording_stop():
        _stub()

    @app.post("/api/recording/cancel", response_model=s.RecordingStatusOut)
    def recording_cancel():
        _stub()

    # vozes
    @app.get("/api/voices", response_model=list[s.VoiceOut])
    def list_voices():
        _stub()

    @app.post("/api/voices", response_model=s.VoiceOut, status_code=201)
    def create_voice(body: s.VoiceCreateIn):
        _stub()

    @app.post("/api/voices/import", response_model=s.VoiceOut, status_code=201)
    def import_voice(file: UploadFile = File(...)):
        _stub()

    @app.patch("/api/voices/{voice_id}", response_model=s.VoiceOut)
    def rename_voice(voice_id: str, body: s.VoiceRenameIn):
        _stub()

    @app.delete("/api/voices/{voice_id}", status_code=204)
    def delete_voice(voice_id: str):
        _stub()

    @app.get("/api/voices/{voice_id}/audio", **AUDIO)
    def voice_audio(voice_id: str):
        _stub()

    @app.get("/api/voices/{voice_id}/package", **AUDIO)
    def download_voice_package(voice_id: str):
        _stub()

    @app.post("/api/voices/{voice_id}/package", response_model=s.ExportOut)
    def save_voice_package(voice_id: str, body: s.DestinationIn):
        _stub()

    # generation
    @app.post("/api/generations", response_model=s.JobOut, status_code=202)
    def create_generation(body: s.GenerationCreateIn):
        _stub()

    @app.get("/api/jobs/{job_id}", response_model=s.JobOut)
    def get_job(job_id: str):
        _stub()

    @app.post("/api/jobs/{job_id}/cancel", response_model=s.JobOut)
    def cancel_job(job_id: str):
        _stub()

    @app.get("/api/generations", response_model=list[s.GenerationOut])
    def list_generations():
        _stub()

    @app.get("/api/generations/{generation_id}", response_model=s.GenerationOut)
    def get_generation(generation_id: str):
        _stub()

    @app.delete("/api/generations/{generation_id}", status_code=204)
    def delete_generation(generation_id: str):
        _stub()

    @app.get("/api/generations/{generation_id}/audio", **AUDIO)
    def generation_audio(generation_id: str, speed: float = Query(1.0)):
        _stub()

    @app.get("/api/generations/{generation_id}/download", **AUDIO)
    def download_generation(generation_id: str, format: ExportFormat, speed: float = Query(1.0)):
        _stub()

    @app.post("/api/generations/{generation_id}/export", response_model=s.ExportOut)
    def export_generation(generation_id: str, body: s.ExportIn):
        _stub()

    return app


def render() -> str:
    return json.dumps(build_contract_app().openapi(), indent=2, ensure_ascii=False, sort_keys=True) + "\n"


if __name__ == "__main__":
    OUTPUT.write_text(render(), encoding="utf-8")
    print(OUTPUT)
