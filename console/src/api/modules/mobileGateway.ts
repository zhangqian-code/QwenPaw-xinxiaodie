import { request } from "../request";

/** Gateway mode: LAN only, or public via a Cloudflare quick tunnel. */
export type MobileGatewayMode = "lan" | "public";

export interface MobileGatewayTunnel {
  public_url: string;
  pid: number | null;
}

export interface MobileGatewayStatus {
  running: boolean;
  mode?: MobileGatewayMode;
  gateway_port?: number;
  lan_url?: string | null;
  public_url?: string | null;
  tunnel?: MobileGatewayTunnel | null;
}

export interface MobilePairRequest {
  mode: MobileGatewayMode;
  device_name?: string;
  ttl_seconds?: number;
}

export interface MobilePairResponse {
  session_id: string;
  code: string;
  mode: string;
  scan_url: string;
  expires_at: number;
  expires_in: number;
  pin?: string;
  qr_image?: string | null;
}

export interface MobilePairedDevice {
  device_id: string;
  name: string;
  mode: string;
  created_at: number;
  expires_at: number;
  expired: boolean;
  revoked: boolean;
}

export const mobileGatewayApi = {
  getGatewayStatus: () =>
    request<MobileGatewayStatus>("/mobile/gateway/status"),

  startGateway: (mode: MobileGatewayMode) =>
    request<MobileGatewayStatus>("/mobile/gateway/start", {
      method: "POST",
      body: JSON.stringify({ mode }),
    }),

  stopGateway: () =>
    request<MobileGatewayStatus>("/mobile/gateway/stop", {
      method: "POST",
    }),

  pair: (body: MobilePairRequest) =>
    request<MobilePairResponse>("/mobile/pair", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  publishPairSession: (sessionId: string, stableUrl: string) =>
    request<MobilePairResponse>(
      `/mobile/pair/${encodeURIComponent(sessionId)}/publish`,
      {
        method: "POST",
        body: JSON.stringify({ stable_url: stableUrl }),
      },
    ),

  listDevices: () =>
    request<{ devices: MobilePairedDevice[] }>("/mobile/devices"),

  revokeDevice: (deviceId: string) =>
    request<void>(`/mobile/devices/${encodeURIComponent(deviceId)}`, {
      method: "DELETE",
    }),
};
