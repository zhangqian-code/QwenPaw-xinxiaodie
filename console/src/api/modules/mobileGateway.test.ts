import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../request", () => ({
  request: vi.fn(),
}));

import { mobileGatewayApi } from "./mobileGateway";
import { request } from "../request";

describe("mobileGatewayApi", () => {
  beforeEach(() => {
    vi.mocked(request).mockReset();
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("getGatewayStatus reads the gateway status", async () => {
    const status = {
      running: true,
      mode: "lan",
      gateway_port: 8787,
      lan_url: "http://192.168.1.10:8787",
      public_url: null,
      tunnel: null,
    };
    vi.mocked(request).mockResolvedValue(status);

    await expect(mobileGatewayApi.getGatewayStatus()).resolves.toBe(status);
    expect(request).toHaveBeenCalledWith("/mobile/gateway/status");
  });

  it("startGateway posts the requested mode", async () => {
    const status = { running: true, mode: "public" };
    vi.mocked(request).mockResolvedValue(status);

    await expect(mobileGatewayApi.startGateway("public")).resolves.toBe(status);
    expect(request).toHaveBeenCalledWith("/mobile/gateway/start", {
      method: "POST",
      body: JSON.stringify({ mode: "public" }),
    });
  });

  it("stopGateway posts to the stop endpoint", async () => {
    vi.mocked(request).mockResolvedValue({ running: false });

    await expect(mobileGatewayApi.stopGateway()).resolves.toEqual({
      running: false,
    });
    expect(request).toHaveBeenCalledWith("/mobile/gateway/stop", {
      method: "POST",
    });
  });

  it("pair posts the pairing request body", async () => {
    const pair = {
      session_id: "session-1",
      code: "1234",
      mode: "lan",
      scan_url: "http://192.168.1.10:8787/pair/1234",
      expires_at: 1700000000,
      expires_in: 300,
      pin: "654321",
      qr_image: "aGk=",
    };
    vi.mocked(request).mockResolvedValue(pair);

    const body = {
      mode: "lan" as const,
      device_name: "Pixel",
      ttl_seconds: 300,
    };
    await expect(mobileGatewayApi.pair(body)).resolves.toBe(pair);
    expect(request).toHaveBeenCalledWith("/mobile/pair", {
      method: "POST",
      body: JSON.stringify(body),
    });
  });

  it("publishPairSession posts the stable URL for the session", async () => {
    const published = {
      session_id: "session-1",
      code: "1234",
      mode: "public",
      scan_url: "https://stable.example.com/pair/1234",
      expires_at: 1700000000,
      expires_in: 300,
      pin: "654321",
    };
    vi.mocked(request).mockResolvedValue(published);

    await expect(
      mobileGatewayApi.publishPairSession("session-1", "https://s.example"),
    ).resolves.toBe(published);
    expect(request).toHaveBeenCalledWith("/mobile/pair/session-1/publish", {
      method: "POST",
      body: JSON.stringify({ stable_url: "https://s.example" }),
    });
  });

  it("publishPairSession escapes session ids", async () => {
    vi.mocked(request).mockResolvedValue({} as never);
    await mobileGatewayApi.publishPairSession("a/b c", "https://s.example");
    expect(request).toHaveBeenCalledWith(
      "/mobile/pair/a%2Fb%20c/publish",
      expect.anything(),
    );
  });

  it("listDevices returns the paired device list", async () => {
    const devices = {
      devices: [
        {
          device_id: "device-1",
          name: "Pixel",
          mode: "lan",
          created_at: 1699990000,
          expires_at: 1700000000,
          expired: false,
          revoked: false,
        },
      ],
    };
    vi.mocked(request).mockResolvedValue(devices);

    await expect(mobileGatewayApi.listDevices()).resolves.toBe(devices);
    expect(request).toHaveBeenCalledWith("/mobile/devices");
  });

  it("revokeDevice deletes the device by id", async () => {
    vi.mocked(request).mockResolvedValue(undefined);

    await expect(mobileGatewayApi.revokeDevice("device 1")).resolves.toBe(
      undefined,
    );
    expect(request).toHaveBeenCalledWith("/mobile/devices/device%201", {
      method: "DELETE",
    });
  });

  it("propagates request errors", async () => {
    vi.mocked(request).mockRejectedValue(new Error("gateway offline"));
    await expect(mobileGatewayApi.getGatewayStatus()).rejects.toThrow(
      "gateway offline",
    );
  });
});
