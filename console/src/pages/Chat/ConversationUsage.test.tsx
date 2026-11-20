import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import { renderWithProviders } from "@/test/common_setup";
import { request } from "../../api/request";
import {
  creditMicros,
  formatUsageCredits,
  TurnConversationUsage,
  SessionConversationUsage,
  type ConversationAccounting,
} from "./ConversationUsage";

vi.mock("../../api/request", () => ({ request: vi.fn() }));
vi.mock("../../tauri/backendRuntime", () => ({ isTauriRuntime: () => false }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string) =>
      ({
        "conversationUsage.turn": "本轮消耗",
        "conversationUsage.selfConfigured": "自配模型",
        "conversationUsage.unavailable": "积分待核对",
        "conversationUsage.unknown": "用量未提供",
        "hubCredits.unit": "积分",
      })[key] || key,
    i18n: { language: "zh" },
  }),
}));

function accounting(hub = false): ConversationAccounting {
  return {
    schema_version: 2,
    conversation_key: "conversation",
    turn_id: "turn",
    hub_calls: hub ? 1 : 0,
    running_calls: 0,
    running_turns: 0,
    coverage: "complete",
    hub_bindings: hub ? [{ hub_id: "hub", user_id: "user" }] : [],
    turns: [{ id: "turn", root_turn_id: "turn", status: "completed" }],
    calls: [
      {
        id: "own-call",
        turn_id: "turn",
        root_turn_id: "turn",
        source: "self_configured",
        provider_id: "own",
        model: "model",
        status: "completed",
        usage: { total_tokens: 9180 },
      },
    ],
  };
}

beforeEach(() => vi.mocked(request).mockReset());

describe("conversation consumption", () => {
  it("updates a reply when a background call adds its first Hub binding", async () => {
    const initial = { ...accounting(), conversation_key: "late-background" };
    const binding = { hub_id: "hub", user_id: "user" };
    const latest = {
      ...initial,
      turn_id: null,
      hub_calls: 1,
      hub_bindings: [binding],
      calls: [
        ...initial.calls,
        {
          ...initial.calls[0],
          id: "late-hub",
          source: "hub",
          hub_binding: binding,
        },
      ],
    };
    vi.mocked(request).mockImplementation(async (path) =>
      typeof path === "string" && path.startsWith("/chats/")
        ? latest
        : {
            hub_id: "hub",
            user_id: "user",
            requests: 1,
            pending_requests: 0,
            credits: { charged: "0.0159", reserved: "0", conservative: "0" },
            details: [],
          },
    );
    renderWithProviders(
      <>
        <SessionConversationUsage chatId="background-chat" agentId="a" />
        <TurnConversationUsage data={{ usage: { accounting: initial } }} />
      </>,
    );
    expect(
      await screen.findByRole("button", {
        name: /本轮消耗.*0.02 积分.*9,180 Token/,
      }),
    ).toBeInTheDocument();
  });

  it("shows direct model tokens without asking the Hub", () => {
    renderWithProviders(
      <TurnConversationUsage
        data={{
          usage: { accounting: accounting() },
        }}
      />,
    );
    expect(
      screen.getByRole("button", {
        name: /本轮消耗.*自配模型.*9,180 Token/,
      }),
    ).toBeInTheDocument();
    expect(request).not.toHaveBeenCalled();
  });

  it("combines authoritative credits and direct tokens", async () => {
    vi.mocked(request).mockResolvedValue({
      hub_id: "hub",
      user_id: "user",
      requests: 1,
      pending_requests: 0,
      credits: { charged: "0.0159", reserved: "0", conservative: "0" },
      details: [],
    });
    renderWithProviders(
      <TurnConversationUsage
        data={{
          usage: { accounting: accounting(true) },
        }}
      />,
    );
    expect(
      await screen.findByRole("button", {
        name: /本轮消耗.*0.02 积分.*9,180 Token/,
      }),
    ).toBeInTheDocument();
  });

  it("keeps failed accounting independent of the surrounding chat", async () => {
    vi.mocked(request).mockImplementation((path) =>
      typeof path === "string" && path.startsWith("/hub/")
        ? Promise.reject(new Error("offline"))
        : Promise.resolve({} as never),
    );
    renderWithProviders(
      <>
        <div>Chat remains available</div>
        <TurnConversationUsage
          data={{ usage: { accounting: accounting(true) } }}
        />
      </>,
    );
    expect(
      await screen.findByRole("button", {
        name: /积分待核对/,
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("Chat remains available")).toBeInTheDocument();
  });

  it("preserves precision and never rounds a positive microcredit to zero", () => {
    expect(creditMicros("0.000001")).toBe(1n);
    expect(formatUsageCredits(1n)).toBe("<0.01");
    expect(formatUsageCredits(15900n)).toBe("0.02");
    expect(formatUsageCredits(1000000n)).toBe("1.00");
    expect(formatUsageCredits(0n)).toBe("0.00");
    expect(formatUsageCredits(999999n)).toBe("1.00");
    expect(formatUsageCredits(15900n, "de")).toBe("0,02");
    expect(() => creditMicros("invalid")).toThrow();
  });

  it("labels absent direct usage without claiming zero tokens", () => {
    const scope = accounting();
    scope.calls[0].usage = null;
    scope.coverage = "partial";
    renderWithProviders(
      <TurnConversationUsage
        data={{
          usage: { accounting: scope },
        }}
      />,
    );
    expect(
      screen.getByRole("button", {
        name: /自配模型 用量未提供/,
      }),
    ).toBeInTheDocument();
  });
});
