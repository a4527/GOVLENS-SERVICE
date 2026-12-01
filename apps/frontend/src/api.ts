const API = import.meta.env.VITE_API_BASE_URL ?? "";

export async function api<T>(path: string, token: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API}${path}`, { ...init, headers: { ...(init?.body ? { "content-type": "application/json" } : {}), Authorization: `Bearer ${token}`, ...init?.headers } });
  if (!res.ok) {
    // 401은 대개 Cognito access token 만료다. API Gateway authorizer는 우리 오류 형식이 아니라
    // {"message":"Unauthorized"}를 반환하므로 code를 찾지 못한다. 식별 가능한 문구로 던지고
    // 전역 이벤트를 쏘아, 어디서 발생했든 App이 세션 만료 배너로 재로그인을 유도하게 한다.
    if (res.status === 401) {
      try { window.dispatchEvent(new Event("gov:session-expired")); } catch { /* 무시 */ }
      throw new Error("SESSION_EXPIRED");
    }
    const d = await res.json().catch(() => null) as { code?: string; error?: { code?: string } } | null;
    const code = d?.error?.code ?? d?.code;
    throw new Error(code ? `${res.status} ${code}` : `요청 실패 (${res.status})`);
  }
  return res.json() as Promise<T>;
}
export function friendlyError(e: unknown): string {
  const m = (e as Error)?.message ?? String(e);
  return m === "SESSION_EXPIRED" ? "세션이 만료되었습니다. 상단의 '다시 로그인'을 눌러 주세요." : m;
}
