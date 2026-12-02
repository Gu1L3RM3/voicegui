import type { components } from "../api/types/schema";

type Schemas = components["schemas"];

export type Language = Schemas["Language"];
export type LanguageOption = Schemas["LanguageOut"];
export type ErrorCode = Schemas["ErrorCode"];
export type ExportFormat = Schemas["ExportFormat"];
export type EngineState = Schemas["EngineState"];
export type Check = Schemas["CheckOut"];
export type Diagnostics = Schemas["Diagnostics"];
export type Storage = Schemas["StorageOut"];
export type Segment = Schemas["SegmentModel"];
export type Source = Schemas["SourceOut"];
export type InputDevice = Schemas["InputDeviceOut"];
export type RecordingStatus = Schemas["RecordingStatusOut"];
export type RecordingWarning = Schemas["RecordingWarning"];
export type Voice = Schemas["VoiceOut"];
export type NewVoice = Schemas["VoiceCreateIn"];
export type Generation = Schemas["GenerationOut"];
export type NewGeneration = Schemas["GenerationCreateIn"];
export type Job = Schemas["JobOut"];
export type JobPhase = Schemas["JobPhase"];
export type ExportRequest = Schemas["ExportIn"];

export interface SystemApi {
  diagnostics(): Promise<Diagnostics>;
  languages(): Promise<LanguageOption[]>;
  storage(): Promise<Storage>;
}

export interface SourcesApi {
  uploadSource(file: File): Promise<Source>;
  deleteSource(id: string): Promise<void>;
  sourceAudioUrl(id: string): string;
  transcribe(id: string, segment: Segment, language: Language): Promise<string>;
}

export interface RecordingApi {
  recordingDevices(): Promise<InputDevice[]>;
  recordingStatus(): Promise<RecordingStatus>;
  startRecording(deviceId: string | null): Promise<RecordingStatus>;
  stopRecording(): Promise<Source>;
  cancelRecording(): Promise<RecordingStatus>;
}

export interface VoicesApi {
  listVoices(): Promise<Voice[]>;
  createVoice(voice: NewVoice): Promise<Voice>;
  importVoice(file: File): Promise<Voice>;
  renameVoice(id: string, name: string): Promise<Voice>;
  deleteVoice(id: string): Promise<void>;
  voiceAudioUrl(id: string): string;
  voicePackageUrl(id: string): string;
  saveVoicePackage(id: string, destination: string): Promise<string>;
}

export interface GenerationsApi {
  createGeneration(request: NewGeneration): Promise<Job>;
  getJob(id: string): Promise<Job>;
  cancelJob(id: string): Promise<Job>;
  listGenerations(): Promise<Generation[]>;
  getGeneration(id: string): Promise<Generation>;
  deleteGeneration(id: string): Promise<void>;
  generationAudioUrl(id: string, speed: number): string;
  generationDownloadUrl(id: string, format: ExportFormat, speed: number): string;
  exportGeneration(id: string, request: ExportRequest): Promise<string>;
}

export type ApiClient = SystemApi & SourcesApi & RecordingApi & VoicesApi & GenerationsApi;
