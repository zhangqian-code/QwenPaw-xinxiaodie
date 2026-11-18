import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  App,
  Button,
  Card,
  Divider,
  Form,
  Input,
  InputNumber,
  Popconfirm,
  Radio,
  Spin,
  Table,
  Tag,
  Typography,
} from "antd";
import { Copy, QrCode, RefreshCw, Smartphone, StopCircle } from "lucide-react";
import { useTranslation } from "react-i18next";

import {
  mobileGatewayApi,
  type MobileGatewayMode,
  type MobileGatewayStatus,
  type MobilePairResponse,
  type MobilePairedDevice,
} from "@/api/modules/mobileGateway";
import { isTauriRuntime } from "@/tauri/backendRuntime";
import {
  fetchHubStatus,
  registerHubMobileEntry,
  unregisterHubMobileEntry,
} from "@/tauri/hubConnection";
import baseStyles from "./index.module.less";

const MIN_PAIR_TTL = 30;
const MAX_PAIR_TTL = 900;
const DEFAULT_PAIR_TTL = 300;
/** The pairing payload's TTL counts from creation; refresh before it lapses. */
const PAIRING_REFRESH_MARGIN_SECONDS = 30;

interface PairFormValues {
  deviceName: string;
  ttlSeconds: number;
}

function formatTime(epochSeconds: number): string {
  return new Date(epochSeconds * 1000).toLocaleString();
}

function DeviceStatusTag({ device }: { device: MobilePairedDevice }) {
  const { t } = useTranslation();
  if (device.revoked) {
    return (
      <Tag color="default">
        {t("mobileConnection.devices.revoked", "Revoked")}
      </Tag>
    );
  }
  if (device.expired) {
    return (
      <Tag color="warning">
        {t("mobileConnection.devices.expired", "Expired")}
      </Tag>
    );
  }
  return (
    <Tag color="success">{t("mobileConnection.devices.active", "Active")}</Tag>
  );
}

export default function MobileConnectionSettings() {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const [pairForm] = Form.useForm<PairFormValues>();

  const [status, setStatus] = useState<MobileGatewayStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [mode, setMode] = useState<MobileGatewayMode>("lan");

  const [pairing, setPairing] = useState<MobilePairResponse | null>(null);
  const [pairingLoading, setPairingLoading] = useState(false);
  /** Seconds left before the active pairing session expires. */
  const [remaining, setRemaining] = useState(0);

  const [devices, setDevices] = useState<MobilePairedDevice[]>([]);
  const [devicesLoading, setDevicesLoading] = useState(false);

  const [hubConnected, setHubConnected] = useState(false);
  const [hubStableUrl, setHubStableUrl] = useState<string | null>(null);
  const registeringRef = useRef(false);

  const refreshDevices = useCallback(async () => {
    setDevicesLoading(true);
    try {
      const result = await mobileGatewayApi.listDevices();
      setDevices(result.devices ?? []);
    } catch {
      // The backend may not expose the mobile router yet; keep the old list.
    } finally {
      setDevicesLoading(false);
    }
  }, []);

  const refresh = useCallback(async () => {
    try {
      setStatus(await mobileGatewayApi.getGatewayStatus());
    } catch {
      setStatus({ running: false });
    } finally {
      setLoading(false);
    }
    void refreshDevices();
    if (isTauriRuntime()) {
      try {
        const hub = await fetchHubStatus();
        setHubConnected(hub.connected);
        if (!hub.connected) setHubStableUrl(null);
      } catch {
        setHubConnected(false);
      }
    } else {
      setHubConnected(false);
    }
  }, [refreshDevices]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Drop the Hub entry once the pairing it points at is gone: a stale entry
  // would redirect phones straight into an expired tunnel session.
  const discardPairing = useCallback(() => {
    setPairing(null);
    // Only tear down the Hub entry if this pairing actually published one.
    if (hubStableUrl) {
      setHubStableUrl(null);
      void unregisterHubMobileEntry().catch(() => {});
    }
  }, [hubStableUrl]);

  // One-second ticker drives the pairing countdown and expiry handling.
  useEffect(() => {
    if (!pairing) return;
    const tick = () => {
      const left = Math.max(
        0,
        Math.round(pairing.expires_at - Date.now() / 1000),
      );
      setRemaining(left);
      return left;
    };
    if (tick() === 0) {
      discardPairing();
      return;
    }
    const timer = window.setInterval(() => {
      if (tick() === 0) {
        window.clearInterval(timer);
        discardPairing();
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [discardPairing, pairing]);

  const publishToHub = useCallback(
    async (session: MobilePairResponse): Promise<MobilePairResponse> => {
      const registered = await registerHubMobileEntry(session.scan_url);
      setHubStableUrl(registered.stableUrl);
      const published = await mobileGatewayApi.publishPairSession(
        session.session_id,
        registered.stableUrl,
      );
      return published;
    },
    [],
  );

  const handleCreatePairing = async (values: PairFormValues) => {
    setPairingLoading(true);
    setHubStableUrl(null);
    // While the gateway is running, pairings always follow its live mode.
    const pairMode: MobileGatewayMode =
      running && (status?.mode === "lan" || status?.mode === "public")
        ? status.mode
        : mode;
    try {
      const created = await mobileGatewayApi.pair({
        mode: pairMode,
        device_name: values.deviceName.trim() || "Phone",
        ttl_seconds: values.ttlSeconds,
      });
      if (pairMode === "public" && hubConnected && !registeringRef.current) {
        registeringRef.current = true;
        try {
          const published = await publishToHub(created);
          setPairing(published);
          message.success(
            t(
              "mobileConnection.pair.hubRegistered",
              "Stable Hub entry registered for this pairing",
            ),
          );
        } catch (error) {
          // The temporary tunnel URL still works; degrade gracefully.
          setPairing(created);
          message.warning(
            t(
              "mobileConnection.pair.hubRegisterFailed",
              "Registering the stable Hub entry failed; the QR code uses the temporary tunnel URL",
            ) + `: ${String(error)}`,
          );
        } finally {
          registeringRef.current = false;
        }
      } else {
        setPairing(created);
      }
    } catch (error) {
      message.error(
        t(
          "mobileConnection.errors.pairFailed",
          "Failed to create a pairing session",
        ) + `: ${String(error)}`,
      );
    } finally {
      setPairingLoading(false);
    }
  };

  const handleStart = async () => {
    setStarting(true);
    try {
      setStatus(await mobileGatewayApi.startGateway(mode));
      message.success(
        t("mobileConnection.status.startedToast", "Mobile gateway started"),
      );
    } catch (error) {
      message.error(
        t(
          "mobileConnection.errors.startFailed",
          "Failed to start the gateway",
        ) + `: ${String(error)}`,
      );
    } finally {
      setStarting(false);
    }
  };

  const handleStop = async () => {
    setStopping(true);
    try {
      setStatus(await mobileGatewayApi.stopGateway());
      setPairing(null);
      setHubStableUrl(null);
      void unregisterHubMobileEntry().catch(() => {});
      message.success(
        t("mobileConnection.status.stoppedToast", "Mobile gateway stopped"),
      );
    } catch (error) {
      message.error(
        t("mobileConnection.errors.stopFailed", "Failed to stop the gateway") +
          `: ${String(error)}`,
      );
    } finally {
      setStopping(false);
    }
  };

  const handleRevoke = async (deviceId: string) => {
    try {
      await mobileGatewayApi.revokeDevice(deviceId);
      message.success(
        t("mobileConnection.devices.revokedToast", "Device revoked"),
      );
    } catch (error) {
      message.error(
        t(
          "mobileConnection.devices.revokeFailed",
          "Failed to revoke the device",
        ) + `: ${String(error)}`,
      );
    } finally {
      void refreshDevices();
    }
  };

  const copyText = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      message.success(t("mobileConnection.copied", "Copied"));
    } catch {
      // Clipboard may be unavailable; the user can still select the text.
    }
  };

  const deviceColumns = useMemo(
    () => [
      {
        title: t("mobileConnection.devices.name", "Device"),
        dataIndex: "name",
        key: "name",
      },
      {
        title: t("mobileConnection.devices.mode", "Mode"),
        dataIndex: "mode",
        key: "mode",
        render: (value: string) =>
          value === "public"
            ? t("mobileConnection.mode.public", "Public")
            : t("mobileConnection.mode.lan", "LAN"),
      },
      {
        title: t("mobileConnection.devices.status", "Status"),
        key: "status",
        render: (_: unknown, record: MobilePairedDevice) => (
          <DeviceStatusTag device={record} />
        ),
      },
      {
        title: t("mobileConnection.devices.createdAt", "Paired at"),
        dataIndex: "created_at",
        key: "created_at",
        render: (value: number) => formatTime(value),
      },
      {
        title: t("mobileConnection.devices.expiresAt", "Expires at"),
        dataIndex: "expires_at",
        key: "expires_at",
        render: (value: number) => formatTime(value),
      },
      {
        title: "",
        key: "actions",
        render: (_: unknown, record: MobilePairedDevice) =>
          record.revoked ? null : (
            <Popconfirm
              title={t(
                "mobileConnection.devices.revokeConfirm",
                "Revoke this device? Its sessions stop working immediately.",
              )}
              okText={t("common.confirm")}
              onConfirm={() => void handleRevoke(record.device_id)}
            >
              <Button danger size="small">
                {t("mobileConnection.devices.revoke", "Revoke")}
              </Button>
            </Popconfirm>
          ),
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [t],
  );

  const running = status?.running === true;
  const showHubStableHint =
    (running ? status?.mode === "public" : mode === "public") && !hubConnected;

  return (
    <div className={baseStyles.preferencePage}>
      <div className={baseStyles.pageTitleRow}>
        <h1 className={baseStyles.pageTitle}>
          {t("mobileConnection.title", "Mobile access")}
        </h1>
      </div>
      <p>
        {t(
          "mobileConnection.subtitle",
          "Pair a phone over the same Wi-Fi or a public tunnel: it continues the conversations of this desktop, while the backend itself stays loopback-only.",
        )}
      </p>

      {loading ? (
        <Spin />
      ) : (
        <>
          <Card
            title={t("mobileConnection.status.cardTitle", "Gateway")}
            extra={
              <Button
                icon={<RefreshCw size={14} />}
                onClick={() => void refresh()}
              >
                {t("mobileConnection.refresh", "Refresh")}
              </Button>
            }
          >
            {running ? (
              <>
                <Alert
                  type="success"
                  showIcon
                  icon={<Smartphone size={16} />}
                  message={
                    status?.mode === "public"
                      ? t(
                          "mobileConnection.status.publicRunning",
                          "Gateway is running in public mode",
                        )
                      : t(
                          "mobileConnection.status.lanRunning",
                          "Gateway is running in LAN mode",
                        )
                  }
                  description={
                    <div>
                      {status?.gateway_port != null && (
                        <div>
                          {t(
                            "mobileConnection.status.gatewayPort",
                            "Gateway port",
                          )}
                          : {status.gateway_port}
                        </div>
                      )}
                      {status?.lan_url && (
                        <div>
                          {t("mobileConnection.status.lanUrl", "LAN URL")}:{" "}
                          <Typography.Text code copyable>
                            {status.lan_url}
                          </Typography.Text>
                        </div>
                      )}
                      {status?.public_url && (
                        <div>
                          {t("mobileConnection.status.publicUrl", "Public URL")}
                          :{" "}
                          <Typography.Text code copyable>
                            {status.public_url}
                          </Typography.Text>
                        </div>
                      )}
                      {hubStableUrl && (
                        <div>
                          {t(
                            "mobileConnection.status.hubStableUrl",
                            "Hub stable entry",
                          )}
                          :{" "}
                          <Typography.Text code copyable>
                            {hubStableUrl}
                          </Typography.Text>
                        </div>
                      )}
                    </div>
                  }
                />
                <div style={{ marginTop: 12 }}>
                  <Button
                    danger
                    icon={<StopCircle size={14} />}
                    loading={stopping}
                    onClick={() => void handleStop()}
                  >
                    {t("mobileConnection.stop", "Stop gateway")}
                  </Button>
                </div>
              </>
            ) : (
              <>
                <Alert
                  type="info"
                  showIcon
                  message={t(
                    "mobileConnection.status.notRunning",
                    "The mobile gateway is not running",
                  )}
                />
                <Form
                  layout="vertical"
                  style={{ maxWidth: 480, marginTop: 16 }}
                >
                  <Form.Item
                    label={t("mobileConnection.mode.label", "Access mode")}
                  >
                    <Radio.Group
                      value={mode}
                      onChange={(event) => setMode(event.target.value)}
                    >
                      <Radio.Button value="lan">
                        {t("mobileConnection.mode.lan", "Same Wi-Fi (LAN)")}
                      </Radio.Button>
                      <Radio.Button value="public">
                        {t("mobileConnection.mode.public", "Public tunnel")}
                      </Radio.Button>
                    </Radio.Group>
                  </Form.Item>
                  <Form.Item>
                    <Button
                      type="primary"
                      loading={starting}
                      onClick={() => void handleStart()}
                    >
                      {t("mobileConnection.start", "Start gateway")}
                    </Button>
                  </Form.Item>
                </Form>
              </>
            )}
          </Card>

          {running && (
            <>
              <Divider />
              <Card
                title={t("mobileConnection.pair.cardTitle", "Pair a phone")}
              >
                <Form
                  form={pairForm}
                  layout="vertical"
                  initialValues={{
                    deviceName: "",
                    ttlSeconds: DEFAULT_PAIR_TTL,
                  }}
                  onFinish={(values) => void handleCreatePairing(values)}
                  disabled={pairingLoading || Boolean(pairing)}
                >
                  <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
                    <Form.Item
                      name="deviceName"
                      label={t(
                        "mobileConnection.pair.deviceName",
                        "Device name",
                      )}
                      style={{ minWidth: 200 }}
                    >
                      <Input
                        maxLength={64}
                        placeholder={t(
                          "mobileConnection.pair.deviceNamePlaceholder",
                          "e.g. iPhone 15",
                        )}
                      />
                    </Form.Item>
                    <Form.Item
                      name="ttlSeconds"
                      label={t(
                        "mobileConnection.pair.ttl",
                        "Valid for (seconds)",
                      )}
                      style={{ minWidth: 160 }}
                    >
                      <InputNumber
                        min={MIN_PAIR_TTL}
                        max={MAX_PAIR_TTL}
                        step={30}
                        style={{ width: "100%" }}
                      />
                    </Form.Item>
                    <Form.Item label=" " style={{ alignSelf: "flex-end" }}>
                      <Button
                        type="primary"
                        icon={<QrCode size={14} />}
                        htmlType="submit"
                        loading={pairingLoading}
                      >
                        {t("mobileConnection.pair.create", "Create pairing QR")}
                      </Button>
                    </Form.Item>
                  </div>
                </Form>

                {showHubStableHint && (
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginBottom: 12 }}
                    message={t(
                      "mobileConnection.pair.hubRequired",
                      "Public mode pairs through a temporary Cloudflare tunnel URL. Connect the enterprise Hub to advertise a stable entry that survives tunnel restarts.",
                    )}
                  />
                )}

                {pairing && (
                  <div>
                    <div
                      style={{
                        display: "flex",
                        gap: 16,
                        flexWrap: "wrap",
                        alignItems: "flex-start",
                      }}
                    >
                      {pairing.qr_image && (
                        <img
                          src={`data:image/png;base64,${pairing.qr_image}`}
                          alt={t(
                            "mobileConnection.pair.qrAlt",
                            "Pairing QR code",
                          )}
                          style={{ width: 180, height: 180 }}
                        />
                      )}
                      <div style={{ minWidth: 260 }}>
                        <p>
                          {t(
                            "mobileConnection.pair.scanHint",
                            "Scan with the phone camera, or open the link in the phone browser.",
                          )}
                        </p>
                        <p>
                          <Typography.Text
                            code
                            copyable={{ text: pairing.scan_url }}
                          >
                            {pairing.scan_url}
                          </Typography.Text>
                        </p>
                        <p>
                          {t("mobileConnection.pair.code", "Pairing code")}:{" "}
                          <Typography.Text
                            strong
                            copyable={{ text: pairing.code }}
                          >
                            {pairing.code}
                          </Typography.Text>
                        </p>
                        {pairing.pin && (
                          <p>
                            {t(
                              "mobileConnection.pair.pin",
                              "PIN (public mode)",
                            )}
                            :{" "}
                            <Typography.Text
                              strong
                              copyable={{ text: pairing.pin }}
                            >
                              {pairing.pin}
                            </Typography.Text>
                          </p>
                        )}
                        <p>
                          {t("mobileConnection.pair.expiresIn", "Expires in")}:{" "}
                          {Math.floor(remaining / 60)}:
                          {String(remaining % 60).padStart(2, "0")}
                        </p>
                        <Button
                          size="small"
                          icon={<Copy size={14} />}
                          onClick={() => void copyText(pairing.scan_url)}
                        >
                          {t("mobileConnection.pair.copyLink", "Copy link")}
                        </Button>
                      </div>
                    </div>
                    {remaining <= PAIRING_REFRESH_MARGIN_SECONDS && (
                      <Alert
                        type="warning"
                        showIcon
                        style={{ marginTop: 12 }}
                        message={t(
                          "mobileConnection.pair.expiringSoon",
                          "This pairing is about to expire; create a new one after it lapses.",
                        )}
                      />
                    )}
                  </div>
                )}
              </Card>
            </>
          )}

          <Divider />
          <Card
            title={t("mobileConnection.devices.cardTitle", "Paired devices")}
            extra={
              <Button
                icon={<RefreshCw size={14} />}
                loading={devicesLoading}
                onClick={() => void refreshDevices()}
              >
                {t("mobileConnection.refresh", "Refresh")}
              </Button>
            }
          >
            <Table
              rowKey="device_id"
              size="small"
              columns={deviceColumns}
              dataSource={devices}
              loading={devicesLoading}
              locale={{
                emptyText: t(
                  "mobileConnection.devices.empty",
                  "No phones have been paired yet",
                ),
              }}
              pagination={false}
            />
          </Card>
        </>
      )}
    </div>
  );
}
