// Thin API client. The access token lives in sessionStorage: it is cleared when
// the browser tab closes. (Phase 1 moves to OIDC with httpOnly refresh cookies.)

const TOKEN_KEY = "enersynvra.token";
const USER_KEY = "enersynvra.user";

export type Level = "none" | "view" | "edit" | "manage";
export type ModuleKey = "acquisition" | "engineering" | "commercial" | "supply" | "projects" | "energy" | "assets" | "finance";

export type User = {
  email: string;
  name: string;
  role: string;
  role_label: string;
  tenant: string;
  company_line: string;
  is_admin: boolean;
  can_export?: boolean;
  must_change_password: boolean;
  access: Record<ModuleKey, Level>;
  modules: { key: ModuleKey; label: string; level: Level; level_label: string }[];
};

export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string, public missing: string[] = []) {
    super(message);
  }
}

function read(key: string): string | null {
  try {
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

export const session = {
  token: () => read(TOKEN_KEY),
  user: (): User | null => {
    const raw = read(USER_KEY);
    return raw ? (JSON.parse(raw) as User) : null;
  },
  save(token: string, user: User) {
    try {
      sessionStorage.setItem(TOKEN_KEY, token);
      sessionStorage.setItem(USER_KEY, JSON.stringify(user));
    } catch {
      /* storage unavailable: the session lasts for this page only */
    }
  },
  setUser(user: User) {
    try {
      sessionStorage.setItem(USER_KEY, JSON.stringify(user));
    } catch {
      /* ignore */
    }
  },
  clear() {
    try {
      sessionStorage.removeItem(TOKEN_KEY);
      sessionStorage.removeItem(USER_KEY);
    } catch {
      /* ignore */
    }
  },
};

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  const token = session.token();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(path, { ...init, headers });
  if (res.status === 401 && token) {
    session.clear();
    window.location.assign("/login?expired=1");
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    let code: string | undefined;
    let missing: string[] = [];
    try {
      const body = await res.json();
      const detail = body.detail;
      if (typeof detail === "string") message = detail;
      else if (detail?.message) {
        message = detail.message;
        code = detail.code;
        if (Array.isArray(detail.missing)) missing = detail.missing;
      }
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, message, code, missing);
  }
  return res.json() as Promise<T>;
}

export async function login(email: string, password: string): Promise<User> {
  const body = await api<{ access_token: string; user: User }>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  session.save(body.access_token, body.user);
  return body.user;
}

/** Fetch a file with the signed-in user's token and save it under the given name. */
export async function download(path: string, name: string) {
  const res = await fetch(path, { headers: { Authorization: `Bearer ${session.token() ?? ""}` } });
  if (!res.ok) throw new Error("The download failed. Try again.");
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
