import type {
  ApiClient,
  Diagnostics,
  ExportFormat,
  ExportRequest,
  Generation,
  InputDevice,
  Job,
  Language,
  LanguageOption,
  NewGeneration,
  NewVoice,
  RecordingStatus,
  Segment,
  Source,
  Storage,
  Voice,
} from "../ports/apiClient";
import { getLocale, intlTag, messages } from "../i18n/locale";
import type { Connection } from "../ports/engineConnector";
import { ApiError, type ApiErrorCode } from "../ports/errors";

type Fetch = (url: string, init?: RequestInit) => Promise<Response>;

const enc = encodeURIComponent;

export class HttpApiClient implements ApiClient {
  private readonly root: string;

  constructor(
    private readonly connection: Connection,
    private readonly fetch: Fetch = (url, init) => globalThis.fetch(url, init),
  ) {
    this.root = `${connection.baseUrl.replace(/\/+$/, "")}/api`;
  }

  diagnostics = () => this.get<Diagnostics>("/diagnostics");
  languages = () => this.get<LanguageOption[]>("/languages");
  storage = () => this.get<Storage>("/storage");

  uploadSource = (file: File) => this.upload<Source>("/sources", file);
  deleteSource = (id: string) => this.send<void>("DELETE", `/sources/${enc(id)}`);
  sourceAudioUrl = (id: string) => this.url(`/sources/${enc(id)}/audio`);
  transcribe = async (id: string, segment: Segment, language: Language) =>
    (await this.send<{ transcript: string }>("POST", `/sources/${enc(id)}/transcribe`, { segment, language }))
      .transcript;

  recordingDevices = () => this.get<InputDevice[]>("/recording/devices");
  recordingStatus = () => this.get<RecordingStatus>("/recording");
  startRecording = (deviceId: string | null) =>
    this.send<RecordingStatus>("POST", "/recording/start", { device_id: deviceId });
  stopRecording = () => this.send<Source>("POST", "/recording/stop");
  cancelRecording = () => this.send<RecordingStatus>("POST", "/recording/cancel");

  listVoices = () => this.get<Voice[]>("/voices");
  createVoice = (voice: NewVoice) => this.send<Voice>("POST", "/voices", voice);
  importVoice = (file: File) => this.upload<Voice>("/voices/import", file);
  renameVoice = (id: string, name: string) => this.send<Voice>("PATCH", `/voices/${enc(id)}`, { name });
  deleteVoice = (id: string) => this.send<void>("DELETE", `/voices/${enc(id)}`);
  voiceAudioUrl = (id: string) => this.url(`/voices/${enc(id)}/audio`);
  voicePackageUrl = (id: string) => this.url(`/voices/${enc(id)}/package`);
  saveVoicePackage = async (id: string, destination: string) =>
    (await this.send<{ path: string }>("POST", `/voices/${enc(id)}/package`, { destination })).path;

  createGeneration = (request: NewGeneration) => this.send<Job>("POST", "/generations", request);
  getJob = (id: string) => this.get<Job>(`/jobs/${enc(id)}`);
  cancelJob = (id: string) => this.send<Job>("POST", `/jobs/${enc(id)}/cancel`);
  listGenerations = () => this.get<Generation[]>("/generations");
  getGeneration = (id: string) => this.get<Generation>(`/generations/${enc(id)}`);
  deleteGeneration = (id: string) => this.send<void>("DELETE", `/generations/${enc(id)}`);
  generationAudioUrl = (id: string, speed: number) =>
    this.url(`/generations/${enc(id)}/audio`, { speed: String(speed) });
  generationDownloadUrl = (id: string, format: ExportFormat, speed: number) =>
    this.url(`/generations/${enc(id)}/download`, { format, speed: String(speed) });
  exportGeneration = async (id: string, request: ExportRequest) =>
    (await this.send<{ path: string }>("POST", `/generations/${enc(id)}/export`, request)).path;

  /** URL for <audio src> and downloads, which carry no headers: the token goes in the query. */
  private url(path: string, query: Record<string, string> = {}): string {
    const params = new URLSearchParams(query).toString();
    return `${this.root}${path}?${params ? `${params}&` : ""}token=${enc(this.connection.token)}`;
  }

  private get<T>(path: string): Promise<T> {
    return this.request<T>(path, {});
  }

  private send<T>(method: string, path: string, body?: unknown): Promise<T> {
    if (body === undefined) return this.request<T>(path, { method });
    return this.request<T>(path, {
      method,
      body: JSON.stringify(body),
      headers: { "Content-Type": "application/json" },
    });
  }

  private upload<T>(path: string, file: File): Promise<T> {
    const body = new FormData();
    body.append("file", file, file.name);
    return this.request<T>(path, { method: "POST", body });
  }

  private async request<T>(path: string, init: RequestInit): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set("Authorization", `Bearer ${this.connection.token}`);
    // The engine answers its messages in the interface language.
    headers.set("Accept-Language", intlTag(getLocale()));
    let response: Response;
    try {
      response = await this.fetch(`${this.root}${path}`, { ...init, headers });
    } catch {
      throw new ApiError("unreachable", messages().errors.unreachable);
    }
    if (!response.ok) throw await readError(response);
    return (response.status === 204 ? undefined : await response.json()) as T;
  }
}

async function readError(response: Response): Promise<ApiError> {
  const body: unknown = await response.json().catch(() => null);
  if (body && typeof body === "object" && "code" in body && "message" in body) {
    return new ApiError(body.code as ApiErrorCode, String(body.message), response.status);
  }
  return new ApiError("internal", messages().errors.unexpected(response.status), response.status);
}
