import { useEffect, useMemo, useRef, useState } from "react";
import { Button, Popover, Table, Typography } from "antd";
import { useTranslation } from "react-i18next";
import { invoke } from "@tauri-apps/api/core";
import { create } from "zustand";
import { request } from "../../api/request";
import { isTauriRuntime } from "../../tauri/backendRuntime";
import { useTurnUsageStore } from "./turnUsageStore";
import { readTurnUsageFromResponseCardData } from "./turnUsage";
import {
  creditMicros,
  creditDecimal,
  formatCredits,
  isCreditBalance,
} from "../Hub/governance/creditAmounts";
export { creditMicros } from "../Hub/governance/creditAmounts";

interface UsageCall {
  id: string;
  turn_id: string;
  root_turn_id: string;
  source: string;
  provider_id: string;
  model: string;
  status: string;
  hub_binding?: HubBinding | null;
  usage?: {
    total_tokens?: number | string;
    prompt_tokens?: number | string;
    completion_tokens?: number | string;
  } | null;
}

interface HubBinding {
  hub_id: string;
  user_id: string;
}

export interface ConversationAccounting {
  schema_version: number;
  conversation_key: string;
  turn_id?: string | null;
  hub_calls: number;
  hub_expected_calls?: number;
  running_calls: number;
  running_turns: number;
  coverage: string;
  is_child?: boolean;
  local_stale?: boolean;
  hub_bindings: HubBinding[];
  calls: UsageCall[];
  turns: { id: string; root_turn_id: string; status: string }[];
}

function isAccounting(value: unknown): value is ConversationAccounting {
  if (!value || typeof value !== "object") return false;
  const record = value as Record<string, unknown>;
  return (
    record.schema_version === 2 &&
    typeof record.conversation_key === "string" &&
    Array.isArray(record.calls) &&
    Array.isArray(record.turns) &&
    Array.isArray(record.hub_bindings) &&
    typeof record.hub_calls === "number"
  );
}

interface HubAccounting {
  hub_id: string;
  user_id: string;
  requests: number;
  pending_requests: number;
  stale?: boolean;
  credits: { charged: string; reserved: string; conservative: string };
  details: {
    request_id: string;
    model_id: string;
    model_name?: string;
    actual_tokens?: string | null;
    credit_multiplier: string;
    charged_credits: string;
    status: string;
  }[];
}

const useAccounting = create<{
  sessions: Record<string, ConversationAccounting>;
  put: (value: ConversationAccounting) => void;
}>((set) => ({
  sessions: {},
  put: (value) =>
    set((state) => ({
      sessions: { ...state.sessions, [value.conversation_key]: value },
    })),
}));

const pending = new Map<string, Promise<HubAccounting>>();

function queryHub(
  scope: ConversationAccounting,
  binding: HubBinding,
): Promise<HubAccounting> {
  const key = JSON.stringify([
    binding,
    scope.conversation_key,
    scope.turn_id,
    scope.is_child,
  ]);
  const existing = pending.get(key);
  if (existing) return existing;
  const query = new URLSearchParams({
    conversation_key: scope.conversation_key,
    include_children: String(!scope.is_child),
  });
  if (scope.turn_id) query.set("turn_id", scope.turn_id);
  const load = isTauriRuntime()
    ? invoke<HubAccounting>("hub_conversation_usage", {
        conversationKey: scope.conversation_key,
        turnId: scope.turn_id || null,
        expectedHubId: binding.hub_id,
        expectedUserId: binding.user_id,
        includeChildren: !scope.is_child,
      })
    : request<HubAccounting>("/hub/me/usage/conversations?" + query);
  const result = load
    .then((value) => {
      if (
        value.hub_id !== binding.hub_id ||
        value.user_id !== binding.user_id
      ) {
        throw new Error("hub_usage_account_changed");
      }
      if (
        !Array.isArray(value.details) ||
        !Number.isInteger(value.requests) ||
        value.requests < 0 ||
        !Number.isInteger(value.pending_requests) ||
        value.pending_requests < 0
      ) {
        throw new Error("hub_invalid_usage_response");
      }
      if (
        !isCreditBalance({ limit: null, remaining: null, ...value.credits })
      ) {
        throw new Error("hub_invalid_usage_response");
      }
      return value;
    })
    .finally(() => pending.delete(key));
  pending.set(key, result);
  return result;
}

export function formatUsageCredits(micros: bigint, language = "en"): string {
  return formatCredits(creditDecimal(micros), language);
}

function turnScope(
  initial: ConversationAccounting,
  latest?: ConversationAccounting,
): ConversationAccounting {
  if (!latest || !initial.turn_id) return initial;
  const id = initial.turn_id;
  const calls = latest.calls.filter(
    (call) => call.root_turn_id === id || call.turn_id === id,
  );
  const turns = latest.turns.filter(
    (turn) => turn.id === id || turn.root_turn_id === id,
  );
  const bindings = new Map<string, HubBinding>();
  for (const call of calls) {
    if (call.hub_binding) {
      bindings.set(JSON.stringify(call.hub_binding), call.hub_binding);
    }
  }
  return {
    ...initial,
    calls,
    turns,
    hub_bindings: [...bindings.values()],
    hub_calls: calls.filter((call) => call.source === "hub").length,
    hub_expected_calls: calls.filter(
      (call) => call.source === "hub" && call.status !== "not_admitted",
    ).length,
    running_calls: calls.filter((call) => call.status === "running").length,
    running_turns: turns.filter((turn) => turn.status === "running").length,
    coverage:
      calls.length === 0 && initial.coverage === "unavailable"
        ? "unavailable"
        : calls.some((call) => !call.usage)
        ? "partial"
        : "complete",
  };
}

function UsageSummary({ initial }: { initial: ConversationAccounting }) {
  const { t, i18n } = useTranslation();
  const latest = useAccounting(
    (state) => state.sessions[initial.conversation_key],
  );
  const scope = useMemo(() => turnScope(initial, latest), [initial, latest]);
  const [hub, setHub] = useState<HubAccounting[]>([]);
  const [failed, setFailed] = useState(false);
  const [connectionRevision, setConnectionRevision] = useState(0);
  const [refreshRevision, setRefreshRevision] = useState(0);
  useEffect(() => {
    const reset = () => {
      setHub([]);
      setConnectionRevision((value) => value + 1);
    };
    window.addEventListener("qwenpaw-hub-connection-changed", reset);
    return () =>
      window.removeEventListener("qwenpaw-hub-connection-changed", reset);
  }, []);
  const identity = JSON.stringify([
    scope.conversation_key,
    scope.turn_id,
    scope.hub_bindings,
    scope.hub_calls,
    scope.hub_expected_calls,
    scope.running_calls,
    scope.running_turns,
  ]);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    setHub([]);
    setFailed(false);
    if (!scope.hub_calls) return;
    let attempt = 0;
    const refresh = async () => {
      const results = await Promise.allSettled(
        scope.hub_bindings.map((binding) => queryHub(scope, binding)),
      );
      if (!active) return;
      const values = results.flatMap((result) =>
        result.status === "fulfilled" ? [result.value] : [],
      );
      const incomplete =
        !scope.hub_bindings.length ||
        results.some((result) => result.status === "rejected") ||
        values.reduce((sum, value) => sum + value.requests, 0) <
          (scope.hub_expected_calls ?? scope.hub_calls);
      setHub(values);
      setFailed(incomplete);
      if (
        incomplete ||
        scope.running_calls ||
        scope.running_turns ||
        values.some((value) => value.stale || value.pending_requests)
      ) {
        const delays = [1_000, 2_000, 5_000, 10_000];
        const delay = delays[Math.min(attempt, delays.length - 1)];
        attempt += 1;
        timer = setTimeout(refresh, delay);
      }
    };
    void refresh();
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
    };
  }, [identity, connectionRevision, refreshRevision]);

  let charged = 0n;
  let reserved = 0n;
  let conservative = 0n;
  let malformed = false;
  for (const value of hub) {
    try {
      charged += creditMicros(value.credits.charged);
      reserved += creditMicros(value.credits.reserved);
      conservative += creditMicros(value.credits.conservative);
    } catch {
      malformed = true;
    }
  }
  const selfCalls = scope.calls.filter(
    (call) => call.source === "self_configured",
  );
  const selfTokens = selfCalls.reduce(
    (sum, call) => sum + BigInt(call.usage?.total_tokens || 0),
    0n,
  );
  const hasSelfUsage = selfCalls.some(
    (call) => call.usage?.total_tokens != null,
  );
  const loading = scope.hub_calls > 0 && hub.length === 0 && !failed;
  const partial = failed || malformed || scope.coverage !== "complete";
  const details = (
    <div style={{ maxWidth: "min(600px, 85vw)" }}>
      {scope.hub_calls > 0 && (
        <Table
          size="small"
          scroll={{ x: "max-content" }}
          pagination={{ pageSize: 5 }}
          rowKey="request_id"
          dataSource={hub.flatMap((value) => value.details)}
          columns={[
            {
              title: t("conversationUsage.model"),
              render: (_, row: HubAccounting["details"][number]) =>
                row.model_name || row.model_id,
            },
            {
              title: "Token",
              dataIndex: "actual_tokens",
              render: (value: string | null) => value ?? "—",
            },
            {
              title: t("hubCredits.multiplier"),
              dataIndex: "credit_multiplier",
            },
            {
              title: t("hubCredits.consumption"),
              dataIndex: "charged_credits",
              render: (value: string) => formatCredits(value, i18n.language),
            },
            { title: t("conversationUsage.status"), dataIndex: "status" },
          ]}
        />
      )}
      <Table
        size="small"
        scroll={{ x: "max-content" }}
        pagination={{ pageSize: 5 }}
        rowKey="id"
        dataSource={selfCalls}
        columns={[
          { title: t("conversationUsage.model"), dataIndex: "model" },
          {
            title: t("tokenUsage.promptTokens"),
            render: (_, call: UsageCall) => call.usage?.prompt_tokens ?? "—",
          },
          {
            title: t("tokenUsage.completionTokens"),
            render: (_, call: UsageCall) =>
              call.usage?.completion_tokens ?? "—",
          },
          {
            title: "Token",
            render: (_, call: UsageCall) =>
              call.usage?.total_tokens?.toLocaleString() ??
              t("conversationUsage.unknown"),
          },
          { title: t("conversationUsage.status"), dataIndex: "status" },
        ]}
      />
      {reserved > 0n && (
        <div>
          {t("hubCredits.reserved")} {formatUsageCredits(reserved)}{" "}
          {t("hubCredits.unit")}
        </div>
      )}
      {conservative > 0n && <div>{t("conversationUsage.conservative")}</div>}
      {scope.is_child && <div>{t("conversationUsage.child")}</div>}
      <Button
        size="small"
        onClick={() => {
          setRefreshRevision((value) => value + 1);
          window.dispatchEvent(new Event("qwenpaw-conversation-usage-refresh"));
        }}
      >
        {t("hubConnection.refresh")}
      </Button>
    </div>
  );
  return (
    <Popover content={details} trigger="click">
      <Button
        type="text"
        size="small"
        style={{ height: "auto", whiteSpace: "normal" }}
      >
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {t(
            scope.turn_id
              ? "conversationUsage.turn"
              : "conversationUsage.session",
          )}{" "}
          {scope.hub_calls > 0 &&
            (loading
              ? t("conversationUsage.pending")
              : hub.some((value) => value.requests > 0) ||
                (!failed && hub.length > 0)
              ? formatUsageCredits(charged, i18n.language) +
                " " +
                t("hubCredits.unit")
              : t("conversationUsage.unavailable"))}
          {hub.some((value) => value.pending_requests > 0) &&
            " · " + t("conversationUsage.pending")}
          {scope.hub_calls > 0 && selfCalls.length > 0 && " · "}
          {selfCalls.length > 0 &&
            t("conversationUsage.selfConfigured") +
              " " +
              (hasSelfUsage
                ? selfTokens.toLocaleString(i18n.language) + " Token"
                : t("conversationUsage.unknown"))}
          {!scope.calls.length &&
            t(
              scope.turns.length && scope.coverage === "complete"
                ? "conversationUsage.noCalls"
                : "conversationUsage.unknown",
            )}
          {partial && " · " + t("conversationUsage.partial")}
          {(scope.local_stale || hub.some((value) => value.stale)) &&
            " · " + t("conversationUsage.stale")}
          {scope.running_turns > 0 && " · " + t("conversationUsage.running")}
        </Typography.Text>
      </Button>
    </Popover>
  );
}

export function TurnConversationUsage({
  data,
}: {
  data: Record<string, unknown>;
}) {
  const usage = readTurnUsageFromResponseCardData(data)?.usage;
  const scope = usage?.accounting;
  if (isAccounting(scope)) return <UsageSummary initial={scope} />;
  return usage ? <HistoricalUsage usage={usage} /> : null;
}

function HistoricalUsage({
  usage,
}: {
  usage: NonNullable<
    ReturnType<typeof readTurnUsageFromResponseCardData>
  >["usage"];
}) {
  const { t, i18n } = useTranslation();
  const tokens =
    usage?.total_tokens ||
    (usage?.prompt_tokens || 0) + (usage?.completion_tokens || 0);
  if (!tokens) return null;
  return (
    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
      {t("conversationUsage.historical")}{" "}
      {tokens.toLocaleString(i18n?.language)} Token
      {" · "}
      {t("conversationUsage.unclassified")}
      {usage?.estimated && " · " + t("conversationUsage.estimated")}
    </Typography.Text>
  );
}

export function SessionConversationUsage({
  chatId,
  agentId,
}: {
  chatId?: string | null;
  agentId: string;
}) {
  const [scope, setScope] = useState<ConversationAccounting>();
  const currentIdentity = useRef("");
  const [refreshRevision, setRefreshRevision] = useState(0);
  useEffect(() => {
    const refresh = () => setRefreshRevision((value) => value + 1);
    window.addEventListener("qwenpaw-conversation-usage-refresh", refresh);
    return () =>
      window.removeEventListener("qwenpaw-conversation-usage-refresh", refresh);
  }, []);
  const snapshot = useTurnUsageStore(
    (state) => state.snapshot?.usage?.accounting,
  );
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const identity = JSON.stringify([agentId, chatId]);
    if (currentIdentity.current !== identity) {
      currentIdentity.current = identity;
      setScope(undefined);
    }
    if (!chatId) return;
    const refresh = async () => {
      try {
        const result = await request<ConversationAccounting>(
          "/chats/" + encodeURIComponent(chatId) + "/usage",
        );
        if (!active) return;
        if (!isAccounting(result)) return;
        setScope(result);
        useAccounting.getState().put(result);
        // Background title generation can start after the response closes.
        timer = setTimeout(
          refresh,
          result.running_turns || result.running_calls ? 5_000 : 10_000,
        );
      } catch {
        // Usage remains independent of the chat's request and rendering.
        if (active) {
          setScope((value) => value && { ...value, local_stale: true });
          timer = setTimeout(refresh, 10_000);
        }
      }
    };
    void refresh();
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
    };
  }, [chatId, agentId, snapshot, refreshRevision]);
  return scope ? <UsageSummary initial={scope} /> : null;
}
