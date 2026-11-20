import { creditMicros, validCredits } from "./creditAmounts";

export type BudgetAmount = number | string | null;
export type BudgetMode = "inherit" | "limited" | "unlimited" | "blocked";
export function budgetMode(limit: BudgetAmount, inherit = false): BudgetMode {
  return inherit
    ? "inherit"
    : limit === null
    ? "unlimited"
    : limit === 0 || limit === "0"
    ? "blocked"
    : "limited";
}
export function budgetLimit(mode: BudgetMode, amount: number | null) {
  return mode === "limited" ? amount : mode === "blocked" ? 0 : null;
}

export const formatTokens = (value: number, language: string) =>
  new Intl.NumberFormat(language, {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);

export function validBudget(
  mode: BudgetMode,
  amount: BudgetAmount,
  inCredits: boolean,
) {
  return (
    mode !== "limited" ||
    (inCredits
      ? validCredits(amount) && creditMicros(amount) > 0n
      : typeof amount === "number" && amount > 0)
  );
}

export function budgetPayload(
  mode: BudgetMode,
  amount: BudgetAmount,
  inCredits: boolean,
) {
  return inCredits
    ? {
        monthly_credits:
          mode === "limited" ? String(amount) : mode === "blocked" ? "0" : null,
      }
    : {
        token_limit: budgetLimit(
          mode,
          typeof amount === "number" ? amount : null,
        ),
      };
}
