import { invoke } from "@tauri-apps/api/core";

/** One budget snapshot as computed by the Hub ledger. */
export interface HubUsageEntry {
  charged: number;
  actual: number;
  reserved: number;
  conservative: number;
  requests: number;
  token_limit: number | null;
  remaining: number | null;
}

/** Response shape of the Hub's GET /api/hub/me/usage endpoint. */
export interface HubUsage {
  member: HubUsageEntry;
  organization_blocked: boolean;
  timezone: string;
}

export interface HubConnectResult {
  baseUrl: string;
  username: string;
  usage: HubUsage | null;
}

export interface HubStatus {
  connected: boolean;
  baseUrl: string | null;
  username: string | null;
  usage: HubUsage | null;
}

/**
 * Log in to the enterprise Hub and rotate this device's model credential.
 * Rejects with a stable error code (invalid_url, unreachable,
 * invalid_credentials, hub_byoc_disabled, server_error_<status>) that the
 * caller maps to localized text.
 */
export function connectHub(
  baseUrl: string,
  username: string,
  password: string,
): Promise<HubConnectResult> {
  return invoke("hub_connect", { baseUrl, username, password });
}

/** Read the persisted connection and current usage, without secrets. */
export function fetchHubStatus(): Promise<HubStatus> {
  return invoke("hub_status");
}

/** Remove the persisted connection (a backend restart applies it). */
export function disconnectHub(): Promise<void> {
  return invoke("hub_disconnect");
}
