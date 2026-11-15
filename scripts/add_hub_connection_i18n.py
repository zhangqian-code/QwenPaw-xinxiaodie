# -*- coding: utf-8 -*-
"""Inject enterprise Hub (BYOC) i18n keys into all console locales."""

import json
from pathlib import Path

LOCALES = Path(__file__).resolve().parents[1] / "console" / "src" / "locales"

TRANSLATIONS = {
    "zh": {
        "settingsCenter": {
            "pages": {"enterpriseHub": "企业 Hub"},
            "descriptions": {
                "enterpriseHub": "连接企业 Hub，统一管控席位与额度",
            },
        },
        "hubConnection": {
            "title": "企业 Hub",
            "subtitle": "连接后，本机的模型调用将经由企业 Hub 网关，并受组织席位与 Token 额度管控。",
            "serverAddress": "服务器地址",
            "serverAddressHint": "例如 https://hub.example.com 或 http://192.168.0.25:8088",
            "username": "用户名",
            "password": "密码",
            "passwordHint": "密码仅使用一次，不会保存在本设备上。",
            "connect": "连接",
            "connecting": "连接中…",
            "connectedAs": "已连接：{{user}}",
            "connectedToast": "已连接企业 Hub",
            "disconnect": "断开连接",
            "disconnectedToast": "已断开企业 Hub",
            "refresh": "刷新",
            "restartNotice": "模型配置将在后端重启后生效。",
            "restartFailed": "后端重启失败",
            "notConnected": "未连接企业 Hub",
            "rotationNotice": "每次连接都会轮换本设备的凭证；此前签发的凭证会立即失效。",
            "desktopOnly": "企业 Hub 连接仅在桌面客户端中可用。",
            "usageUnavailable": "额度信息暂时不可用。",
            "usage": {
                "limit": "本月 Token 额度",
                "used": "已使用",
                "reserved": "进行中请求占用",
                "remaining": "剩余",
                "requests": "本期请求数",
                "timezone": "统计时区",
                "unlimited": "不限",
                "orgBlocked": "组织额度已用尽，模型请求将被拒绝。",
            },
            "errors": {
                "invalidUrl": "服务器地址无效",
                "unreachable": "无法连接服务器，请检查地址与网络",
                "invalidCredentials": "用户名或密码错误",
                "byocDisabled": "服务器未启用桌面客户端接入，请联系管理员",
                "serverError": "服务器错误",
                "unknown": "连接失败",
            },
        },
    },
    "en": {
        "settingsCenter": {
            "pages": {"enterpriseHub": "Enterprise Hub"},
            "descriptions": {
                "enterpriseHub": "Connect to an enterprise Hub for seats and token budgets",
            },
        },
        "hubConnection": {
            "title": "Enterprise Hub",
            "subtitle": "Once connected, model calls from this device are routed through the Hub gateway and governed by your organization's seat and token budget.",
            "serverAddress": "Server address",
            "serverAddressHint": "For example https://hub.example.com or http://192.168.0.25:8088",
            "username": "Username",
            "password": "Password",
            "passwordHint": "The password is used once and never stored on this device.",
            "connect": "Connect",
            "connecting": "Connecting…",
            "connectedAs": "Connected as {{user}}",
            "connectedToast": "Connected to the enterprise Hub",
            "disconnect": "Disconnect",
            "disconnectedToast": "Disconnected from the Hub",
            "refresh": "Refresh",
            "restartNotice": "The model configuration applies after the backend restarts.",
            "restartFailed": "Backend restart failed",
            "notConnected": "Not connected to the enterprise Hub",
            "rotationNotice": "Each connection rotates this device's credential; previously issued credentials stop working immediately.",
            "desktopOnly": "The enterprise Hub connection is only available in the desktop app.",
            "usageUnavailable": "Usage is temporarily unavailable.",
            "usage": {
                "limit": "Monthly token budget",
                "used": "Used",
                "reserved": "Reserved by active requests",
                "remaining": "Remaining",
                "requests": "Requests this period",
                "timezone": "Accounting timezone",
                "unlimited": "Unlimited",
                "orgBlocked": "The organization budget is exhausted; model requests are rejected.",
            },
            "errors": {
                "invalidUrl": "Invalid server address",
                "unreachable": "Cannot reach the server; check the address and your network",
                "invalidCredentials": "Incorrect username or password",
                "byocDisabled": "Desktop client access is not enabled on this server; contact your administrator",
                "serverError": "Server error",
                "unknown": "Connection failed",
            },
        },
    },
    "ja": {
        "settingsCenter": {
            "pages": {"enterpriseHub": "エンタープライズ Hub"},
            "descriptions": {
                "enterpriseHub": "エンタープライズ Hub に接続して席とトークン枠を管理",
            },
        },
        "hubConnection": {
            "title": "エンタープライズ Hub",
            "subtitle": "接続すると、この端末のモデル呼び出しは Hub ゲートウェイ経由となり、組織の席とトークン枠の管理対象になります。",
            "serverAddress": "サーバーアドレス",
            "serverAddressHint": "例：https://hub.example.com または http://192.168.0.25:8088",
            "username": "ユーザー名",
            "password": "パスワード",
            "passwordHint": "パスワードは一度だけ使用され、端末には保存されません。",
            "connect": "接続",
            "connecting": "接続中…",
            "connectedAs": "接続済み：{{user}}",
            "connectedToast": "エンタープライズ Hub に接続しました",
            "disconnect": "切断",
            "disconnectedToast": "Hub から切断しました",
            "refresh": "更新",
            "restartNotice": "モデル構成はバックエンドの再起動後に適用されます。",
            "restartFailed": "バックエンドの再起動に失敗しました",
            "notConnected": "エンタープライズ Hub に未接続",
            "rotationNotice": "接続のたびにこの端末の資格情報は更新され、以前の資格情報は直ちに無効化されます。",
            "desktopOnly": "エンタープライズ Hub 接続はデスクトップアプリでのみ利用できます。",
            "usageUnavailable": "使用量情報は一時的に利用できません。",
            "usage": {
                "limit": "月間トークン枠",
                "used": "使用済み",
                "reserved": "実行中リクエストの予約",
                "remaining": "残量",
                "requests": "期間内リクエスト数",
                "timezone": "集計タイムゾーン",
                "unlimited": "無制限",
                "orgBlocked": "組織の枠を使い切ったため、モデルリクエストは拒否されます。",
            },
            "errors": {
                "invalidUrl": "サーバーアドレスが無効です",
                "unreachable": "サーバーに接続できません。アドレスとネットワークを確認してください",
                "invalidCredentials": "ユーザー名またはパスワードが正しくありません",
                "byocDisabled": "このサーバーではデスクトップクライアント接続が有効化されていません。管理者に連絡してください",
                "serverError": "サーバーエラー",
                "unknown": "接続に失敗しました",
            },
        },
    },
    "ru": {
        "settingsCenter": {
            "pages": {"enterpriseHub": "Корпоративный Hub"},
            "descriptions": {
                "enterpriseHub": "Подключение к корпоративному Hub: места и лимиты токенов",
            },
        },
        "hubConnection": {
            "title": "Корпоративный Hub",
            "subtitle": "После подключения вызовы моделей с этого устройства идут через шлюз Hub и регулируются местами и лимитами токенов организации.",
            "serverAddress": "Адрес сервера",
            "serverAddressHint": "Например https://hub.example.com или http://192.168.0.25:8088",
            "username": "Имя пользователя",
            "password": "Пароль",
            "passwordHint": "Пароль используется один раз и не сохраняется на устройстве.",
            "connect": "Подключить",
            "connecting": "Подключение…",
            "connectedAs": "Подключено: {{user}}",
            "connectedToast": "Подключено к корпоративному Hub",
            "disconnect": "Отключить",
            "disconnectedToast": "Отключено от Hub",
            "refresh": "Обновить",
            "restartNotice": "Конфигурация моделей применится после перезапуска бэкенда.",
            "restartFailed": "Не удалось перезапустить бэкенд",
            "notConnected": "Нет подключения к корпоративному Hub",
            "rotationNotice": "При каждом подключении учётные данные устройства обновляются; ранее выданные немедленно аннулируются.",
            "desktopOnly": "Подключение к корпоративному Hub доступно только в настольном приложении.",
            "usageUnavailable": "Сведения о использовании временно недоступны.",
            "usage": {
                "limit": "Месячный лимит токенов",
                "used": "Использовано",
                "reserved": "Зарезервировано активными запросами",
                "remaining": "Остаток",
                "requests": "Запросов за период",
                "timezone": "Часовой пояс учёта",
                "unlimited": "Без лимита",
                "orgBlocked": "Лимит организации исчерпан; запросы к моделям отклоняются.",
            },
            "errors": {
                "invalidUrl": "Неверный адрес сервера",
                "unreachable": "Сервер недоступен; проверьте адрес и сеть",
                "invalidCredentials": "Неверное имя пользователя или пароль",
                "byocDisabled": "Подключение настольных клиентов не включено на сервере; обратитесь к администратору",
                "serverError": "Ошибка сервера",
                "unknown": "Не удалось подключиться",
            },
        },
    },
    "pt-BR": {
        "settingsCenter": {
            "pages": {"enterpriseHub": "Hub Corporativo"},
            "descriptions": {
                "enterpriseHub": "Conecte-se a um Hub corporativo para assentos e cotas de tokens",
            },
        },
        "hubConnection": {
            "title": "Hub Corporativo",
            "subtitle": "Após a conexão, as chamadas de modelo deste dispositivo passam pelo gateway do Hub e seguem as cotas de assentos e tokens da organização.",
            "serverAddress": "Endereço do servidor",
            "serverAddressHint": "Por exemplo https://hub.example.com ou http://192.168.0.25:8088",
            "username": "Usuário",
            "password": "Senha",
            "passwordHint": "A senha é usada uma única vez e nunca é armazenada neste dispositivo.",
            "connect": "Conectar",
            "connecting": "Conectando…",
            "connectedAs": "Conectado como {{user}}",
            "connectedToast": "Conectado ao Hub corporativo",
            "disconnect": "Desconectar",
            "disconnectedToast": "Desconectado do Hub",
            "refresh": "Atualizar",
            "restartNotice": "A configuração de modelos é aplicada após a reinicialização do backend.",
            "restartFailed": "Falha ao reiniciar o backend",
            "notConnected": "Não conectado ao Hub corporativo",
            "rotationNotice": "Cada conexão renova a credencial deste dispositivo; credenciais anteriores deixam de funcionar imediatamente.",
            "desktopOnly": "A conexão com o Hub corporativo está disponível apenas no aplicativo desktop.",
            "usageUnavailable": "As informações de uso estão temporariamente indisponíveis.",
            "usage": {
                "limit": "Cota mensal de tokens",
                "used": "Usado",
                "reserved": "Reservado por requisições ativas",
                "remaining": "Restante",
                "requests": "Requisições no período",
                "timezone": "Fuso horário de contabilidade",
                "unlimited": "Ilimitado",
                "orgBlocked": "A cota da organização acabou; requisições de modelo serão rejeitadas.",
            },
            "errors": {
                "invalidUrl": "Endereço do servidor inválido",
                "unreachable": "Não foi possível conectar ao servidor; verifique o endereço e a rede",
                "invalidCredentials": "Usuário ou senha incorretos",
                "byocDisabled": "O acesso de cliente desktop não está habilitado neste servidor; contate o administrador",
                "serverError": "Erro do servidor",
                "unknown": "Falha na conexão",
            },
        },
    },
    "vi": {
        "settingsCenter": {
            "pages": {"enterpriseHub": "Hub doanh nghiệp"},
            "descriptions": {
                "enterpriseHub": "Kết nối Hub doanh nghiệp để quản lý ghế và hạn mức token",
            },
        },
        "hubConnection": {
            "title": "Hub doanh nghiệp",
            "subtitle": "Sau khi kết nối, các lệnh gọi mô hình từ thiết bị này đi qua cổng Hub và chịu quản lý của ghế cùng hạn mức token của tổ chức.",
            "serverAddress": "Địa chỉ máy chủ",
            "serverAddressHint": "Ví dụ https://hub.example.com hoặc http://192.168.0.25:8088",
            "username": "Tên đăng nhập",
            "password": "Mật khẩu",
            "passwordHint": "Mật khẩu chỉ dùng một lần và không được lưu trên thiết bị này.",
            "connect": "Kết nối",
            "connecting": "Đang kết nối…",
            "connectedAs": "Đã kết nối: {{user}}",
            "connectedToast": "Đã kết nối với Hub doanh nghiệp",
            "disconnect": "Ngắt kết nối",
            "disconnectedToast": "Đã ngắt kết nối khỏi Hub",
            "refresh": "Làm mới",
            "restartNotice": "Cấu hình mô hình có hiệu lực sau khi backend khởi động lại.",
            "restartFailed": "Khởi động lại backend thất bại",
            "notConnected": "Chưa kết nối Hub doanh nghiệp",
            "rotationNotice": "Mỗi lần kết nối sẽ thay mới chứng chỉ của thiết bị này; chứng chỉ cũ lập tức hết hiệu lực.",
            "desktopOnly": "Kết nối Hub doanh nghiệp chỉ khả dụng trong ứng dụng desktop.",
            "usageUnavailable": "Thông tin sử dụng tạm thời không khả dụng.",
            "usage": {
                "limit": "Hạn mức token hàng tháng",
                "used": "Đã dùng",
                "reserved": "Đặt trước bởi yêu cầu đang chạy",
                "remaining": "Còn lại",
                "requests": "Số yêu cầu trong kỳ",
                "timezone": "Múi giờ thống kê",
                "unlimited": "Không giới hạn",
                "orgBlocked": "Hạn mức của tổ chức đã hết; yêu cầu mô hình sẽ bị từ chối.",
            },
            "errors": {
                "invalidUrl": "Địa chỉ máy chủ không hợp lệ",
                "unreachable": "Không thể kết nối máy chủ; kiểm tra địa chỉ và mạng",
                "invalidCredentials": "Tên đăng nhập hoặc mật khẩu không đúng",
                "byocDisabled": "Máy chủ này chưa bật truy cập client desktop; hãy liên hệ quản trị viên",
                "serverError": "Lỗi máy chủ",
                "unknown": "Kết nối thất bại",
            },
        },
    },
    "id": {
        "settingsCenter": {
            "pages": {"enterpriseHub": "Hub Perusahaan"},
            "descriptions": {
                "enterpriseHub": "Hubungkan ke Hub perusahaan untuk kursi dan kuota token",
            },
        },
        "hubConnection": {
            "title": "Hub Perusahaan",
            "subtitle": "Setelah terhubung, panggilan model dari perangkat ini melewati gateway Hub dan mengikuti kuota kursi serta token organisasi.",
            "serverAddress": "Alamat server",
            "serverAddressHint": "Contoh https://hub.example.com atau http://192.168.0.25:8088",
            "username": "Nama pengguna",
            "password": "Kata sandi",
            "passwordHint": "Kata sandi hanya dipakai sekali dan tidak pernah disimpan di perangkat ini.",
            "connect": "Hubungkan",
            "connecting": "Menghubungkan…",
            "connectedAs": "Terhubung sebagai {{user}}",
            "connectedToast": "Terhubung ke Hub perusahaan",
            "disconnect": "Putuskan",
            "disconnectedToast": "Terputus dari Hub",
            "refresh": "Segarkan",
            "restartNotice": "Konfigurasi model diterapkan setelah backend dimulai ulang.",
            "restartFailed": "Gagal memulai ulang backend",
            "notConnected": "Belum terhubung ke Hub perusahaan",
            "rotationNotice": "Setiap koneksi memperbarui kredensial perangkat ini; kredensial lama langsung tidak berlaku.",
            "desktopOnly": "Koneksi Hub perusahaan hanya tersedia di aplikasi desktop.",
            "usageUnavailable": "Informasi penggunaan sementara tidak tersedia.",
            "usage": {
                "limit": "Kuota token bulanan",
                "used": "Terpakai",
                "reserved": "Dicadangkan permintaan aktif",
                "remaining": "Tersisa",
                "requests": "Permintaan periode ini",
                "timezone": "Zona waktu pencatatan",
                "unlimited": "Tanpa batas",
                "orgBlocked": "Kuota organisasi telah habis; permintaan model akan ditolak.",
            },
            "errors": {
                "invalidUrl": "Alamat server tidak valid",
                "unreachable": "Tidak dapat menjangkau server; periksa alamat dan jaringan",
                "invalidCredentials": "Nama pengguna atau kata sandi salah",
                "byocDisabled": "Akses klien desktop tidak diaktifkan di server ini; hubungi administrator",
                "serverError": "Kesalahan server",
                "unknown": "Koneksi gagal",
            },
        },
    },
}


def merge(target: dict, addition: dict) -> None:
    for key, value in addition.items():
        if (
            key in target
            and isinstance(target[key], dict)
            and isinstance(value, dict)
        ):
            merge(target[key], value)
        else:
            target[key] = value


for language, addition in TRANSLATIONS.items():
    path = LOCALES / f"{language}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    merge(data, addition)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"updated {path.name}")

# Validate every locale still parses and carries the new keys.
for language in TRANSLATIONS:
    path = LOCALES / f"{language}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["hubConnection"]["title"], language
    assert data["settingsCenter"]["pages"]["enterpriseHub"], language
print("all locales valid")
