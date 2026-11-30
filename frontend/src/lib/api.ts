import createClient from "openapi-fetch";
import type { components, paths } from "@/lib/api-types";

export type Schemas = components["schemas"];
export type AuthResponse = Schemas["AuthResponse"];
export type User = Schemas["UserRead"];
export type Trip = Schemas["TripRead"];
export type TripPage = Schemas["TripPage"];
export type Run = Schemas["RunResponse"];
export type Version = Schemas["TripVersionRead"];
export type VersionDetail = Schemas["VersionDetail"];
export type VersionDiff = Schemas["VersionDiffResponse"];

export const API_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") ?? "http://localhost:8000";

let accessToken: string | null = null;
let refreshInFlight: Promise<string | null> | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function saveRefreshToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) window.sessionStorage.setItem("travelmind.refresh", token);
  else window.sessionStorage.removeItem("travelmind.refresh");
}

export function getRefreshToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem("travelmind.refresh");
}

function authExpired(): void {
  setAccessToken(null);
  saveRefreshToken(null);
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event("travelmind:auth-expired"));
    if (!["/login", "/register"].includes(window.location.pathname)) {
      window.location.assign("/login");
    }
  }
}

async function refreshAccessToken(): Promise<string | null> {
  if (refreshInFlight) return refreshInFlight;
  refreshInFlight = (async () => {
    const refreshToken = getRefreshToken();
    if (!refreshToken) return null;
    try {
      const response = await fetch(`${API_URL}/api/v1/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!response.ok) return null;
      const payload: unknown = await response.json();
      if (
        typeof payload !== "object" ||
        payload === null ||
        !("access_token" in payload) ||
        !("refresh_token" in payload) ||
        typeof payload.access_token !== "string" ||
        typeof payload.refresh_token !== "string"
      ) {
        return null;
      }
      setAccessToken(payload.access_token);
      saveRefreshToken(payload.refresh_token);
      return payload.access_token;
    } catch {
      return null;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

async function authenticatedFetch(input: Request, init?: RequestInit): Promise<Response> {
  const request = new Request(input, init);
  const send = (token: string | null): Request => {
    const headers = new Headers(request.headers);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    return new Request(request, { headers });
  };
  const path = new URL(request.url).pathname;
  const doesNotRefresh = [
    "/auth/login",
    "/auth/register",
    "/auth/refresh",
    "/auth/logout",
  ].some((suffix) => path.endsWith(suffix));
  let token = accessToken;
  let refreshAttempted = false;
  if (!doesNotRefresh && !token && getRefreshToken()) {
    refreshAttempted = true;
    token = await refreshAccessToken();
    if (!token) authExpired();
  }
  let response = await fetch(send(token));
  if (response.status === 401 && !doesNotRefresh) {
    if (refreshAttempted) {
      if (token) authExpired();
    } else {
      const refreshed = await refreshAccessToken();
      if (refreshed) {
        response = await fetch(send(refreshed));
        if (response.status === 401) authExpired();
      } else {
        authExpired();
      }
    }
  }
  return response;
}

export const openapiClient = createClient<paths>({
  baseUrl: API_URL,
  fetch: authenticatedFetch,
});

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly requestId: string | null,
    readonly retryAfter: string | null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function unwrap<T>(
  result: { response: Response; data?: T },
): Promise<T> {
  const { response, data } = result;
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body: unknown = await response.clone().json();
      if (typeof body === "object" && body !== null) {
        if ("error" in body && typeof body.error === "object" && body.error !== null) {
          const error = body.error;
          if ("message" in error && typeof error.message === "string") {
            message = error.message;
          }
        } else if ("detail" in body && typeof body.detail === "string") {
          message = body.detail;
        }
      }
    } catch {
      // Keep the generic HTTP message when the response is not JSON.
    }
    throw new ApiError(
      message,
      response.status,
      response.headers.get("x-request-id"),
      response.headers.get("retry-after"),
    );
  }
  if (response.status === 204) return undefined as T;
  return data as T;
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await authenticatedFetch(
    new Request(`${API_URL}/api/v1${path}`, {
      ...init,
      headers,
    }),
  );
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    let requestId: string | null = response.headers.get("x-request-id");
    try {
      const body: unknown = await response.clone().json();
      if (typeof body === "object" && body !== null) {
        if ("error" in body && typeof body.error === "object" && body.error !== null) {
          const error = body.error;
          if ("message" in error && typeof error.message === "string") {
            message = error.message;
          }
          if ("request_id" in error && typeof error.request_id === "string") {
            requestId = error.request_id;
          }
        } else if ("detail" in body && typeof body.detail === "string") {
          message = body.detail;
        }
      }
    } catch {
      // Keep the generic HTTP message when the response is not JSON.
    }
    throw new ApiError(
      message,
      response.status,
      requestId,
      response.headers.get("retry-after"),
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  async login(email: string, password: string): Promise<AuthResponse> {
    const result = await openapiClient.POST("/api/v1/auth/login", {
      body: { email, password },
    });
    return unwrap<AuthResponse>(result);
  },
  async register(body: Schemas["UserCreate"]): Promise<AuthResponse> {
    const result = await openapiClient.POST("/api/v1/auth/register", { body });
    return unwrap<AuthResponse>(result);
  },
  async listTrips(offset = 0, status?: string): Promise<TripPage> {
    return apiRequest<TripPage>(
      `/trips?offset=${offset}&limit=20${status ? `&status=${encodeURIComponent(status)}` : ""}`,
    );
  },
  async getTrip(id: string): Promise<Trip> {
    return apiRequest<Trip>(`/trips/${id}`);
  },
  async createTrip(body: Schemas["TripCreateRequest"]): Promise<Trip> {
    return apiRequest<Trip>("/trips", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },
  async plan(id: string, userRequest: string): Promise<Run> {
    return apiRequest<Run>(`/trips/${id}/plan`, {
      method: "POST",
      body: JSON.stringify({ user_request: userRequest }),
    });
  },
  async getRun(id: string): Promise<Run> {
    return apiRequest<Run>(`/runs/${id}`);
  },
  async getVersions(id: string): Promise<Version[]> {
    return apiRequest<Version[]>(`/trips/${id}/versions`);
  },
  async getVersion(id: string, version: number): Promise<VersionDetail> {
    return apiRequest<VersionDetail>(`/trips/${id}/versions/${version}`);
  },
  async getDiff(id: string, from: number, to: number): Promise<VersionDiff> {
    return apiRequest<VersionDiff>(
      `/trips/${id}/versions/${from}/diff/${to}`,
    );
  },
};

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const request = error.requestId ? ` (request ${error.requestId})` : "";
    const retry =
      error.status === 429 && error.retryAfter
        ? ` Retry after ${error.retryAfter} seconds.`
        : "";
    return `${error.message}${retry}${request}`;
  }
  return error instanceof Error ? error.message : "Something went wrong.";
}
