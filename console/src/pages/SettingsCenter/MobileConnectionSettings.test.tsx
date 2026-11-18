import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const gatewayMocks = vi.hoisted(() => ({
  getGatewayStatus: vi.fn(),
  startGateway: vi.fn(),
  stopGateway: vi.fn(),
  pair: vi.fn(),
  publishPairSession: vi.fn(),
  listDevices: vi.fn(),
  revokeDevice: vi.fn(),
}));

vi.mock("@/api/modules/mobileGateway", () => ({
  mobileGatewayApi: gatewayMocks,
}));

const hubMocks = vi.hoisted(() => ({
  fetchHubStatus: vi.fn(),
  registerHubMobileEntry: vi.fn(),
  unregisterHubMobileEntry: vi.fn(),
}));

vi.mock("@/tauri/hubConnection", () => hubMocks);

const runtimeMocks = vi.hoisted(() => ({
  isTauriRuntime: vi.fn(() => true),
}));

vi.mock("@/tauri/backendRuntime", () => runtimeMocks);

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

import MobileConnectionSettings from "./MobileConnectionSettings";
import { renderWithProviders } from "@/test/common_setup";

const NOW = Math.floor(Date.now() / 1000);
const FUTURE = NOW + 300;

function lanStatus() {
  return {
    running: true,
    mode: "lan",
    gateway_port: 8765,
    lan_url: "http://192.168.1.5:8765",
    public_url: null,
    tunnel: null,
  };
}

function publicStatus() {
  return {
    running: true,
    mode: "public",
    gateway_port: 8766,
    lan_url: null,
    public_url: "https://temp.trycloudflare.com",
    tunnel: { public_url: "https://temp.trycloudflare.com", pid: 42 },
  };
}

function lanPairing() {
  return {
    session_id: "s1",
    code: "ABC123",
    mode: "lan",
    scan_url: "http://192.168.1.5:8765/m/bridge?sid=s1&code=ABC123",
    expires_at: FUTURE,
    expires_in: 300,
    qr_image: "FAKEPNG",
  };
}

function oneDevice() {
  return {
    device_id: "d1",
    name: "iPhone 15",
    mode: "lan",
    created_at: NOW - 60,
    expires_at: FUTURE,
    expired: false,
    revoked: false,
  };
}

describe("MobileConnectionSettings", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    gatewayMocks.listDevices.mockResolvedValue({ devices: [] });
    hubMocks.fetchHubStatus.mockResolvedValue({ connected: false });
    hubMocks.unregisterHubMobileEntry.mockResolvedValue(undefined);
  });

  it("starts the gateway in the selected mode", async () => {
    gatewayMocks.getGatewayStatus.mockResolvedValue({ running: false });
    gatewayMocks.startGateway.mockResolvedValue(publicStatus());

    renderWithProviders(<MobileConnectionSettings />);

    expect(
      await screen.findByText("mobileConnection.status.notRunning"),
    ).toBeTruthy();

    fireEvent.click(
      screen.getByRole("radio", { name: "mobileConnection.mode.public" }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "mobileConnection.start" }),
    );

    await waitFor(() => {
      expect(gatewayMocks.startGateway).toHaveBeenCalledWith("public");
    });
  });

  it("shows the LAN status and stops the gateway", async () => {
    gatewayMocks.getGatewayStatus.mockResolvedValue(lanStatus());
    gatewayMocks.stopGateway.mockResolvedValue({ running: false });

    renderWithProviders(<MobileConnectionSettings />);

    expect(
      await screen.findByText("mobileConnection.status.lanRunning"),
    ).toBeTruthy();
    expect(screen.getByText("http://192.168.1.5:8765")).toBeTruthy();

    fireEvent.click(
      screen.getByRole("button", { name: "mobileConnection.stop" }),
    );
    await waitFor(() => {
      expect(gatewayMocks.stopGateway).toHaveBeenCalled();
    });
  });

  it("pairs over LAN and shows the QR, code and scan URL", async () => {
    gatewayMocks.getGatewayStatus.mockResolvedValue(lanStatus());
    gatewayMocks.pair.mockResolvedValue(lanPairing());

    renderWithProviders(<MobileConnectionSettings />);

    fireEvent.change(
      await screen.findByPlaceholderText(
        "mobileConnection.pair.deviceNamePlaceholder",
      ),
      { target: { value: "iPhone 15" } },
    );
    fireEvent.click(
      screen.getByRole("button", { name: "mobileConnection.pair.create" }),
    );

    await waitFor(() => {
      expect(gatewayMocks.pair).toHaveBeenCalledWith({
        mode: "lan",
        device_name: "iPhone 15",
        ttl_seconds: 300,
      });
    });
    expect(
      await screen.findByAltText("mobileConnection.pair.qrAlt"),
    ).toBeTruthy();
    expect(
      screen.getByAltText("mobileConnection.pair.qrAlt").getAttribute("src"),
    ).toBe("data:image/png;base64,FAKEPNG");
    expect(
      screen.getByText("http://192.168.1.5:8765/m/bridge?sid=s1&code=ABC123"),
    ).toBeTruthy();
    expect(screen.getByText("ABC123")).toBeTruthy();
  });

  it("expires a stale pairing without rendering the QR", async () => {
    gatewayMocks.getGatewayStatus.mockResolvedValue(lanStatus());
    gatewayMocks.pair.mockResolvedValue({
      ...lanPairing(),
      expires_at: NOW - 5,
    });

    renderWithProviders(<MobileConnectionSettings />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "mobileConnection.pair.create",
      }),
    );

    await waitFor(() => {
      expect(gatewayMocks.pair).toHaveBeenCalled();
    });
    await waitFor(() => {
      expect(screen.queryByAltText("mobileConnection.pair.qrAlt")).toBeNull();
    });
  });

  it("registers a stable Hub entry for public pairing and publishes it", async () => {
    gatewayMocks.getGatewayStatus.mockResolvedValue(publicStatus());
    gatewayMocks.pair.mockResolvedValue({
      session_id: "s2",
      code: "XYZ789",
      mode: "public",
      scan_url: "https://temp.trycloudflare.com/m/bridge?sid=s2&code=XYZ789",
      expires_at: FUTURE,
      expires_in: 300,
      pin: "123456",
      qr_image: null,
    });
    hubMocks.fetchHubStatus.mockResolvedValue({ connected: true });
    hubMocks.registerHubMobileEntry.mockResolvedValue({
      entryUrl: "https://hub.example.com/m/pair?sid=s2",
      stableUrl: "https://hub.example.com/m/go/u1",
    });
    gatewayMocks.publishPairSession.mockResolvedValue({
      session_id: "s2",
      code: "XYZ789",
      mode: "public",
      scan_url: "https://hub.example.com/m/go/u1",
      expires_at: FUTURE,
      expires_in: 300,
      pin: "123456",
      qr_image: "STABLEPNG",
    });

    renderWithProviders(<MobileConnectionSettings />);

    // The gateway is already running in public mode, so the pairing form
    // follows the live mode without a separate selector.
    fireEvent.click(
      await screen.findByRole("button", {
        name: "mobileConnection.pair.create",
      }),
    );

    await waitFor(() => {
      expect(hubMocks.registerHubMobileEntry).toHaveBeenCalledWith(
        "https://temp.trycloudflare.com/m/bridge?sid=s2&code=XYZ789",
      );
    });
    await waitFor(() => {
      expect(gatewayMocks.publishPairSession).toHaveBeenCalledWith(
        "s2",
        "https://hub.example.com/m/go/u1",
      );
    });
    // The stable URL shows both in the gateway card and as the pairing link.
    expect(
      screen.getAllByText("https://hub.example.com/m/go/u1").length,
    ).toBeGreaterThan(0);
    expect(screen.getByText("123456")).toBeTruthy();
  });

  it("clears the Hub entry when a published pairing expires", async () => {
    gatewayMocks.getGatewayStatus.mockResolvedValue(publicStatus());
    gatewayMocks.pair.mockResolvedValue({
      session_id: "s3",
      code: "EXP123",
      mode: "public",
      scan_url: "https://temp.trycloudflare.com/m/bridge?sid=s3&code=EXP123",
      // Already expired: the ticker must drop it on the first tick.
      expires_at: NOW - 5,
      expires_in: 0,
      pin: "654321",
      qr_image: null,
    });
    hubMocks.fetchHubStatus.mockResolvedValue({ connected: true });
    hubMocks.registerHubMobileEntry.mockResolvedValue({
      entryUrl: "https://temp.trycloudflare.com/m/bridge?sid=s3&code=EXP123",
      stableUrl: "https://hub.example.com/m/go/u1",
    });
    gatewayMocks.publishPairSession.mockResolvedValue({
      session_id: "s3",
      code: "EXP123",
      mode: "public",
      scan_url: "https://hub.example.com/m/go/u1",
      expires_at: NOW - 5,
      expires_in: 0,
      pin: "654321",
      qr_image: "STABLEPNG",
    });

    renderWithProviders(<MobileConnectionSettings />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "mobileConnection.pair.create",
      }),
    );

    await waitFor(() => {
      expect(hubMocks.registerHubMobileEntry).toHaveBeenCalled();
    });
    // A stale entry would redirect phones into a dead tunnel session, so it
    // must be unregistered rather than left behind.
    await waitFor(() => {
      expect(hubMocks.unregisterHubMobileEntry).toHaveBeenCalled();
    });
  });

  it("warns that public pairing needs the Hub when it is disconnected", async () => {
    gatewayMocks.getGatewayStatus.mockResolvedValue(publicStatus());
    hubMocks.fetchHubStatus.mockResolvedValue({ connected: false });

    renderWithProviders(<MobileConnectionSettings />);

    expect(
      await screen.findByText("mobileConnection.pair.hubRequired"),
    ).toBeTruthy();
  });

  it("lists paired devices and revokes one", async () => {
    gatewayMocks.getGatewayStatus.mockResolvedValue(lanStatus());
    gatewayMocks.listDevices.mockResolvedValue({ devices: [oneDevice()] });
    gatewayMocks.revokeDevice.mockResolvedValue(undefined);

    renderWithProviders(<MobileConnectionSettings />);

    expect(await screen.findByText("iPhone 15")).toBeTruthy();
    expect(screen.getByText("mobileConnection.devices.active")).toBeTruthy();

    fireEvent.click(
      screen.getByRole("button", { name: "mobileConnection.devices.revoke" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "common.confirm" }));

    await waitFor(() => {
      expect(gatewayMocks.revokeDevice).toHaveBeenCalledWith("d1");
    });
  });
});
