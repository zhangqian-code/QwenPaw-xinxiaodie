import { useTranslation } from "react-i18next";
import { useCallback, useEffect, useState } from "react";
import { Button, Progress } from "antd";
import { RefreshCw } from "lucide-react";
import {
  governanceRequest as request,
} from "../../../../../api/modules/hubGovernance";
import { governanceErrorMessage } from "../../../../Hub/governance/errors";
import { fetchHubStatus } from "@/tauri/hubConnection";
import { isTauriRuntime } from "@/tauri/backendRuntime";
import styles from "./HubProviderUsage.module.less";

interface UsageMember {
  charged: number;
  reserved: number;
  requests: number;
  token_limit: number | null;
  remaining: number | null;
}

interface UsageState {
  member: UsageMember;
  organization_blocked: boolean;
}

/**
 * Desktop builds have no Hub governance routes on the local sidecar
 * (`/api/hub/me/usage` 404s with "Not Found"), so there we read the same
 * budget through the persisted Hub connection (`hub_status`) instead. The web
 * console keeps its direct governance request.
 */
export default function HubProviderUsage() {
  const { t, i18n } = useTranslation();
  const [usage, setUsage] = useState<UsageState>();
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    try {
      if (isTauriRuntime()) {
        const status = await fetchHubStatus();
        if (status.connected && status.usage) {
          setUsage(status.usage);
          setError("");
        } else {
          setUsage(undefined);
          setError(t("hubConnection.notConnected", "Not connected"));
        }
        return;
      }
      setUsage(await request<NonNullable<UsageState>>("me/usage"));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }, [t]);
  useEffect(() => {
    void load();
    const timer = window.setInterval(load, 30000);
    return () => window.clearInterval(timer);
  }, [load]);
  const member = usage?.member;
  const blocked = member?.remaining === 0 || usage?.organization_blocked;
  const percent = member?.token_limit
    ? Math.min(
        100,
        ((member.charged + member.reserved) / member.token_limit) * 100,
      )
    : member?.token_limit === 0
    ? 100
    : 0;
  const number = (value: number) => value.toLocaleString(i18n.language);
  return (
    <div className={styles.usage}>
      <div className={styles.row}>
        <span>{t("hub.governance.dashboard.monthlyTokens")}</span>
        <Button
          type="text"
          size="small"
          aria-label={t("hub.governance.member.refreshBudget")}
          icon={<RefreshCw size={13} />}
          onClick={load}
        />
      </div>
      {member ? (
        <>
          <div className={styles.amount}>
            <strong>{number(member.charged)}</strong>
            <span>
              /{" "}
              {member.token_limit === null
                ? t("hub.governance.budget.unlimited")
                : number(member.token_limit)}
            </span>
          </div>
          {member.token_limit !== null && (
            <Progress
              percent={percent}
              showInfo={false}
              status={blocked ? "exception" : undefined}
              strokeColor={
                blocked ? "var(--app-error-text)" : "var(--app-accent)"
              }
              size="small"
              aria-label={t("hub.governance.users.usageBudget")}
            />
          )}
          {member.remaining !== null && (
            <div className={styles.row}>
              <span>{t("hub.governance.dashboard.remaining")}</span>
              <span>{number(member.remaining)}</span>
            </div>
          )}
          {member.reserved > 0 && (
            <div className={styles.row}>
              <span>{t("hub.governance.dashboard.reserved")}</span>
              <span>{number(member.reserved)}</span>
            </div>
          )}
        </>
      ) : (
        !error && <span>{t("hub.governance.member.loadingBudget")}</span>
      )}
      {blocked && (
        <span className={styles.warning}>
          {t("hub.governance.member.budgetUnavailable")}
        </span>
      )}
      {error && (
        <span role="alert" className={styles.warning}>
          {governanceErrorMessage(error, t)}
        </span>
      )}
    </div>
  );
}
