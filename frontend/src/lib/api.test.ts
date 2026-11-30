import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  apiRequest,
  getAccessToken,
  getRefreshToken,
  saveRefreshToken,
  setAccessToken,
} from "@/lib/api";

function jsonResponse(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("API client token refresh", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState({}, "", "/login");
    window.sessionStorage.clear();
    setAccessToken(null);
    saveRefreshToken(null);
  });

  it("shares one in-flight refresh across concurrent 401 responses and retries once", async () => {
    saveRefreshToken("refresh-old");
    setAccessToken("access-old");
    let refreshCalls = 0;
    let protectedCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL): Promise<Response> => {
      const request = input instanceof Request ? input : new Request(input);
      if (request.url.endsWith("/auth/refresh")) {
        refreshCalls += 1;
        await new Promise((resolve) => setTimeout(resolve, 10));
        return jsonResponse({ access_token: "access-new", refresh_token: "refresh-new" });
      }
      protectedCalls += 1;
      if (request.headers.get("Authorization") !== "Bearer access-new") {
        return jsonResponse({ detail: "expired" }, 401);
      }
      return jsonResponse({ ok: true });
    });
    vi.stubGlobal("fetch", fetchMock);

    await Promise.all([
      apiRequest<{ ok: boolean }>("/me/preferences"),
      apiRequest<{ ok: boolean }>("/me/preferences"),
    ]);

    expect(refreshCalls).toBe(1);
    expect(protectedCalls).toBe(4);
    expect(getAccessToken()).toBe("access-new");
    expect(getRefreshToken()).toBe("refresh-new");
  });

  it("refreshes before protected requests after a page reload", async () => {
    saveRefreshToken("refresh-old");
    const calls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL): Promise<Response> => {
      const request = input instanceof Request ? input : new Request(input);
      if (request.url.endsWith("/auth/refresh")) {
        calls.push("refresh");
        return jsonResponse({ access_token: "access-new", refresh_token: "refresh-new" });
      }
      calls.push("protected");
      return request.headers.get("Authorization") === "Bearer access-new"
        ? jsonResponse({ ok: true })
        : jsonResponse({ detail: "missing access token" }, 401);
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiRequest<{ ok: boolean }>("/trips")).resolves.toEqual({ ok: true });

    expect(calls).toEqual(["refresh", "protected"]);
    expect(getAccessToken()).toBe("access-new");
  });

  it("retries once then clears the session and emits an expiry event when refresh fails", async () => {
    saveRefreshToken("refresh-old");
    setAccessToken("access-old");
    const expired = vi.fn();
    window.addEventListener("travelmind:auth-expired", expired);
    let protectedCalls = 0;
    let refreshCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL): Promise<Response> => {
      const request = input instanceof Request ? input : new Request(input);
      if (request.url.endsWith("/auth/refresh")) {
        refreshCalls += 1;
        return jsonResponse({ detail: "expired refresh" }, 401);
      }
      protectedCalls += 1;
      return jsonResponse({ detail: "expired" }, 401);
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiRequest("/me/preferences")).rejects.toMatchObject({ status: 401 });
    expect(protectedCalls).toBe(1);
    expect(refreshCalls).toBe(1);
    expect(getAccessToken()).toBeNull();
    expect(getRefreshToken()).toBeNull();
    expect(expired).toHaveBeenCalledOnce();
    window.removeEventListener("travelmind:auth-expired", expired);
  });
});
