"""VoiceGui local HTTP API."""

import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import FastAPI, File, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.background import BackgroundTask
from starlette.staticfiles import StaticFiles

from ..composition import Container
from ..domain.errors import DomainError, ErrorCode
from ..domain.models import MAX_UPLOAD_BYTES, ExportFormat, Language, Segment
from ..i18n import negotiate, set_locale
from ..settings import Settings
from . import schemas as s

_VERSION = "0.1.0"
_MEDIA = {
    ExportFormat.WAV: "audio/wav",
    ExportFormat.MP3: "audio/mpeg",
    ExportFormat.FLAC: "audio/flac",
    ExportFormat.OGG: "audio/ogg",
    ExportFormat.M4A: "audio/mp4",
}
_QUERY_TOKEN_SUFFIXES = ("/audio", "/download", "/package")
log = logging.getLogger(__name__)


def _error(error: DomainError) -> JSONResponse:
    return JSONResponse(
        {"code": error.code.value, "message": error.message},
        status_code=s.HTTP_STATUS[error.code],
    )


def _segment(model: s.SegmentModel) -> Segment:
    return Segment(model.start_s, model.end_s)


def _file(path: Path, media_type: str, filename: str | None = None) -> FileResponse:
    return FileResponse(path, media_type=media_type, filename=filename)


async def _receive(upload: UploadFile, container: Container) -> Path:
    suffix = Path(upload.filename or "audio").suffix[:16]
    destination = container.workspace.folder("uploads") / f"{uuid4().hex}{suffix}"
    size = 0
    try:
        with destination.open("xb") as output:
            while chunk := await upload.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise DomainError(ErrorCode.FILE_TOO_LARGE)
                output.write(chunk)
        return destination
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()


def create_app(container: Container, settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            container.close()

    app = FastAPI(
        title="VoiceGui Engine",
        version="1",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_methods=["*"],
        allow_headers=["Accept-Language", "Authorization", "Content-Type", "Range"],
        expose_headers=["Accept-Ranges", "Content-Length", "Content-Range"],
    )

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        # Messages in the response follow the interface language.
        set_locale(negotiate(request.headers.get("accept-language")))
        host = request.headers.get("host", "").partition(":")[0]
        if host not in {"127.0.0.1", "localhost"}:
            return JSONResponse(
                {"code": ErrorCode.INVALID_REQUEST.value, "message": "Invalid host."},
                status_code=400,
            )
        if request.url.path.startswith("/api") and request.method != "OPTIONS":
            authorization = request.headers.get("authorization", "")
            supplied = authorization.removeprefix("Bearer ") if authorization.startswith("Bearer ") else ""
            if (
                not supplied
                and request.method == "GET"
                and request.url.path.endswith(_QUERY_TOKEN_SUFFIXES)
            ):
                supplied = request.query_params.get("token", "")
            if not secrets.compare_digest(supplied, settings.token):
                return JSONResponse(
                    {"code": "unauthorized", "message": "Invalid token."}, status_code=401
                )
        return await call_next(request)

    @app.exception_handler(DomainError)
    async def domain_error(_request: Request, error: DomainError):
        return _error(error)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _error_: RequestValidationError):
        return _error(DomainError(ErrorCode.INVALID_REQUEST))

    @app.exception_handler(Exception)
    async def internal_error(_request: Request, error: Exception):
        log.exception("unexpected API failure", exc_info=error)
        return _error(DomainError(ErrorCode.INTERNAL))

    @app.get("/api/health", response_model=s.Health)
    def health():
        return s.Health(status="ok", version=_VERSION)

    @app.get("/api/diagnostics", response_model=s.Diagnostics)
    def diagnostics():
        return container.diagnose.execute()

    @app.get("/api/languages", response_model=list[s.LanguageOut])
    def languages():
        return [s.LanguageOut(code=language, label=language.label) for language in Language]

    @app.get("/api/storage", response_model=s.StorageOut)
    def storage():
        return container.storage.execute()

    @app.post("/api/sources", response_model=s.SourceOut, status_code=201)
    async def upload_source(file: Annotated[UploadFile, File()]):
        upload = await _receive(file, container)
        try:
            return container.create_source.execute(upload, file.filename or "audio")
        finally:
            upload.unlink(missing_ok=True)

    @app.get("/api/sources/{source_id}", response_model=s.SourceOut)
    def get_source(source_id: str):
        return container.sources.get(source_id)

    @app.delete("/api/sources/{source_id}", status_code=204)
    def delete_source(source_id: str):
        container.sources.delete(source_id)
        return Response(status_code=204)

    @app.get("/api/sources/{source_id}/audio", response_class=FileResponse)
    def source_audio(source_id: str):
        return _file(container.sources.audio_path(source_id), "audio/wav")

    @app.post("/api/sources/{source_id}/transcribe", response_model=s.TranscriptOut)
    def transcribe_source(source_id: str, body: s.TranscribeIn):
        return s.TranscriptOut(
            transcript=container.transcribe.execute(
                source_id, _segment(body.segment), body.language
            )
        )

    @app.get("/api/recording/devices", response_model=list[s.InputDeviceOut])
    def recording_devices():
        return container.recording.devices()

    @app.get("/api/recording", response_model=s.RecordingStatusOut)
    def recording_status():
        return container.recording.status()

    @app.post("/api/recording/start", response_model=s.RecordingStatusOut)
    def recording_start(body: s.RecordingStartIn):
        return container.recording.start(body.device_id)

    @app.post("/api/recording/stop", response_model=s.SourceOut, status_code=201)
    def recording_stop():
        return container.recording.stop()

    @app.post("/api/recording/cancel", response_model=s.RecordingStatusOut)
    def recording_cancel():
        return container.recording.cancel()

    @app.get("/api/voices", response_model=list[s.VoiceOut])
    def list_voices():
        return container.voices.list()

    @app.post("/api/voices", response_model=s.VoiceOut, status_code=201)
    def create_voice(body: s.VoiceCreateIn):
        return container.create_voice.execute(
            body.source_id,
            _segment(body.segment),
            body.name,
            body.language,
            body.transcript,
            body.consent,
        )

    @app.post("/api/voices/import", response_model=s.VoiceOut, status_code=201)
    async def import_voice(file: Annotated[UploadFile, File()]):
        package = await _receive(file, container)
        try:
            return container.import_voice.execute(package)
        finally:
            package.unlink(missing_ok=True)

    @app.patch("/api/voices/{voice_id}", response_model=s.VoiceOut)
    def rename_voice(voice_id: str, body: s.VoiceRenameIn):
        return container.voices.rename(voice_id, body.name)

    @app.delete("/api/voices/{voice_id}", status_code=204)
    def delete_voice(voice_id: str):
        container.voices.delete(voice_id)
        return Response(status_code=204)

    @app.get("/api/voices/{voice_id}/audio", response_class=FileResponse)
    def voice_audio(voice_id: str):
        return _file(container.voices.audio_path(voice_id), "audio/wav")

    @app.get("/api/voices/{voice_id}/package", response_class=FileResponse)
    def download_voice_package(voice_id: str):
        download = container.voice_packages.temporary(voice_id)
        response = _file(download.path, "application/zip", download.filename)
        response.background = BackgroundTask(download.discard)
        return response

    @app.post("/api/voices/{voice_id}/package", response_model=s.ExportOut)
    def save_voice_package(voice_id: str, body: s.DestinationIn):
        return s.ExportOut(path=str(container.voice_packages.save(voice_id, body.destination)))

    @app.post("/api/generations", response_model=s.JobOut, status_code=202)
    def create_generation(body: s.GenerationCreateIn):
        return container.jobs.start(body.voice_id, body.text, body.language, body.seed)

    @app.get("/api/jobs/{job_id}", response_model=s.JobOut)
    def get_job(job_id: str):
        return container.jobs.get(job_id)

    @app.post("/api/jobs/{job_id}/cancel", response_model=s.JobOut)
    def cancel_job(job_id: str):
        return container.jobs.cancel(job_id)

    @app.get("/api/generations", response_model=list[s.GenerationOut])
    def list_generations():
        return container.history.list()

    @app.get("/api/generations/{generation_id}", response_model=s.GenerationOut)
    def get_generation(generation_id: str):
        return container.history.get(generation_id)

    @app.delete("/api/generations/{generation_id}", status_code=204)
    def delete_generation(generation_id: str):
        container.history.delete(generation_id)
        return Response(status_code=204)

    @app.get("/api/generations/{generation_id}/audio", response_class=FileResponse)
    def generation_audio(generation_id: str, speed: float = Query(1.0)):
        return _file(container.generation_audio.preview(generation_id, speed), "audio/wav")

    @app.get("/api/generations/{generation_id}/download", response_class=FileResponse)
    def download_generation(
        generation_id: str, format: ExportFormat, speed: float = Query(1.0)
    ):
        download = container.generation_audio.download(generation_id, format, speed)
        response = _file(download.path, _MEDIA[format], download.filename)
        response.background = BackgroundTask(download.discard)
        return response

    @app.post("/api/generations/{generation_id}/export", response_model=s.ExportOut)
    def export_generation(generation_id: str, body: s.ExportIn):
        path = container.generation_audio.export(
            generation_id, body.destination, body.format, body.speed
        )
        return s.ExportOut(path=str(path))

    if settings.ui_dir:
        app.mount("/", StaticFiles(directory=settings.ui_dir, html=True), name="ui")
    return app
