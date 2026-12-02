import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { api, friendlyError } from "./api";

// React가 act() 경고 없이 상태 갱신을 반영하도록 테스트 환경임을 알린다.
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function mountApp(url: string): Promise<HTMLElement> {
  window.history.replaceState(null, "", url);
  document.body.innerHTML = '<div id="root"></div>';
  // main.tsx는 import 시점에 #root로 마운트한다. 테스트마다 새로 불러 이전 렌더와 섞이지 않게 한다.
  vi.resetModules();
  await act(async () => {
    await import("./main");
  });
  return document.getElementById("root")!;
}

describe("console entry", () => {
  beforeEach(() => {
    sessionStorage.clear();
    localStorage.clear();
  });
  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("shows the role login screen when there is no session", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const root = await mountApp("/");

    expect(root.textContent).toContain("Cloud Governance Console");
    const roles = [...root.querySelectorAll(".role-btn .r-title")].map(el => el.textContent);
    expect(roles).toEqual(["관리자로 로그인", "일반 사용자로 로그인"]);
    // 로그인 전에는 어떤 API도 부르지 않는다.
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("rejects a login callback whose state does not match and never exchanges the code", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    sessionStorage.setItem("gov.pkce.state", "expected");
    const root = await mountApp("/?code=abc&state=forged");

    expect(root.querySelector(".alert")?.textContent).toContain("state 불일치");
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});

describe("api()", () => {
  function respond(status: number, body: unknown) {
    return vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }),
    );
  }

  it("sends the bearer token and returns the JSON body", async () => {
    const fetchSpy = respond(200, { ok: true });

    await expect(api<{ ok: boolean }>("/scope", "tok-1")).resolves.toEqual({ ok: true });
    const [, init] = fetchSpy.mock.calls[0];
    expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer tok-1");
    // 본문이 없는 요청에는 content-type을 붙이지 않는다.
    expect(init?.headers).not.toHaveProperty("content-type");
  });

  it("turns 401 into a session-expired signal", async () => {
    respond(401, { message: "Unauthorized" });
    const expired = vi.fn();
    window.addEventListener("gov:session-expired", expired);

    const error = await api("/scope", "tok-1").catch(e => e);
    window.removeEventListener("gov:session-expired", expired);

    expect((error as Error).message).toBe("SESSION_EXPIRED");
    expect(expired).toHaveBeenCalledOnce();
    expect(friendlyError(error)).toContain("세션이 만료");
  });

  it("surfaces the API error code without the response body", async () => {
    respond(409, { error: { code: "PROFILE_VERSION_CONFLICT", message: "details" } });

    await expect(api("/policy-profiles", "tok-1", { method: "POST", body: "{}" })).rejects.toThrow(
      "409 PROFILE_VERSION_CONFLICT",
    );
  });
});
