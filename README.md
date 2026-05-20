# 🛡️ PulseGuard — Network Heartbeat Monitor

Sistem monitoring jaringan berbasis UDP Heartbeat + TCP Verification + Telegram Alert.

---

## 📁 Struktur File

```
pulseguard/
├── server.py        → Dijalankan di server/VPS (monitor utama)
├── agent.py         → Dijalankan di setiap laptop yang dipantau
├── test_local.py    → Test semua fitur di satu mesin (tanpa perlu banyak laptop)
├── config.json      → Konfigurasi terpusat (opsional, lihat bagian lanjutan)
└── README.md        → Panduan ini
```

---

## 🚀 Quick Start

### 1. Install Dependensi

```bash
pip install requests
```

> Python 3.7+ diperlukan. Semua library lain sudah built-in.

---

### 2. Setup Telegram Bot

1. Buka Telegram, cari **@BotFather**
2. Ketik `/newbot` → ikuti instruksi → dapatkan **Bot Token**
3. Mulai chat dengan bot kamu, lalu buka URL ini di browser:
   ```
   https://api.telegram.org/bot<TOKEN>/getUpdates
   ```
4. Kirim pesan apapun ke bot kamu, lalu refresh URL di atas
5. Temukan nilai `"chat"."id"` di response JSON — itu **Chat ID** kamu

---

### 3. Konfigurasi Server

Edit `server.py`, ubah bagian CONFIG:

```python
CONFIG = {
    "UDP_LISTEN_PORT": 50051,
    "TCP_CHECK_PORT": 50052,
    "HEARTBEAT_TIMEOUT_SEC": 5,
    "TELEGRAM_BOT_TOKEN": "123456:ABCdef...",   # ← ganti ini
    "TELEGRAM_CHAT_ID": "987654321",             # ← ganti ini
    ...
}
```

### 4. Konfigurasi Agent

Edit `agent.py`, ubah bagian CONFIG:

```python
CONFIG = {
    "SERVER_HOST": "192.168.1.10",   # ← IP server kamu
    "SERVER_UDP_PORT": 50051,
    "DEVICE_NAME": "DEV-LAPTOP-01",  # ← nama laptop ini
    "HEARTBEAT_INTERVAL_SEC": 2,
    "TCP_LISTEN_PORT": 50052,
}
```

---

## ▶️ Cara Menjalankan

### Di Server / VPS:
```bash
python server.py
```

### Di Setiap Laptop yang Dipantau:
```bash
python agent.py
```

### Test Lokal (satu mesin, tanpa Telegram):
```bash
python test_local.py
```
> Tunggu ~15 detik untuk melihat seluruh flow emergency bekerja.

---

## 🔄 Alur Kerja Sistem

```
AGENT (laptop)                     SERVER
   │                                  │
   │── UDP "IM_ALIVE" ──────────────▶ │  Heartbeat diterima ✅
   │── UDP "IM_ALIVE" ──────────────▶ │  Heartbeat diterima ✅
   │                                  │
   │   [laptop mati / internet putus] │
   │                                  │
   │   (tidak ada paket)              │ ⏱️ Timeout 5 detik...
   │                                  │ ⚠️ Heartbeat hilang!
   │                                  │
   │              TCP connect ◀─────  │ 🔌 Verifikasi TCP...
   │              [gagal/timeout]     │
   │                                  │
   │                                  │ 🚨 EMERGENCY!
   │                                  │ 📲 Kirim Telegram Alert
   │                                  │
   │── UDP "IM_ALIVE" ──────────────▶ │  (jika pulih kembali)
   │                                  │ 💚 Recovery! Kirim notifikasi pulih
```

---

## ⚙️ Konfigurasi Lanjutan

| Parameter | Default | Keterangan |
|-----------|---------|------------|
| `HEARTBEAT_TIMEOUT_SEC` | 5 | Detik tanpa paket sebelum dianggap hilang |
| `TCP_CONNECT_TIMEOUT_SEC` | 4 | Timeout percobaan koneksi TCP |
| `HEARTBEAT_INTERVAL_SEC` | 2 | Interval agent kirim paket (di agent.py) |
| `CHECK_INTERVAL_SEC` | 1 | Seberapa sering watchdog memeriksa |

---

## 🔥 Firewall / Port

Pastikan port berikut terbuka:

| Port | Protokol | Arah | Keterangan |
|------|----------|------|------------|
| 50051 | UDP | Agent → Server | Heartbeat IM_ALIVE |
| 50052 | TCP | Server → Agent | Verifikasi TCP |

Contoh UFW (Ubuntu server):
```bash
sudo ufw allow 50051/udp
```

Contoh Windows Firewall (di laptop/agent):
```powershell
netsh advfirewall firewall add rule name="PulseGuard TCP" protocol=TCP dir=in localport=50052 action=allow
```

---

## 🛠️ Troubleshooting

**Server tidak menerima paket UDP?**
- Cek firewall server: pastikan port 50051 UDP terbuka
- Pastikan `SERVER_HOST` di agent.py sudah benar (IP server, bukan localhost)

**TCP verification selalu gagal meski laptop hidup?**
- Pastikan agent.py sedang berjalan di laptop tersebut
- Cek firewall laptop: port 50052 TCP harus terbuka untuk incoming

**Telegram alert tidak masuk?**
- Pastikan bot token dan chat ID benar
- Pastikan kamu sudah pernah `/start` chat dengan bot
- Cek koneksi internet server

---

## 📋 Contoh Output Server

```
[14:32:01.001] INFO: 📡 NET: Listening on UDP port 50051
[14:32:03.112] DEBUG: 💓 UDP: Received IM_ALIVE from 192.168.1.104 (DEV-LAPTOP-01)
[14:32:03.204] DEBUG: 💓 UDP: Received IM_ALIVE from 192.168.1.112 (QA-MACHINE-04)
[14:32:06.000] WARNING: ⚠️ Missed heartbeat: EXEC-LAPTOP-02 — 5.1s ago
[14:32:06.005] INFO: 🔌 Initiating TCP check for 192.168.1.155:50052...
[14:32:06.502] INFO: ✅ TCP: Check OK. Node 192.168.1.155 reachable. Suppressing alert.
```

---

## 📜 Lisensi

MIT — Bebas digunakan dan dimodifikasi.
