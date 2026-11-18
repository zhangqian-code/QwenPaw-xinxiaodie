import { beforeEach, describe, expect, it, vi } from "vitest";

// vitest excludes **/src/tauri/** from collection, so this wrapper test
// lives here and imports the Tauri bridge through its alias. The invoke
// mock below (plus the test alias for @tauri-apps/api/core) keeps the
// bridge importable outside desktop builds.
vi.mock("@tauri-apps/api/core", () => ({
  invoke: vi.fn(),
}));

import { invoke } from "@tauri-apps/api/core";
import {
  connectHub,
  disconnectHub,
  fetchHubStatus,
  registerHubMobileEntry,
  unregisterHubMobileEntry,
} from "@/tauri/hubConnection";

describe("hubConnection tauri wrapper", () => {
  beforeEach(() => {
    vi.mocked(invoke).mockReset();
  });

  it("connectHub invokes hub_connect with credentials", async () => {
    vi.mocked(invoke).mockResolvedValue({
      baseUrl: "https://hub.example.com",
      username: "alice",
      usage: null,
    });

    await expect(
      connectHub("https://hub.example.com", "alice", "secret"),
    ).resolves.toEqual({
      baseUrl: "https://hub.example.com",
      username: "alice",
      usage: null,
    });
    expect(invoke).toHaveBeenCalledWith("hub_connect", {
      baseUrl: "https://hub.example.com",
      username: "alice",
      password: "secret",
    });
  });

  it("fetchHubStatus invokes hub_status", async () => {
    const status = {
      connected: true,
      baseUrl: "https://h",
      username: "a",
      usage: null,
    };
    vi.mocked(invoke).mockResolvedValue(status);

    await expect(fetchHubStatus()).resolves.toBe(status);
    expect(invoke).toHaveBeenCalledWith("hub_status");
  });

  it("disconnectHub invokes hub_disconnect", async () => {
    vi.mocked(invoke).mockResolvedValue(undefined);
    await expect(disconnectHub()).resolves.toBeUndefined();
    expect(invoke).toHaveBeenCalledWith("hub_disconnect");
  });

  it("registerHubMobileEntry invokes hub_register_mobile_entry with the pairing URL", async () => {
    const entry = {
      entryUrl: "https://try.example.com/pair",
      stableUrl: "https://stable.example.com/pair",
    };
    vi.mocked(invoke).mockResolvedValue(entry);

    await expect(
      registerHubMobileEntry("https://try.example.com/pair"),
    ).resolves.toEqual(entry);
    expect(invoke).toHaveBeenCalledWith("hub_register_mobile_entry", {
      entryUrl: "https://try.example.com/pair",
    });
  });

  it("registerHubMobileEntry propagates invoke errors", async () => {
    vi.mocked(invoke).mockRejectedValue(new Error("hub offline"));
    await expect(
      registerHubMobileEntry("https://try.example.com/pair"),
    ).rejects.toThrow("hub offline");
  });

  it("unregisterHubMobileEntry invokes hub_unregister_mobile_entry", async () => {
    vi.mocked(invoke).mockResolvedValue(undefined);
    await expect(unregisterHubMobileEntry()).resolves.toBeUndefined();
    expect(invoke).toHaveBeenCalledWith("hub_unregister_mobile_entry");
  });
});
