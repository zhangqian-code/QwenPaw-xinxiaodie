import type { CreditBalance } from "../../../api/modules/hubGovernance";

const SCALE = 1_000_000n;
const DECIMAL = /^\d{1,32}(?:\.\d{1,6})?$/;

export function creditMicros(value: string): bigint {
  const [whole, fraction = ""] = value.split(".");
  return BigInt(whole) * SCALE + BigInt(fraction.padEnd(6, "0"));
}

export function validCredits(value: unknown): value is string {
  return (
    typeof value === "string" &&
    DECIMAL.test(value) &&
    creditMicros(value) <= 9_223_372_036_854_775_807n
  );
}

export function creditDecimal(micros: bigint): string {
  const whole = (micros / SCALE).toString();
  const fraction = (micros % SCALE)
    .toString()
    .padStart(6, "0")
    .replace(/0+$/, "");
  return fraction ? `${whole}.${fraction}` : whole;
}

export function formatCredits(value: string, language: string): string {
  const micros = creditMicros(value);
  const cents =
    micros > 0n && micros < 10_000n ? 1n : (micros + 5_000n) / 10_000n;
  const formatter = new Intl.NumberFormat(language);
  const integer = formatter.format(cents / 100n);
  const fraction = (cents % 100n).toString().padStart(2, "0");
  const decimal =
    formatter.formatToParts(1.1).find((part) => part.type === "decimal")
      ?.value ?? ".";
  const digits = new Intl.NumberFormat(language, { useGrouping: false });
  return (
    (micros > 0n && micros < 10_000n ? "<" : "") +
    integer +
    decimal +
    [...fraction].map((digit) => digits.format(Number(digit))).join("")
  );
}

export function creditProgress(credits: CreditBalance): number | null {
  if (credits.limit === null) return null;
  const limit = creditMicros(credits.limit);
  if (limit === 0n) return 100;
  const used = creditMicros(credits.charged) + creditMicros(credits.reserved);
  return used >= limit ? 100 : Number((used * 10000n) / limit) / 100;
}

export function isCreditBalance(
  value: CreditBalance | undefined,
): value is CreditBalance {
  if (!value) return false;
  const validAmount = (amount: unknown) =>
    typeof amount === "string" && DECIMAL.test(amount);
  return (
    [value.charged, value.reserved, value.conservative].every(validAmount) &&
    (value.limit === null || validAmount(value.limit)) &&
    (value.remaining === null || validAmount(value.remaining))
  );
}
