import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, App, Button, Divider, Form, Input, Spin } from "antd";
import { Building2, Link, Link2Off, RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";

import { isTauriRuntime } from "@/tauri/backendRuntime";
import { restartAgentHostFresh } from "@/tauri/agentHost";
import {
  connectHub,
  disconnectHub,
  fetchHubStatus,
  type HubStatus,
  type HubUsage,
} from "@/tauri/hubConnection";
import CreditBalanceDisplay from "../Hub/governance/CreditBalanceDisplay";
import { isCreditBalance } from "../Hub/governance/creditAmounts";
import baseStyles from "./index.module.less";

interface ConnectFormValues {
  baseUrl: string;
  username: string;
  password: string;
}

function formatNumber(value: number | null | undefined): string {
  return value === null || value === undefined ? "" : value.toLocaleString();
}

function UsageSummary({ usage }: { usage: HubUsage }) {
  const { t } = useTranslation();
  const member = usage.member;
  if (isCreditBalance(member.credits)) {
    return <CreditBalanceDisplay {...usage} credits={member.credits} />;
  }
  if (member.credits !== undefined) {
    return <Alert type="warning" message={t("hubCredits.invalidUsage")} />;
  }
  const limit =
    member.token_limit === null
      ? t("hubConnection.usage.unlimited", "Unlimited")
      : formatNumber(member.token_limit);
  const rows: Array<[string, string]> = [
    [t("hubConnection.usage.limit", "Monthly token budget"), limit],
    [t("hubConnection.usage.used", "Used"), formatNumber(member.charged)],
    [
      t("hubConnection.usage.reserved", "Reserved by active requests"),
      formatNumber(member.reserved),
    ],
    [
      t("hubConnection.usage.remaining", "Remaining"),
      member.remaining === null ? limit : formatNumber(member.remaining),
    ],
    [
      t("hubConnection.usage.requests", "Requests this period"),
      formatNumber(member.requests),
    ],
    [t("hubConnection.usage.timezone", "Accounting timezone"), usage.timezone],
  ];
  return (
    <div>
      {usage.organization_blocked && (
        <Alert
          type="warning"
          showIcon
          message={t(
            "hubConnection.usage.orgBlocked",
            "The organization budget is exhausted; model requests are rejected.",
          )}
          style={{ marginBottom: 12 }}
        />
      )}
      <dl className={baseStyles.itemGrid}>
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt style={{ margin: 0, fontSize: 12, opacity: 0.65 }}>{label}</dt>
            <dd style={{ margin: "2px 0 0", fontWeight: 500 }}>{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export default function HubConnectionSettings() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const [form] = Form.useForm<ConnectFormValues>();
  const [status, setStatus] = useState<HubStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [connecting, setConnecting] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);

  const [usageStale, setUsageStale] = useState(false);
  const statusSequence = useRef(0);
  const refresh = useCallback(async () => {
    if (!isTauriRuntime()) {
      setLoading(false);
      return;
    }
    const sequence = ++statusSequence.current;
    try {
      const result = await fetchHubStatus();
      if (sequence === statusSequence.current) {
        setStatus(result);
        setUsageStale(false);
      }
    } catch {
      if (sequence === statusSequence.current) setUsageStale(true);
    } finally {
      if (sequence === statusSequence.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const describeError = (error: unknown): string => {
    const code = typeof error === "string" ? error : String(error);
    if (code === "invalid_url")
      return t("hubConnection.errors.invalidUrl", "Invalid server address");
    if (code === "unreachable")
      return t(
        "hubConnection.errors.unreachable",
        "Cannot reach the server; check the address and your network",
      );
    if (code === "invalid_credentials")
      return t(
        "hubConnection.errors.invalidCredentials",
        "Incorrect username or password",
      );
    if (code === "hub_byoc_disabled")
      return t(
        "hubConnection.errors.byocDisabled",
        "Desktop client access is not enabled on this server; contact your administrator",
      );
    if (code.startsWith("server_error_"))
      return (
        t("hubConnection.errors.serverError", "Server error") +
        ` (${code.slice("server_error_".length)})`
      );
    return t("hubConnection.errors.unknown", "Connection failed");
  };

  const restartBackend = async () => {
    try {
      // Fresh restart: re-attaching would keep the previous process env, so a
      // rotated Hub token would stay invalid and the catalog would not load.
      await restartAgentHostFresh();
    } catch (error) {
      message.warning(
        t("hubConnection.restartFailed", "Backend restart failed") +
          `: ${String(error)}`,
      );
    }
  };

  const handleConnect = async (values: ConnectFormValues) => {
    statusSequence.current++;
    setUsageStale(false);
    setConnecting(true);
    try {
      const result = await connectHub(
        values.baseUrl,
        values.username,
        values.password,
      );
      setStatus({
        connected: true,
        baseUrl: result.baseUrl,
        username: result.username,
        usage: result.usage,
      });
      form.setFieldValue("password", "");
      message.success(
        t("hubConnection.connectedToast", "Connected to the enterprise Hub"),
      );
      await restartBackend();
      message.info(
        t(
          "hubConnection.restartNotice",
          "The model configuration applies after the backend restarts.",
        ),
      );
    } catch (error) {
      message.error(describeError(error));
    } finally {
      setConnecting(false);
    }
  };

  const handleDisconnect = async () => {
    statusSequence.current++;
    setUsageStale(false);
    setDisconnecting(true);
    try {
      await disconnectHub();
      setStatus({
        connected: false,
        baseUrl: null,
        username: null,
        usage: null,
      });
      message.success(
        t("hubConnection.disconnectedToast", "Disconnected from the Hub"),
      );
      await restartBackend();
      message.info(
        t(
          "hubConnection.restartNotice",
          "The model configuration applies after the backend restarts.",
        ),
      );
    } catch (error) {
      message.error(String(error));
    } finally {
      setDisconnecting(false);
    }
  };

  if (!isTauriRuntime()) {
    return (
      <div className={baseStyles.preferencePage}>
        <h1 className={baseStyles.pageTitle}>
          {t("hubConnection.title", "Enterprise Hub")}
        </h1>
        <Alert
          type="info"
          showIcon
          message={t(
            "hubConnection.desktopOnly",
            "The enterprise Hub connection is only available in the desktop app.",
          )}
        />
      </div>
    );
  }

  return (
    <div className={baseStyles.preferencePage}>
      <div className={baseStyles.pageTitleRow}>
        <h1 className={baseStyles.pageTitle}>
          {t("hubConnection.title", "Enterprise Hub")}
        </h1>
      </div>
      <p>
        {t(
          "hubConnection.subtitle",
          "Connect this device to an enterprise Hub: model calls are routed through the Hub gateway and governed by your organization's seat and token budget.",
        )}
      </p>
      {usageStale && (
        <Alert
          type="warning"
          message={t(
            status?.usage
              ? "hubCredits.stale"
              : "hubConnection.errors.unreachable",
          )}
        />
      )}
      {loading ? (
        <Spin />
      ) : status?.connected ? (
        <>
          <Alert
            type="success"
            showIcon
            icon={<Building2 size={16} />}
            message={t("hubConnection.connectedAs", "Connected as {{user}}", {
              user: status.username,
            })}
            description={status.baseUrl ?? undefined}
          />
          <div style={{ display: "flex", gap: 8, margin: "16px 0" }}>
            <Button
              icon={<RefreshCw size={14} />}
              disabled={disconnecting}
              onClick={() => void refresh()}
            >
              {t("hubConnection.refresh", "Refresh")}
            </Button>
            <Button
              danger
              icon={<Link2Off size={14} />}
              loading={disconnecting}
              onClick={() => void handleDisconnect()}
            >
              {t("hubConnection.disconnect", "Disconnect")}
            </Button>
          </div>
          {status.usage ? (
            <UsageSummary usage={status.usage} />
          ) : (
            <Alert
              type="warning"
              showIcon
              message={t(
                "hubConnection.usageUnavailable",
                "Usage is temporarily unavailable.",
              )}
            />
          )}
        </>
      ) : (
        <>
          <Form
            form={form}
            layout="vertical"
            onFinish={(values) => void handleConnect(values)}
            disabled={connecting}
          >
            <Form.Item
              name="baseUrl"
              label={t("hubConnection.serverAddress", "Server address")}
              rules={[{ required: true }]}
              extra={t(
                "hubConnection.serverAddressHint",
                "For example https://hub.example.com or http://192.168.0.25:8088",
              )}
            >
              <Input
                placeholder="https://hub.example.com"
                autoComplete="url"
                autoFocus
              />
            </Form.Item>
            <Form.Item
              name="username"
              label={t("hubConnection.username", "Username")}
              rules={[{ required: true }]}
            >
              <Input autoComplete="username" />
            </Form.Item>
            <Form.Item
              name="password"
              label={t("hubConnection.password", "Password")}
              rules={[{ required: true }]}
              extra={t(
                "hubConnection.passwordHint",
                "The password is used once and never stored on this device.",
              )}
            >
              <Input.Password autoComplete="current-password" />
            </Form.Item>
            <Button
              type="primary"
              htmlType="submit"
              icon={<Link size={14} />}
              loading={connecting}
            >
              {connecting
                ? t("hubConnection.connecting", "Connecting…")
                : t("hubConnection.connect", "Connect")}
            </Button>
          </Form>
          <Divider />
          <Alert
            type="info"
            showIcon
            message={t(
              "hubConnection.rotationNotice",
              "Each connection rotates this device's credential; previously issued credentials stop working immediately.",
            )}
          />
        </>
      )}
    </div>
  );
}
