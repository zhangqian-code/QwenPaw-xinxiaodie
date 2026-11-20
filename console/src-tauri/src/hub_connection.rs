//! Desktop-side enterprise Hub connection (BYOC desktop client mode).
//!
//! The local Python backend keeps executing on this device; the Hub only
//! provides the model gateway, the seat, and the token budget. This module
//! owns the connection lifecycle: login, self-service credential fetch,
//! persistence, and the two environment variables the backend reads at
//! sidecar startup (`QWENPAW_HUB_MODEL_URL` / `QWENPAW_HUB_MODEL_TOKEN`).
//!
//! All HTTP happens here in Rust -- never in the WebView -- so enterprise
//! deployments do not need to widen the Hub's CORS whitelist, and the
//! password is used exactly once and never persisted.

use std::path::PathBuf;
use std::time::Duration;

use serde::{Deserialize, Serialize};
use tauri::Manager;
use sha2::{Digest, Sha256};

const CONNECTION_FILE: &str = "hub-connection.json";

#[tauri::command]
pub(crate) async fn hub_conversation_usage(
    app: tauri::AppHandle,
    conversation_key: String,
    expected_hub_id: String,
    expected_user_id: String,
    turn_id: Option<String>,
    include_children: Option<bool>,
) -> Result<serde_json::Value, String> {
    fn valid_reference(value: &str) -> bool {
        !value.is_empty()
            && value.len() <= 128
            && value.bytes().all(|byte| byte.is_ascii_alphanumeric() || byte == b'-' || byte == b'_')
    }
    if !valid_reference(&conversation_key)
        || !valid_reference(&expected_hub_id)
        || !valid_reference(&expected_user_id)
        || turn_id.as_deref().is_some_and(|value| !valid_reference(value))
    {
        return Err("hub_invalid_usage_reference".into());
    }
    let connection = read_connection(&app).ok_or("hub_not_connected")?;
    let cache_identity = serde_json::json!([
        connection.base_url, connection.session_token, expected_hub_id,
        expected_user_id, conversation_key, turn_id, include_children,
    ]);
    let digest = format!("{:x}", Sha256::digest(cache_identity.to_string().as_bytes()));
    let cache_dir = app.path().app_config_dir().map_err(|_| "cache_unavailable")?
        .join("hub-usage-cache");
    let cache_file = cache_dir.join(format!("{digest}.json"));
    let client = http_client()?;
    let mut query = vec![("conversation_key", conversation_key.as_str())];
    let include_children_value = if include_children.unwrap_or(true) { "true" } else { "false" };
    query.push(("include_children", include_children_value));
    if let Some(value) = turn_id.as_deref() {
        query.push(("turn_id", value));
    }
    let response = client
        .get(format!("{}/api/hub/me/usage/conversations", connection.base_url))
        .bearer_auth(&connection.session_token)
        .query(&query)
        .send()
        .await;
    if let Ok(response) = response {
        if response.status() == reqwest::StatusCode::UNAUTHORIZED
            || response.status() == reqwest::StatusCode::FORBIDDEN
        {
            return Err("hub_usage_unauthorized".into());
        }
        if response.status().is_success() {
            let mut result: serde_json::Value = response.json().await
                .map_err(|_| "hub_invalid_usage_response")?;
            let unchanged = read_connection(&app).is_some_and(|current| {
                current.base_url == connection.base_url
                    && current.session_token == connection.session_token
            });
            if !unchanged {
                return Err("hub_usage_account_changed".into());
            }
            if result["hub_id"].as_str() != Some(&expected_hub_id)
                || result["user_id"].as_str() != Some(&expected_user_id)
                || result["conversation_key"].as_str() != Some(&conversation_key)
            {
                return Err("hub_usage_account_changed".into());
            }
            result["stale"] = serde_json::json!(false);
            if std::fs::create_dir_all(&cache_dir).is_ok() {
                let temporary = cache_dir.join(format!("{}.tmp", uuid::Uuid::new_v4()));
                if let Ok(bytes) = serde_json::to_vec(&result) {
                    if std::fs::write(&temporary, bytes).is_ok() {
                        #[cfg(unix)]
                        {
                            use std::os::unix::fs::PermissionsExt;
                            let _ = std::fs::set_permissions(
                                &temporary, std::fs::Permissions::from_mode(0o600),
                            );
                        }
                        let _ = std::fs::rename(&temporary, &cache_file);
                    }
                    let _ = std::fs::remove_file(&temporary);
                }
            }
            return Ok(result);
        }
    }
    if let Ok(bytes) = std::fs::read(&cache_file) {
        if let Ok(mut result) = serde_json::from_slice::<serde_json::Value>(&bytes) {
            result["stale"] = serde_json::json!(true);
            return Ok(result);
        }
    }
    Err("hub_usage_unavailable".into())
}
const CONNECT_TIMEOUT: Duration = Duration::from_secs(10);
const REQUEST_TIMEOUT: Duration = Duration::from_secs(30);

/// Persisted connection state. The password is deliberately absent: it is
/// used once during `hub_connect` and then discarded. The model token is
/// rotated on every connect, so a reconnect from this device invalidates
/// credentials previously handed to it.
#[derive(Serialize, Deserialize, Clone, Debug)]
#[serde(rename_all = "camelCase")]
struct HubConnection {
    base_url: String,
    username: String,
    /// Control-plane bearer used only for usage queries; invalidated by the
    /// Hub on password change or account disable.
    session_token: String,
    /// Model-gateway origin written to `QWENPAW_HUB_MODEL_URL`.
    model_url: String,
    /// Rotated model capability written to `QWENPAW_HUB_MODEL_TOKEN`.
    model_token: String,
}

#[derive(Deserialize)]
struct LoginResponse {
    token: String,
}

#[derive(Deserialize)]
struct CredentialResponse {
    model_url: String,
    token: String,
}

/// Hub response for the C2 mobile directory registration.
#[derive(Deserialize)]
struct MobileEntryResponse {
    entry_url: String,
    stable_url: String,
}

/// Connection result returned to the WebView after a successful connect.
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct HubConnectResult {
    base_url: String,
    username: String,
    usage: Option<serde_json::Value>,
}

/// Current connection snapshot for the settings UI.
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct HubStatus {
    connected: bool,
    base_url: Option<String>,
    username: Option<String>,
    usage: Option<serde_json::Value>,
}

fn connection_path(app: &tauri::AppHandle) -> Result<PathBuf, String> {
    app.path()
        .app_config_dir()
        .map(|directory| directory.join(CONNECTION_FILE))
        .map_err(|error| format!("app config directory unavailable: {error}"))
}

fn read_connection(app: &tauri::AppHandle) -> Option<HubConnection> {
    let path = connection_path(app).ok()?;
    let content = std::fs::read_to_string(path).ok()?;
    match serde_json::from_str(&content) {
        Ok(connection) => Some(connection),
        Err(error) => {
            log::error!("[hub-connection] stored connection is unreadable: {error}");
            None
        }
    }
}

fn write_connection(
    app: &tauri::AppHandle,
    connection: &HubConnection,
) -> Result<(), String> {
    let path = connection_path(app)?;
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)
            .map_err(|error| format!("failed to create config directory: {error}"))?;
    }
    let content = serde_json::to_string_pretty(connection)
        .map_err(|error| format!("failed to serialize connection: {error}"))?;
    std::fs::write(&path, content)
        .map_err(|error| format!("failed to write connection file: {error}"))
}

/// Feature contribution to the sidecar environment (see `runtime_env.rs`).
pub(crate) fn backend_environment(app: &tauri::AppHandle) -> Vec<(String, String)> {
    match read_connection(app) {
        Some(connection) => vec![
            ("QWENPAW_HUB_MODEL_URL".into(), connection.model_url),
            ("QWENPAW_HUB_MODEL_TOKEN".into(), connection.model_token),
        ],
        None => Vec::new(),
    }
}

fn http_client() -> Result<reqwest::Client, String> {
    reqwest::Client::builder()
        .connect_timeout(CONNECT_TIMEOUT)
        .timeout(REQUEST_TIMEOUT)
        .build()
        .map_err(|error| format!("failed to create HTTP client: {error}"))
}

/// Accept `https://hub.example.com`, `http://192.168.0.25:8088`, and bare
/// hostnames (upgraded to https) while rejecting anything else.
fn normalize_base_url(raw: &str) -> Result<String, String> {
    let trimmed = raw.trim().trim_end_matches('/');
    let candidate = if trimmed.contains("://") {
        trimmed.to_string()
    } else {
        format!("https://{trimmed}")
    };
    let parsed =
        reqwest::Url::parse(&candidate).map_err(|_| "invalid_url".to_string())?;
    if !matches!(parsed.scheme(), "http" | "https") {
        return Err("invalid_url".to_string());
    }
    Ok(parsed.to_string().trim_end_matches('/').to_string())
}

#[cfg(test)]
mod tests {
    use super::{normalize_base_url, MobileEntryResponse};

    #[test]
    fn parses_snake_case_mobile_entry_response() {
        let response: MobileEntryResponse = serde_json::from_str(
            r#"{"entry_url":"https://temp.trycloudflare.com/m/bridge?sid=s&code=c","stable_url":"https://hub.example.com/m/go/u"}"#,
        )
        .unwrap();
        assert_eq!(response.stable_url, "https://hub.example.com/m/go/u");
    }

    #[test]
    fn accepts_https_origins_and_trims_trailing_slashes() {
        assert_eq!(
            normalize_base_url("https://hub.example.com/").unwrap(),
            "https://hub.example.com"
        );
    }

    #[test]
    fn accepts_private_http_origins_for_lan_deployments() {
        assert_eq!(
            normalize_base_url("http://192.168.0.25:8088").unwrap(),
            "http://192.168.0.25:8088"
        );
    }

    #[test]
    fn upgrades_bare_hostnames_to_https() {
        assert_eq!(
            normalize_base_url("hub.example.com").unwrap(),
            "https://hub.example.com"
        );
    }

    #[test]
    fn rejects_non_http_schemes_and_garbage() {
        assert_eq!(
            normalize_base_url("ftp://hub.example.com").unwrap_err(),
            "invalid_url"
        );
        assert_eq!(normalize_base_url("not a url").unwrap_err(), "invalid_url");
        assert_eq!(normalize_base_url("").unwrap_err(), "invalid_url");
    }
}

async fn fetch_usage(
    client: &reqwest::Client,
    connection: &HubConnection,
) -> Option<serde_json::Value> {
    let response = client
        .get(format!("{}/api/hub/me/usage", connection.base_url))
        .bearer_auth(&connection.session_token)
        .send()
        .await
        .ok()?;
    if !response.status().is_success() {
        log::warn!(
            "[hub-connection] usage query failed with status {}",
            response.status()
        );
        return None;
    }
    response.json().await.ok()
}

/// Log in to the enterprise Hub and rotate this device's model credential.
///
/// The returned error strings are stable codes the frontend maps to
/// localized messages: `invalid_url`, `unreachable`, `invalid_credentials`,
/// `hub_byoc_disabled`, `server_error_<status>`.
#[tauri::command]
pub(crate) async fn hub_connect(
    app: tauri::AppHandle,
    base_url: String,
    username: String,
    password: String,
) -> Result<HubConnectResult, String> {
    let base = normalize_base_url(&base_url)?;
    let client = http_client()?;

    let login = client
        .post(format!("{base}/api/auth/login"))
        .json(&serde_json::json!({
            "username": username,
            "password": password,
        }))
        .send()
        .await
        .map_err(|_| "unreachable".to_string())?;
    match login.status().as_u16() {
        200 => {}
        401 | 403 => return Err("invalid_credentials".to_string()),
        status => return Err(format!("server_error_{status}")),
    }
    let login_body: LoginResponse = login
        .json()
        .await
        .map_err(|_| "server_error_invalid_response".to_string())?;

    let credential = client
        .post(format!("{base}/api/hub/my/model-credential"))
        .bearer_auth(&login_body.token)
        .send()
        .await
        .map_err(|_| "unreachable".to_string())?;
    match credential.status().as_u16() {
        200 => {}
        401 => return Err("invalid_credentials".to_string()),
        403 | 503 => return Err("hub_byoc_disabled".to_string()),
        status => return Err(format!("server_error_{status}")),
    }
    let credential_body: CredentialResponse = credential
        .json()
        .await
        .map_err(|_| "server_error_invalid_response".to_string())?;

    let connection = HubConnection {
        base_url: base,
        username,
        session_token: login_body.token,
        model_url: credential_body.model_url,
        model_token: credential_body.token,
    };
    write_connection(&app, &connection)?;
    log::info!(
        "[hub-connection] connected as {} (model gateway configured)",
        connection.username
    );

    let usage = fetch_usage(&client, &connection).await;
    Ok(HubConnectResult {
        base_url: connection.base_url,
        username: connection.username,
        usage,
    })
}

/// Report the persisted connection and current usage, without secrets.
#[tauri::command]
pub(crate) async fn hub_status(app: tauri::AppHandle) -> Result<HubStatus, String> {
    let Some(connection) = read_connection(&app) else {
        return Ok(HubStatus {
            connected: false,
            base_url: None,
            username: None,
            usage: None,
        });
    };
    let usage = match http_client() {
        Ok(client) => fetch_usage(&client, &connection).await,
        Err(error) => {
            log::warn!("[hub-connection] usage query skipped: {error}");
            None
        }
    };
    Ok(HubStatus {
        connected: true,
        base_url: Some(connection.base_url),
        username: Some(connection.username),
        usage,
    })
}

/// Result returned to the WebView after registering a C2 mobile entry.
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct HubMobileEntryResult {
    entry_url: String,
    stable_url: String,
}

/// Register the current one-shot Cloudflare pairing URL with the Hub and
/// return the stable per-user entry under `/m/go/<user id>`.
///
/// The WebView never receives the Hub session token; this command reuses
/// the persisted control-plane credential in Rust.
#[tauri::command]
pub(crate) async fn hub_register_mobile_entry(
    app: tauri::AppHandle,
    entry_url: String,
) -> Result<HubMobileEntryResult, String> {
    let Some(connection) = read_connection(&app) else {
        return Err("hub_not_connected".to_string());
    };
    if entry_url.trim().is_empty() {
        return Err("invalid_entry_url".to_string());
    }
    let client = http_client()?;
    let response = client
        .post(format!(
            "{}/api/hub/my/mobile-entry",
            connection.base_url
        ))
        .bearer_auth(&connection.session_token)
        .json(&serde_json::json!({"entry_url": entry_url}))
        .send()
        .await
        .map_err(|_| "unreachable".to_string())?;
    match response.status().as_u16() {
        200 => {}
        401 | 403 => return Err("invalid_credentials".to_string()),
        status => return Err(format!("server_error_{status}")),
    }
    let body: MobileEntryResponse = response
        .json()
        .await
        .map_err(|_| "server_error_invalid_response".to_string())?;
    log::info!(
        "[hub-connection] registered mobile entry -> {}",
        body.stable_url
    );
    Ok(HubMobileEntryResult {
        entry_url: body.entry_url,
        stable_url: body.stable_url,
    })
}

/// Remove the Hub's C2 mobile entry for this user. Idempotent: a 404 is
/// treated as success because the entry may already have expired or been
/// cleared from another device.
#[tauri::command]
pub(crate) async fn hub_unregister_mobile_entry(
    app: tauri::AppHandle,
) -> Result<(), String> {
    let Some(connection) = read_connection(&app) else {
        return Err("hub_not_connected".to_string());
    };
    let client = http_client()?;
    let response = client
        .delete(format!(
            "{}/api/hub/my/mobile-entry",
            connection.base_url
        ))
        .bearer_auth(&connection.session_token)
        .send()
        .await
        .map_err(|_| "unreachable".to_string())?;
    match response.status().as_u16() {
        200 | 204 | 404 => Ok(()),
        401 | 403 => Err("invalid_credentials".to_string()),
        status => Err(format!("server_error_{status}")),
    }
}

/// Remove the persisted connection. The backend keeps its current process
/// environment until it is restarted (the frontend triggers that itself).
#[tauri::command]
pub(crate) fn hub_disconnect(app: tauri::AppHandle) -> Result<(), String> {
    let path = connection_path(&app)?;
    match std::fs::remove_file(&path) {
        Ok(()) => {
            log::info!("[hub-connection] disconnected");
            Ok(())
        }
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(format!("failed to remove connection file: {error}")),
    }
}
