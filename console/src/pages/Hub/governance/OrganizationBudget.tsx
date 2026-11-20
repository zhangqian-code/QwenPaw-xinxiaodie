import { useTranslation } from "react-i18next";
import { useEffect, useState } from "react";
import { App, Button, Select, Skeleton, Switch } from "antd";
import {
  governanceRequest as request,
  type ModelPolicy,
  type UsageReport,
} from "../../../api/modules/hubGovernance";
import BudgetEditor from "./BudgetEditor";
import {
  budgetMode,
  budgetPayload,
  validBudget,
  type BudgetMode,
  type BudgetAmount,
} from "./budgetUtils";
import { formatCredits } from "./creditAmounts";
import { governanceErrorMessage } from "./errors";
import styles from "./governance.module.less";
import layout from "./OrganizationBudget.module.less";

export default function OrganizationBudget() {
  const { t, i18n } = useTranslation();
  const { message } = App.useApp();
  const [organization, setOrganization] =
    useState<UsageReport["organization"]>();
  const [policy, setPolicy] = useState<ModelPolicy>();
  const [mode, setMode] = useState<BudgetMode>("unlimited");
  const [amount, setAmount] = useState<BudgetAmount>(null);
  const [memberMode, setMemberMode] = useState<BudgetMode>("unlimited");
  const [memberAmount, setMemberAmount] = useState<BudgetAmount>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const load = async () => {
    try {
      const [p, r] = await Promise.all([
        request<ModelPolicy>("admin/model-policy"),
        request<UsageReport>("admin/usage"),
      ]);
      setPolicy(p);
      setOrganization(r.organization);
      const orgLimit = r.organization.credits
        ? r.organization.credits.limit
        : r.organization.token_limit;
      const memberLimit =
        r.default_member_credits === undefined
          ? p.member_token_limit
          : r.default_member_credits;
      setMode(budgetMode(orgLimit));
      setAmount(orgLimit);
      setMemberMode(budgetMode(memberLimit));
      setMemberAmount(memberLimit);
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  };
  useEffect(() => {
    void load();
  }, []);
  if (error)
    return (
      <div role="alert" className={styles.card}>
        {governanceErrorMessage(error, t)}
        <Button onClick={load}>{t("common.retry")}</Button>
      </div>
    );
  if (!policy) return <Skeleton active />;
  const credits = organization?.credits;
  const inCredits = credits !== undefined;
  const save = async (defaults: boolean) => {
    if (
      !validBudget(
        defaults ? memberMode : mode,
        defaults ? memberAmount : amount,
        inCredits,
      )
    ) {
      message.error(t("hub.governance.budget.positiveLimit"));
      return;
    }
    setBusy(true);
    try {
      if (defaults) {
        const settings = { ...policy };
        if (inCredits)
          delete (settings as Partial<ModelPolicy>).member_token_limit;
        const value = budgetPayload(memberMode, memberAmount, inCredits);
        const next = await request<ModelPolicy>("admin/model-policy", "PUT", {
          ...settings,
          ...(inCredits
            ? { default_member_monthly_credits: value.monthly_credits }
            : { member_token_limit: value.token_limit }),
        });
        setPolicy(next);
      } else {
        await request("admin/budgets/organization", "PUT", {
          inherit: false,
          ...budgetPayload(mode, amount, inCredits),
        });
      }
      message.success(t("hub.governance.budget.saved"));
      if (inCredits && !defaults) {
        try {
          const usage = await request<UsageReport>("admin/usage");
          setOrganization(usage.organization);
        } catch (refreshError) {
          message.warning(governanceErrorMessage(refreshError, t));
        }
      }
    } catch (e) {
      message.error(governanceErrorMessage(e, t));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className={layout.settings}>
      <article className={layout.section}>
        <h3>
          {t(
            inCredits
              ? "hubCredits.organizationMonthly"
              : "hub.governance.budget.organizationMonthly",
          )}
        </h3>
        {credits && (
          <dl>
            {(["limit", "charged", "reserved", "remaining"] as const).map(
              (key) => {
                const value = credits[key];
                return (
                  <div key={key}>
                    <dt>{t(`hubCredits.${key}`)}</dt>
                    <dd>
                      {value === null
                        ? t("hub.governance.budget.unlimited")
                        : `${formatCredits(value, i18n.language)} ${t(
                            "hubCredits.unit",
                          )}`}
                    </dd>
                  </div>
                );
              },
            )}
          </dl>
        )}
        <div className={layout.controls}>
          <BudgetEditor
            inCredits={inCredits}
            mode={mode}
            amount={amount}
            onMode={setMode}
            onAmount={setAmount}
          />
          <div className={layout.actions}>
            <Button type="primary" loading={busy} onClick={() => save(false)}>
              {t("common.save")}
            </Button>
          </div>
        </div>
      </article>
      <article className={layout.section}>
        <h3>{t("hub.governance.budget.defaultMember")}</h3>
        <div className={layout.controls}>
          <BudgetEditor
            inCredits={inCredits}
            mode={memberMode}
            amount={memberAmount}
            onMode={setMemberMode}
            onAmount={setMemberAmount}
          />
          <div className={styles.field}>
            <label>{t("hub.governance.budget.timezone")}</label>
            <Select
              aria-label={t("hub.governance.budget.timezone")}
              value={policy.timezone}
              onChange={(timezone) => setPolicy({ ...policy, timezone })}
              options={[
                ...new Set([
                  policy.timezone,
                  "Asia/Shanghai",
                  "UTC",
                  "America/New_York",
                  "Europe/London",
                  "Asia/Tokyo",
                ]),
              ].map((value) => ({ value, label: value }))}
            />
          </div>
          {policy.credit_multipliers_enabled !== undefined && (
            <div className={styles.field}>
              <label>{t("hubCredits.enableMultipliers")}</label>
              <Switch
                aria-label={t("hubCredits.enableMultipliers")}
                checked={policy.credit_multipliers_enabled}
                onChange={(checked) =>
                  setPolicy({ ...policy, credit_multipliers_enabled: checked })
                }
              />
            </div>
          )}
          <div className={layout.actions}>
            <Button type="primary" loading={busy} onClick={() => save(true)}>
              {t("common.save")}
            </Button>
          </div>
        </div>
      </article>
    </div>
  );
}
