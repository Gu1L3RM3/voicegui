import { messages } from "../i18n/locale";
import type { ErrorCode } from "./apiClient";

/** `unreachable` is the only code born in the UI: the engine did not answer. */
export type ApiErrorCode = ErrorCode | "unreachable";

/** A failed engine operation. `message` is in the interface language and is what the UI shows. */
export class ApiError extends Error {
  constructor(
    readonly code: ApiErrorCode,
    message: string,
    readonly status = 0,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  const detail = error instanceof Error ? error.message : String(error);
  return new ApiError("internal", messages().errors.interface(detail));
}
