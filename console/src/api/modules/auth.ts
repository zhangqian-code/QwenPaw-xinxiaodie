import { getApiToken, getApiUrl } from "../config";
import { responseErrorMessage } from "../error";

const AUTH_STATUS_RETRY_DELAYS_MS = [250, 750] as const;

function isTransientAuthStatus(status: number): boolean {
  return status === 408 || status === 425 || status === 429 || status >= 500;
}

function waitForAuthStatusRetry(delayMs: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, delayMs));
}

export interface LoginResponse {
  token: string;
  username: string;
  message?: string;
}

export interface AuthStatusResponse {
  enabled: boolean;
  has_users: boolean;
  mode?: "hub";
  bootstrap_required?: boolean;
  registration_enabled?: boolean;
  registration_mode?: "open" | "invite" | "closed";
}

export interface AuthUserResponse {
  valid: boolean;
  username: string;
}

export const authApi = {
  login: async (username: string, password: string): Promise<LoginResponse> => {
    const res = await fetch(getApiUrl("/auth/login"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    if (!res.ok) {
      throw new Error(await responseErrorMessage(res, "Login failed"));
    }
    return res.json();
  },

  register: async (
    username: string,
    password: string,
    invite_code?: string,
  ): Promise<LoginResponse> => {
    const res = await fetch(getApiUrl("/auth/register"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username,
        password,
        ...(invite_code ? { invite_code } : {}),
      }),
    });
    if (!res.ok) {
      throw new Error(await responseErrorMessage(res, "Registration failed"));
    }
    return res.json();
  },

  getStatus: async (): Promise<AuthStatusResponse> => {
    const token = getApiToken();
    const options = token
      ? { headers: { Authorization: `Bearer ${token}` } }
      : undefined;
    for (let attempt = 0; ; attempt += 1) {
      try {
        const res = await fetch(getApiUrl("/auth/status"), options);
        if (res.ok) return res.json();
        if (
          !isTransientAuthStatus(res.status) ||
          attempt === AUTH_STATUS_RETRY_DELAYS_MS.length
        ) {
          throw new Error("Failed to check auth status");
        }
      } catch (error) {
        if (
          error instanceof Error &&
          error.message === "Failed to check auth status"
        ) {
          throw error;
        }
        if (attempt === AUTH_STATUS_RETRY_DELAYS_MS.length) {
          throw new Error("Failed to check auth status");
        }
      }
      await waitForAuthStatusRetry(AUTH_STATUS_RETRY_DELAYS_MS[attempt]);
    }
  },

  getCurrentUser: async (): Promise<AuthUserResponse> => {
    const res = await fetch(getApiUrl("/auth/verify"), {
      headers: { Authorization: `Bearer ${getApiToken()}` },
    });
    if (!res.ok) {
      throw new Error(
        await responseErrorMessage(res, "Failed to load current user"),
      );
    }
    return res.json();
  },

  updateProfile: async (
    currentPassword: string,
    newUsername?: string,
    newPassword?: string,
  ): Promise<LoginResponse> => {
    const token = localStorage.getItem("qwenpaw_auth_token") || "";
    const res = await fetch(getApiUrl("/auth/update-profile"), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({
        current_password: currentPassword,
        new_username: newUsername || null,
        new_password: newPassword || null,
      }),
    });
    if (!res.ok) {
      throw new Error(await responseErrorMessage(res, "Update failed"));
    }
    return res.json();
  },
};
