import type { BaseUrlOption, ModelInfo } from "../types";
import { getApiToken, getApiUrl } from "../config";
import { responseErrorMessage } from "../error";

export async function governanceRequest<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const response = await fetch(getApiUrl(`/hub/${path}`), {
    method,
    headers: {
      Authorization: `Bearer ${getApiToken()}`,
      "Content-Type": "application/json",
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok)
    throw new Error(await responseErrorMessage(response, "Hub request failed"));
  return response.status === 204 ? (undefined as T) : response.json();
}

export interface ModelPolicy {
  credit_multipliers_enabled?: boolean;
  gateway_timeout_seconds: number;
  default_model_id: string | null;
  member_token_limit: number | null;
  timezone: string;
  revision: number;
}
export interface ModelProviderPreset {
  protocol?: "chat" | "responses" | "anthropic";
  id: string;
  name: string;
  base_url: string;
  api_key_url?: string;
  api_key_prefix: string;
  api_key_prefixes?: string[];
  freeze_url: boolean;
  base_url_options: BaseUrlOption[];
  models: ModelInfo[];
}

export interface ModelConnection {
  protocol?: "chat" | "responses" | "anthropic";
  provider_id?: string | null;
  id: string;
  name: string;
  base_url: string;
  enabled: boolean;
  quota_scope: string;
  requests_per_minute: number;
  concurrency: number;
  has_key: boolean;
  revision: number;
}
export interface ManagedModel {
  credit_multiplier?: string;
  effective_credit_multiplier?: string;
  template_id?: string | null;
  supports_audio?: boolean | null;
  supports_video?: boolean | null;
  supports_tool_calling?: boolean | null;
  id: string;
  name: string;
  description: string;
  connection_id: string;
  upstream_model: string;
  enabled: boolean;
  all_members: boolean;
  user_ids: string[];
  input_token_limit: number;
  output_token_limit: number | null;
  output_limit_field: string;
  budget_verified: boolean;
  supports_image: boolean | null;
  requests_per_minute: number;
  concurrency: number;
  revision: number;
}
export interface CreditBalance {
  limit: string | null;
  charged: string;
  reserved: string;
  remaining: string | null;
  conservative: string;
}
export interface BudgetUsage {
  credits?: CreditBalance;
  subject: string;
  period: string;
  token_limit: number | null;
  remaining: number | null;
  charged: number;
  actual: number;
  reserved: number;
  conservative: number;
  requests: number;
}
export interface UsageReport {
  default_member_credits?: string | null;
  timezone: string;
  daily: { date: string; tokens: number; credits?: { charged: string } }[];
  organization: BudgetUsage;
  members: (BudgetUsage & {
    user_id: string;
    username: string;
    inherits_budget: boolean;
    runtime_states: string[];
  })[];
  models: {
    model_id: string;
    requests: number;
    charged: number;
    failures: number;
  }[];
}
export interface InviteBatch {
  id: string;
  note: string;
  total: number;
  redeemed: number;
  revoked: number;
  expires_at: string;
}

export interface MemberModelCatalog {
  revision: number;
  default_model_id: string | null;
  models: {
    id: string;
    name: string;
    description: string;
    supports_image: boolean | null;
    supports_agent_thinking: boolean;
    input_token_limit: number;
    output_token_limit: number | null;
  }[];
}

export interface UsageDetailRow {
  credits?: Pick<CreditBalance, "charged" | "reserved" | "conservative">;
  date: string;
  user_id: string;
  username: string;
  model_id: string;
  model_name: string;
  requests: number;
  charged: number;
  actual: number;
  reserved: number;
  conservative: number;
  failures: number;
}
export interface UsageDetails {
  credit_accounting?: boolean;
  timezone: string;
  rows: UsageDetailRow[];
}

export interface CreditRequestRow {
  request_id: string;
  conversation_key?: string | null;
  turn_id?: string | null;
  root_conversation_key?: string | null;
  root_turn_id?: string | null;
  user_id: string;
  model_id: string;
  status: string;
  created_at: string;
  period: string;
  actual_tokens: string | null;
  credit_multiplier: string;
  reserved_credits: string;
  charged_credits: string;
  admin_test: boolean;
}

export interface CreditRequestPage {
  rows: CreditRequestRow[];
  next_cursor: string | null;
}
