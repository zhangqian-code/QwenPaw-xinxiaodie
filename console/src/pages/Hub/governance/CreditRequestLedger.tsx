import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, Button, Input } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "react-i18next";
import {
  governanceRequest,
  type CreditRequestPage,
  type CreditRequestRow,
} from "../../../api/modules/hubGovernance";
import { UsageTable } from "../../Settings/TokenUsage/components/DataTables";
import { formatCredits } from "./creditAmounts";

type Row = CreditRequestRow & { key: string };

export default function CreditRequestLedger({
  start,
  end,
  userId,
  modelId,
  timezone,
  memberNames,
  modelNames,
}: {
  start: string;
  end: string;
  userId?: string;
  modelId?: string;
  timezone?: string;
  memberNames: Map<string, string>;
  modelNames: Map<string, string>;
}) {
  const { t, i18n } = useTranslation();
  const [rows, setRows] = useState<Row[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const [conversationKey, setConversationKey] = useState("");
  const [turnId, setTurnId] = useState("");
  const sequence = useRef(0);
  const load = useCallback(
    async (after?: string) => {
      const pending = ++sequence.current;
      const query = new URLSearchParams({ start_date: start, end_date: end });
      if (after) query.set("cursor", after);
      if (userId) query.set("user_id", userId);
      if (modelId) query.set("model_id", modelId);
      if (conversationKey) query.set("conversation_key", conversationKey);
      if (turnId) query.set("turn_id", turnId);
      setLoading(true);
      setError(false);
      try {
        const page = await governanceRequest<CreditRequestPage>(
          `admin/usage/requests?${query}`,
        );
        if (pending !== sequence.current) return;
        const next = page.rows.map((row) => ({ ...row, key: row.request_id }));
        setRows((old) => (after ? [...old, ...next] : next));
        setCursor(page.next_cursor);
      } catch {
        if (pending === sequence.current) setError(true);
      } finally {
        if (pending === sequence.current) {
          setLoading(false);
          setLoaded(true);
        }
      }
    },
    [start, end, userId, modelId, conversationKey, turnId],
  );
  useEffect(() => {
    sequence.current++;
    setLoaded(false);
    setRows([]);
    setCursor(null);
    setLoading(false);
  }, [start, end, userId, modelId, conversationKey, turnId]);
  useEffect(() => {
    const pending = sequence;
    return () => {
      pending.current++;
    };
  }, []);
  const dateFormatter = new Intl.DateTimeFormat(i18n.language, {
    timeZone: timezone,
    dateStyle: "short",
    timeStyle: "medium",
  });
  const columns: ColumnsType<Row> = [
    ...(rows.some((row) => row.root_conversation_key)
      ? [
          {
            title: t("conversationUsage.conversationReference"),
            dataIndex: "root_conversation_key",
            ellipsis: true,
            width: 180,
          },
          {
            title: t("conversationUsage.turnReference"),
            dataIndex: "root_turn_id",
            ellipsis: true,
            width: 180,
          },
        ]
      : []),
    {
      title: t("tokenUsage.date"),
      dataIndex: "created_at",
      render: (value: string) => dateFormatter.format(new Date(value)),
    },
    {
      title: t("hub.governance.users.member"),
      dataIndex: "user_id",
      render: (value: string) => memberNames.get(value) ?? value,
    },
    {
      title: t("tokenUsage.model"),
      dataIndex: "model_id",
      render: (value: string) => modelNames.get(value) ?? value,
    },
    {
      title: t("hubCredits.rawTokens"),
      dataIndex: "actual_tokens",
      render: (value: string | null) =>
        value === null
          ? "—"
          : new Intl.NumberFormat(i18n.language).format(BigInt(value)),
    },
    {
      title: t("hubCredits.multiplier"),
      dataIndex: "credit_multiplier",
      render: (value: string) => `${value}×`,
    },
    {
      title: t("hubCredits.consumption"),
      dataIndex: "charged_credits",
      render: (value: string) => formatCredits(value, i18n.language),
    },
    {
      title: t("hubCredits.chargeStatus"),
      key: "status",
      render: (_, row) => {
        const status =
          row.status === "conservative"
            ? "conservative"
            : row.status === "settled"
            ? "settled"
            : row.status === "released"
            ? "noCharge"
            : "reserved";
        return `${t(`hubCredits.${status}`)}${
          row.admin_test ? ` · ${t("hubCredits.adminTest")}` : ""
        }`;
      },
    },
  ];
  return (
    <section>
      <div
        style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 8 }}
      >
        <Input
          aria-label={t("conversationUsage.conversationReference")}
          placeholder={t("conversationUsage.conversationReference")}
          value={conversationKey}
          maxLength={128}
          onChange={(event) => setConversationKey(event.target.value.trim())}
          style={{ width: 240 }}
        />
        <Input
          aria-label={t("conversationUsage.turnReference")}
          placeholder={t("conversationUsage.turnReference")}
          value={turnId}
          maxLength={128}
          onChange={(event) => setTurnId(event.target.value.trim())}
          style={{ width: 240 }}
        />
      </div>
      {!loaded && (
        <Button loading={loading} onClick={() => void load()}>
          {t("hubCredits.ledger")}
        </Button>
      )}
      {loaded && (
        <>
          {error && <Alert type="error" message={t("tokenUsage.loadFailed")} />}
          <UsageTable
            title={t("hubCredits.ledger")}
            rows={rows}
            columns={columns}
          />
          {(cursor || error) && (
            <Button
              loading={loading}
              onClick={() => void load(cursor ?? undefined)}
            >
              {error ? t("common.retry") : t("hubCredits.loadMore")}
            </Button>
          )}
        </>
      )}
    </section>
  );
}
