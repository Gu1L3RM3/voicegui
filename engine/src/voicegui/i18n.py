"""Messages shown in the interface, in English and Portuguese.

The API sets the locale of each request from its `Accept-Language` header (see `api/app.py`).
Code that builds user-facing text calls `tr(key)`, which reads that locale. Outside a request
(logs, background threads) the default is English.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal

Locale = Literal["en", "pt"]
DEFAULT_LOCALE: Locale = "en"
LOCALES: tuple[Locale, ...] = ("en", "pt")

_locale: ContextVar[Locale] = ContextVar("voicegui_locale", default=DEFAULT_LOCALE)


def negotiate(header: str | None) -> Locale:
    """Picks the first supported language of an `Accept-Language` header (`pt-BR,pt;q=0.9` → pt)."""
    for part in (header or "").split(","):
        tag = part.split(";")[0].strip().lower()
        primary = tag.split("-")[0]
        if primary in LOCALES:
            return primary  # type: ignore[return-value]
    return DEFAULT_LOCALE


def current_locale() -> Locale:
    return _locale.get()


@contextmanager
def use_locale(locale: Locale) -> Iterator[None]:
    token = _locale.set(locale)
    try:
        yield
    finally:
        _locale.reset(token)


def set_locale(locale: Locale) -> None:
    """Sets the locale for the rest of the current context (one request)."""
    _locale.set(locale)


def has_message(key: str) -> bool:
    return key in _CATALOGS[DEFAULT_LOCALE]


def tr(key: str, **params: object) -> str:
    catalog = _CATALOGS[_locale.get()]
    template = catalog.get(key) or _CATALOGS[DEFAULT_LOCALE][key]
    return template.format(**params) if params else template


_EN: dict[str, str] = {
    # errors (ErrorCode values)
    "error.unsupported_format": "Unrecognized format. Use WAV, MP3, M4A, OGG, Opus, FLAC, WebM, AIFF, WMA, MP4 or MKV.",
    "error.invalid_audio": "Could not read the audio. The file may be corrupted or have no sound track.",
    "error.audio_too_short": "The audio is too short. At least 3 seconds of speech are needed.",
    "error.audio_too_long": "The audio is too long. Send a file of up to 10 minutes.",
    "error.file_too_large": "The file is too large. The limit is 500 MB.",
    "error.segment_invalid": "Choose a segment between 3 and 30 seconds within the audio.",
    "error.invalid_name": "Use a name with 1 to 60 characters.",
    "error.empty_text": "Type the text the voice will say.",
    "error.text_too_long": "The text is over 10,000 characters. Split it into smaller parts.",
    "error.empty_transcript": "Write what is said in the chosen segment.",
    "error.invalid_speed": "The speed must be between 0.75× and 1.5×.",
    "error.consent_required": "Confirm that you are authorized to use this voice.",
    "error.invalid_package": "This file is not a valid VoiceGui voice package.",
    "error.invalid_request": "Invalid request.",
    "error.source_not_found": "The uploaded audio is no longer available. Upload it again.",
    "error.voice_not_found": "This voice no longer exists.",
    "error.generation_not_found": "This audio no longer exists.",
    "error.job_not_found": "This generation no longer exists.",
    "error.engine_busy": "Speech is already being generated. Wait or cancel it.",
    "error.already_recording": "A recording is already in progress.",
    "error.not_recording": "No recording is in progress.",
    "error.ffmpeg_missing": "ffmpeg was not found. Install it with: sudo apt install ffmpeg",
    "error.recorder_unavailable": "Could not record. Check the microphone and PipeWire.",
    "error.recorder_unavailable.windows": "Could not record. Check the microphone and its privacy settings.",
    "error.transcriber_unavailable": "Automatic transcription is not installed. Type the text manually.",
    "error.model_missing": "The voice model was not found. Run: make setup",
    "error.gpu_unavailable": "The NVIDIA graphics card is not available.",
    "error.gpu_busy": "The graphics card is busy with another program. Close it and try again.",
    "error.low_memory": "Not enough free memory (3 GB needed). Close some programs and try again.",
    "error.out_of_memory": "The graphics card ran out of memory. Close other programs and try again.",
    "error.bad_output": "The model produced broken audio. Try generating again.",
    "error.timeout": "Generation took too long and was stopped.",
    "error.cancelled": "Generation cancelled.",
    "error.worker_failed": "The voice engine stopped unexpectedly. Check the logs.",
    "error.export_failed": "Could not save the file. Check the destination folder.",
    "error.internal": "Something failed inside VoiceGui. Check the logs.",
    # errors with a more specific message than their code
    "error.worker_not_installed": "The voice engine is not installed. Run: make setup",
    "error.worker_closed": "The voice engine was shut down.",
    "error.transcription_failed": "Transcription failed. Type the text manually.",
    "error.audio_processing_timeout": "Processing the audio took too long and was stopped.",
    "error.microphone_unavailable": "The selected microphone is not available.",
    "error.microphone_silent": "The microphone sent no audio.",
    "error.destination_inside_data": "Choose a folder outside the VoiceGui data.",
    # diagnostics
    "check.gpu": "NVIDIA graphics card",
    "check.gpu.fix": "Install the NVIDIA driver and restart the computer.",
    "check.gpu.ok": "{name}: {free} MiB free of {total} MiB.",
    "check.gpu.missing": "No NVIDIA card answered nvidia-smi.",
    "check.voice_model": "Voice model",
    "check.voice_model.ok": "{model} installed.",
    "check.voice_model.missing": "{model} was not found.",
    "check.worker": "Voice engine",
    "check.worker.ok": "Voice engine environment installed.",
    "check.worker.missing": "Not found: {path}",
    "check.setup.fix": "Run the installation again (make setup).",
    "check.setup.fix.windows": "Run the VoiceGui installer again (install.cmd).",
    "check.ffmpeg": "ffmpeg",
    "check.ffmpeg.fix": "Install it with: sudo apt install ffmpeg",
    "check.ffmpeg.fix.windows": "Install it with: winget install Gyan.FFmpeg",
    "check.ffmpeg.ok": "ffmpeg and ffprobe installed.",
    "check.ffmpeg.missing": "Not found: {tools}.",
    "check.microphone": "Microphone",
    "check.microphone.fix": "Connect a microphone and check PipeWire (package pipewire-bin).",
    "check.microphone.fix.windows": "Connect a microphone and allow microphone access in Windows Settings > Privacy.",
    "check.microphone.no_recorder": "pw-record (PipeWire) was not found.",
    "check.microphone.none": "No microphone found.",
    "check.microphone.ok": "Default microphone: {name}.",
    "check.transcription": "Automatic transcription",
    "check.transcription.fix": "Run: python -m voicegui.adapters.transcribe.download (or make setup).",
    "check.transcription.ok": "Transcription model installed.",
    "check.transcription.missing": "The transcription model was not downloaded. You can type the text by hand.",
    "check.failed": "Could not check.",
    "check.demo": "Demo mode.",
    # languages
    "language.pt": "Portuguese",
    "language.en": "English",
    "language.es": "Spanish",
    "language.fr": "French",
    "language.de": "German",
    "language.it": "Italian",
    "language.ja": "Japanese",
    "language.ko": "Korean",
    "language.zh": "Chinese",
    "language.ru": "Russian",
}

_PT: dict[str, str] = {
    "error.unsupported_format": "Formato não reconhecido. Use WAV, MP3, M4A, OGG, Opus, FLAC, WebM, AIFF, WMA, MP4 ou MKV.",
    "error.invalid_audio": "Não foi possível ler o áudio. O arquivo pode estar corrompido ou sem trilha de som.",
    "error.audio_too_short": "O áudio é curto demais. São necessários pelo menos 3 segundos de fala.",
    "error.audio_too_long": "O áudio é longo demais. Envie um arquivo de até 10 minutos.",
    "error.file_too_large": "O arquivo é grande demais. O limite é 500 MB.",
    "error.segment_invalid": "Escolha um trecho entre 3 e 30 segundos dentro do áudio.",
    "error.invalid_name": "Dê um nome com 1 a 60 caracteres.",
    "error.empty_text": "Digite o texto que a voz vai dizer.",
    "error.text_too_long": "O texto passa de 10.000 caracteres. Divida em partes menores.",
    "error.empty_transcript": "Escreva o que é dito no trecho escolhido.",
    "error.invalid_speed": "A velocidade deve ficar entre 0,75× e 1,5×.",
    "error.consent_required": "Confirme que você tem autorização para usar esta voz.",
    "error.invalid_package": "Este arquivo não é um pacote de voz do VoiceGui válido.",
    "error.invalid_request": "Pedido inválido.",
    "error.source_not_found": "O áudio enviado não está mais disponível. Envie de novo.",
    "error.voice_not_found": "Essa voz não existe mais.",
    "error.generation_not_found": "Esse áudio não existe mais.",
    "error.job_not_found": "Essa geração não existe mais.",
    "error.engine_busy": "Já há uma fala sendo gerada. Aguarde ou cancele.",
    "error.already_recording": "Já há uma gravação em andamento.",
    "error.not_recording": "Não há gravação em andamento.",
    "error.ffmpeg_missing": "O ffmpeg não foi encontrado. Instale com: sudo apt install ffmpeg",
    "error.recorder_unavailable": "Não foi possível gravar. Verifique o microfone e o PipeWire.",
    "error.recorder_unavailable.windows": "Não foi possível gravar. Verifique o microfone e as permissões de privacidade.",
    "error.transcriber_unavailable": "A transcrição automática não está instalada. Escreva o texto manualmente.",
    "error.model_missing": "O modelo de voz não foi encontrado. Rode: make setup",
    "error.gpu_unavailable": "A placa de vídeo NVIDIA não está disponível.",
    "error.gpu_busy": "A placa de vídeo está ocupada por outro programa. Feche-o e tente de novo.",
    "error.low_memory": "Pouca memória livre (são necessários 3 GB). Feche alguns programas e tente de novo.",
    "error.out_of_memory": "A memória da placa de vídeo acabou. Feche outros programas e tente de novo.",
    "error.bad_output": "O modelo gerou um áudio com defeito. Tente gerar de novo.",
    "error.timeout": "A geração demorou demais e foi interrompida.",
    "error.cancelled": "Geração cancelada.",
    "error.worker_failed": "O motor de voz parou inesperadamente. Veja o registro em logs.",
    "error.export_failed": "Não foi possível salvar o arquivo. Verifique a pasta de destino.",
    "error.internal": "Algo falhou dentro do VoiceGui. Veja o registro em logs.",
    "error.worker_not_installed": "O motor de voz não está instalado. Rode: make setup",
    "error.worker_closed": "O motor de voz foi encerrado.",
    "error.transcription_failed": "A transcrição falhou. Escreva o texto manualmente.",
    "error.audio_processing_timeout": "O processamento do áudio demorou demais e foi interrompido.",
    "error.microphone_unavailable": "O microfone escolhido não está disponível.",
    "error.microphone_silent": "O microfone não enviou áudio.",
    "error.destination_inside_data": "Escolha uma pasta fora dos dados do VoiceGui.",
    "check.gpu": "Placa de vídeo NVIDIA",
    "check.gpu.fix": "Instale o driver da NVIDIA e reinicie o computador.",
    "check.gpu.ok": "{name}: {free} MiB livres de {total} MiB.",
    "check.gpu.missing": "Nenhuma placa NVIDIA respondeu ao nvidia-smi.",
    "check.voice_model": "Modelo de voz",
    "check.voice_model.ok": "{model} instalado.",
    "check.voice_model.missing": "{model} não foi encontrado.",
    "check.worker": "Motor de voz",
    "check.worker.ok": "Ambiente do motor de voz instalado.",
    "check.worker.missing": "Não encontrado: {path}",
    "check.setup.fix": "Rode a instalação de novo (make setup).",
    "check.setup.fix.windows": "Rode o instalador do VoiceGui de novo (install.cmd).",
    "check.ffmpeg": "ffmpeg",
    "check.ffmpeg.fix": "Instale com: sudo apt install ffmpeg",
    "check.ffmpeg.fix.windows": "Instale com: winget install Gyan.FFmpeg",
    "check.ffmpeg.ok": "ffmpeg e ffprobe instalados.",
    "check.ffmpeg.missing": "Não encontrado: {tools}.",
    "check.microphone": "Microfone",
    "check.microphone.fix": "Conecte um microfone e confira o PipeWire (pacote pipewire-bin).",
    "check.microphone.fix.windows": "Conecte um microfone e permita o acesso ao microfone em Configurações > Privacidade do Windows.",
    "check.microphone.no_recorder": "O pw-record (PipeWire) não foi encontrado.",
    "check.microphone.none": "Nenhum microfone encontrado.",
    "check.microphone.ok": "Microfone padrão: {name}.",
    "check.transcription": "Transcrição automática",
    "check.transcription.fix": "Rode: python -m voicegui.adapters.transcribe.download (ou make setup).",
    "check.transcription.ok": "Modelo de transcrição instalado.",
    "check.transcription.missing": "O modelo de transcrição não foi baixado. Dá para escrever o texto à mão.",
    "check.failed": "Não foi possível verificar.",
    "check.demo": "Modo de demonstração.",
    "language.pt": "Português",
    "language.en": "Inglês",
    "language.es": "Espanhol",
    "language.fr": "Francês",
    "language.de": "Alemão",
    "language.it": "Italiano",
    "language.ja": "Japonês",
    "language.ko": "Coreano",
    "language.zh": "Chinês",
    "language.ru": "Russo",
}

_CATALOGS: dict[Locale, dict[str, str]] = {"en": _EN, "pt": _PT}
