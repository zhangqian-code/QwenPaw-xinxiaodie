import { useTranslation } from "react-i18next";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Progress } from "antd";
import { RefreshCw } from "lucide-react";
import { governanceRequest as request } from "../../../../../api/modules/hubGovernance";
import type { HubUsage } from "@/tauri/hubConnection";
import CreditBalanceDisplay from "../../../../Hub/governance/CreditBalanceDisplay";
import { isCreditBalance } from "../../../../Hub/governance/creditAmounts";
import { governanceErrorMessage } from "../../../../Hub/governance/errors";
import { fetchHubStatus } from "@/tauri/hubConnection";
import { isTauriRuntime } from "@/tauri/backendRuntime";
import styles from "./HubProviderUsage.module.less";

/**
 * Desktop builds have no Hub governance routes on the local sidecar
 * (`/api/hub/me/usage` 404s with "Not Found"), so there we read the same
 * budget through the persisted Hub connection (`hub_status`) instead. The web
 * console keeps its direct governance request.
 */
export default function HubProviderUsage() {
  const { t, i18n } = useTranslation();
  const [usage, setUsage] = useState<HubUsage>();
  const [error, setError] = useState("");
  const sequence = useRef(0);
  const load = useCallback(async () => {
    const pending = ++sequence.current;
    try {
      if (isTauriRuntime()) {
        const status = await fetchHubStatus();
        if (pending !== sequence.current) return;
        if (status.connected && status.usage) {
          setUsage(status.usage);
          setError("");
        } else {
          setUsage(undefined);
          setError("hub_not_connected");
        }
        return;
      }
      const result = await request<HubUsage>("me/usage");
      if (pending !== sequence.current) return;
      setUsage(result);
      setError("");
    } catch (e) {
      if (pending === sequence.current) setError((e as Error).message);
    }
  }, []);
  useEffect(() => {
    void load();
    const timer = window.setInterval(load, 30000);
    const current = sequence;
    return () => {
      current.current++;
      window.clearInterval(timer);
    };
  }, [load]);
  const member = usage?.member;
  const credits = isCreditBalance(member?.credits) ? member.credits : undefined;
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
        <span>
          {t(
            credits
              ? "hubCredits.monthlyLimit"
              : "hub.governance.dashboard.monthlyTokens",
          )}
        </span>
        <Button
          type="text"
          size="small"
          aria-label={t("hub.governance.member.refreshBudget")}
          icon={<RefreshCw size={13} />}
          onClick={load}
        />
      </div>
      {usage && credits ? (
        <CreditBalanceDisplay {...usage} credits={credits} />
      ) : member?.credits !== undefined ? (
        <span role="alert">{t("hubCredits.invalidUsage")}</span>
      ) : member ? (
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
      {blocked && !credits && (
        <span className={styles.warning}>
          {t("hub.governance.member.budgetUnavailable")}
        </span>
      )}
      {error && (
        <span role="alert" className={styles.warning}>
          {error === "hub_not_connected"
            ? t("hubConnection.notConnected", "Not connected")
            : governanceErrorMessage(error, t)}
          {credits && error !== "hub_not_connected" && (
            <div>{t("hubCredits.stale")}</div>
          )}
        </span>
      )}
    </div>
  );
}
