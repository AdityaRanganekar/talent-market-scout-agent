import axios from "axios";
import type {
  HealthResponse,
  ScoutResumeRequest,
  ScoutRunResponse,
  ScoutStartRequest,
} from "../types/scout";

const rawBaseUrl =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) || "http://localhost:8000";

export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, "");

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 90000,
  headers: {
    "Content-Type": "application/json",
  },
});

export async function checkHealth(): Promise<HealthResponse> {
  const response = await apiClient.get<HealthResponse>("/health", { timeout: 10000 });
  return response.data;
}

export async function startScoutRun(payload: ScoutStartRequest): Promise<ScoutRunResponse> {
  const response = await apiClient.post<ScoutRunResponse>("/api/scout/start", payload);
  return response.data;
}

export async function resumeScoutRun(payload: ScoutResumeRequest): Promise<ScoutRunResponse> {
  const response = await apiClient.post<ScoutRunResponse>("/api/scout/resume", payload);
  return response.data;
}

export function extractApiError(err: unknown): string {
  if (axios.isAxiosError(err)) {
    if (err.code === "ECONNABORTED") {
      return "Request timed out while waiting for the backend. If Render is waking from sleep, retry in a moment.";
    }
    const detail = err.response?.data?.detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail) && detail.length > 0) {
      const messages = detail
        .map((item) =>
          typeof item === "object" && item !== null && "msg" in item
            ? String((item as { msg: unknown }).msg)
            : String(item),
        )
        .filter(Boolean);
      if (messages.length > 0) {
        return messages.join("; ");
      }
    }
    if (err.message) {
      return `Unable to reach backend (${err.message}).`;
    }
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return "An unexpected error occurred while running the market analysis.";
}
