import type { CreditBalance } from "../api/modules/hubGovernance";
import { invoke } from "@tauri-apps/api/core";

/** One budget snapshot as computed by the Hub ledger. */
export interface HubUsageEntry {
  credits?: CreditBalance;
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
  reset_at?: string;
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
export async function connectHub(
  baseUrl: string,
  username: string,
  password: string,
): Promise<HubConnectResult> {
  const result = await invoke<HubConnectResult>("hub_connect", { baseUrl, username, password });
  window.dispatchEvent(new Event("qwenpaw-hub-connection-changed"));
  return result;
}

/** Read the persisted connection and current usage, without secrets. */
export function fetchHubStatus(): Promise<HubStatus> {
  return invoke("hub_status");
}

/** Remove the persisted connection (a backend restart applies it). */
export async function disconnectHub(): Promise<void> {
  await invoke("hub_disconnect");
  window.dispatchEvent(new Event("qwenpaw-hub-connection-changed"));
}

/** Result of registering the mobile entry URL with the Hub. */
export interface HubMobileEntry {
  entryUrl: string;
  stableUrl: string;
}

/**
 * Register the mobile gateway pairing URL with the enterprise Hub and get
 * back the stable URL to advertise instead of the temporary tunnel URL.
 */
export function registerHubMobileEntry(
  entryUrl: string,
): Promise<HubMobileEntry> {
  return invoke("hub_register_mobile_entry", { entryUrl });
}

/** Best-effort removal of a previously registered mobile entry. */
export function unregisterHubMobileEntry(): Promise<void> {
  return invoke("hub_unregister_mobile_entry");
}
