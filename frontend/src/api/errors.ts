import axios from "axios";
import type { ApiErrorResponse } from "./types";

export function getApiErrorMessage(error: unknown): string {
  if (axios.isAxiosError<ApiErrorResponse>(error)) {
    if (error.code === "ERR_NETWORK") {
      return "Network error — LMCPAFM could not reach the server. Check your connection or try again shortly.";
    }
    if (error.code === "ECONNABORTED") {
      return "Request timed out. If uploading a file, try a smaller file; otherwise wait and retry.";
    }

    if (error.response?.status === 404) {
      return "The server does not have this feature yet. Restart or update the LMCPAFM backend, then try again.";
    }

    const detail = error.response?.data?.detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) => {
          if (typeof item === "string") return item;
          if (item && typeof item === "object" && "msg" in item) {
            const loc = Array.isArray((item as { loc?: unknown }).loc)
              ? (item as { loc: unknown[] }).loc.filter((part) => part !== "body").join(" → ")
              : "";
            const msg = String((item as { msg: unknown }).msg);
            return loc ? `${loc}: ${msg}` : msg;
          }
          return JSON.stringify(item);
        })
        .filter(Boolean);
      if (messages.length) {
        const joined = messages.join(" ");
        if (joined.includes("animal_rationale")) {
          return (
            "Animal justification is filled on Step 2b page 3 (after Study groups), not on the Study plan page. " +
            "If you see this while clicking Continue to study groups, refresh the page after a site update or contact the coordinator."
          );
        }
        return joined;
      }
    }

    return error.message;
  }

  if (error instanceof Error) {
    return error.message;
  }

  return "Unexpected error";
}

/** Use after blob downloads — axios leaves error bodies as Blob, not JSON. */
export async function getApiErrorMessageAsync(error: unknown): Promise<string> {
  if (axios.isAxiosError(error) && error.response?.data instanceof Blob) {
    try {
      const text = await error.response.data.text();
      const body = JSON.parse(text) as ApiErrorResponse;
      if (typeof body.detail === "string" && body.detail.trim()) {
        return body.detail;
      }
    } catch {
      // ignore parse errors
    }
  }
  return getApiErrorMessage(error);
}

export function isNotFoundError(error: unknown): boolean {
  return axios.isAxiosError(error) && error.response?.status === 404;
}

export function isFormBNotFoundError(error: unknown): boolean {
  if (!axios.isAxiosError(error)) {
    return false;
  }
  if (error.response?.status === 404) {
    return true;
  }
  const detail = error.response?.data?.detail;
  return typeof detail === "string" && detail.toLowerCase().includes("form b not found");
}

export function isFormBAccessDeniedError(error: unknown): boolean {
  if (!axios.isAxiosError(error)) {
    return false;
  }
  const detail = error.response?.data?.detail;
  if (typeof detail !== "string") {
    return false;
  }
  const normalized = detail.toLowerCase();
  return (
    normalized.includes("not allowed to access this form b") ||
    normalized.includes("do not have permission to view this form b") ||
    normalized.includes("do not have permission to edit this form b")
  );
}

export function isRecoverableStoredFormBError(error: unknown): boolean {
  return isFormBNotFoundError(error) || isFormBAccessDeniedError(error);
}
