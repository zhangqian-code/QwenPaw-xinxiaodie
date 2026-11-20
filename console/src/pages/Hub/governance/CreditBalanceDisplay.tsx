import { Progress } from "antd";
import { useTranslation } from "react-i18next";
import type { HubUsage } from "../../../tauri/hubConnection";
import type { CreditBalance } from "../../../api/modules/hubGovernance";
import { creditMicros, creditProgress, formatCredits } from "./creditAmounts";

export default function CreditBalanceDisplay({
  credits,
  timezone,
  reset_at,
  organization_blocked,
}: Pick<HubUsage, "timezone" | "reset_at" | "organization_blocked"> & {
  credits: CreditBalance;
}) {
  const { t, i18n } = useTranslation();
  const format = (value: string) =>
    `${formatCredits(value, i18n.language)} ${t("hubCredits.unit")}`;
  const progress = creditProgress(credits);
  const reset = reset_at ? new Date(reset_at) : undefined;
  return (
    <div>
      <strong>
        {credits.remaining === null
          ? t("hubCredits.unlimited")
          : t("hubCredits.monthlyRemaining", {
              amount: format(credits.remaining),
            })}
      </strong>
      <div>
        {t("hubCredits.charged")} {format(credits.charged)}
        {credits.limit !== null && ` / ${format(credits.limit)}`}
      </div>
      {progress !== null && (
        <Progress
          aria-label={t("hub.governance.users.usageBudget")}
          percent={progress}
          showInfo={false}
          size="small"
          status={
            organization_blocked || credits.remaining === "0"
              ? "exception"
              : undefined
          }
        />
      )}
      {creditMicros(credits.reserved) > 0n && (
        <div>
          {t("hubCredits.reserved")} {format(credits.reserved)}
        </div>
      )}
      {reset && !Number.isNaN(reset.valueOf()) && (
        <small>
          {t("hubCredits.resets", {
            date: new Intl.DateTimeFormat(i18n.language, {
              timeZone: timezone,
              month: "long",
              day: "numeric",
            }).format(reset),
          })}
        </small>
      )}
      {organization_blocked ? (
        <div role="alert">{t("hubCredits.organizationBlocked")}</div>
      ) : credits.remaining !== null &&
        creditMicros(credits.remaining) === 0n ? (
        <div role="alert">{t("hubCredits.memberBlocked")}</div>
      ) : null}
    </div>
  );
}
