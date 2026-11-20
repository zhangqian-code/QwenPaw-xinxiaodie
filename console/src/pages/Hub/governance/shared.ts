export function editable<T extends { id: string; revision: number }>(value: T) {
  return Object.fromEntries(
    Object.entries(value).filter(
      ([key]) =>
        !["id", "revision", "effective_credit_multiplier"].includes(key),
    ),
  ) as Omit<T, "id" | "revision">;
}
