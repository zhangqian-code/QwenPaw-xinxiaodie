import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

describe("desktop conversation usage command", () => {
  it("is registered and granted through the window's Hub capability", () => {
    const root = existsSync(resolve(process.cwd(), "src-tauri"))
      ? resolve(process.cwd(), "src-tauri")
      : resolve(process.cwd(), "console/src-tauri");
    const permissions = readFileSync(
      resolve(root, "permissions/hub-connection.toml"),
      "utf8",
    );
    const handlers = readFileSync(
      resolve(root, "src/lib.rs"),
      "utf8",
    );
    const capability = JSON.parse(
      readFileSync(
        resolve(root, "capabilities/default.json"),
        "utf8",
      ),
    );
    expect(permissions).toMatch(
      /commands\.allow\s*=\s*\[[\s\S]*"hub_conversation_usage"/,
    );
    expect(handlers).toContain("hub_connection::hub_conversation_usage");
    expect(capability.permissions).toContain("hub-connection");
  });
});
