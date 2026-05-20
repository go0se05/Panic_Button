#!/usr/bin/env python3
"""
PulseGuard Server - Network Heartbeat Monitor
============================================
Mendengarkan paket UDP IM_ALIVE dari agent,
melakukan verifikasi TCP jika heartbeat hilang,
dan mengirim alert via Telegram Bot.

Jalankan: python server.py
"""

import socket
import threading
import time
import requests
import logging
import json
import os
from datetime import datetime
from collections import defaultdict

# ─────────────────────────────────────────────
#  KONFIGURASI — Sesuaikan di sini
# ─────────────────────────────────────────────
CONFIG = {
    # Jaringan
    "UDP_LISTEN_HOST": "0.0.0.0",
    "UDP_LISTEN_PORT": 50051,
    "TCP_CHECK_PORT": 50052,       # Port yang didengarkan agent untuk verifikasi TCP

    # Threshold
    "HEARTBEAT_TIMEOUT_SEC": 5,    # Anggap hilang jika tidak ada paket selama N detik
    "TCP_CONNECT_TIMEOUT_SEC": 4,  # Timeout untuk percobaan koneksi TCP
    "CHECK_INTERVAL_SEC": 1,       # Seberapa sering server memeriksa status agent

    # Telegram
    "TELEGRAM_BOT_TOKEN": "8936605342:AAEzFyVNwFtKcgU6aJAYh6YwnHp9m-GhMPc",   # Ganti dengan token bot kamu
    "TELEGRAM_CHAT_ID": "5512704221",        # Ganti dengan chat ID kamu

    # Logging
    "LOG_FILE": "pulseguard_server.log",
    "LOG_LEVEL": logging.DEBUG,
}

# ─────────────────────────────────────────────
#  SETUP LOGGING
# ─────────────────────────────────────────────
logging.basicConfig(
    level=CONFIG["LOG_LEVEL"],
    format="[%(asctime)s.%(msecs)03d] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(CONFIG["LOG_FILE"], encoding="utf-8"),
    ],
)
log = logging.getLogger("PulseGuard")

# ─────────────────────────────────────────────
#  STATE GLOBAL
# ─────────────────────────────────────────────
# { "192.168.1.104": {"name": "DEV-LAPTOP-01", "last_seen": 1700000000.0, "status": "online"} }
agents: dict = {}
agents_lock = threading.Lock()

# Status yang sudah dikirim alertnya, agar tidak spam
alerted_agents: set = set()
alerted_lock = threading.Lock()


# ─────────────────────────────────────────────
#  TELEGRAM ALERT
# ─────────────────────────────────────────────
def send_telegram_alert(message: str) -> bool:
    """Kirim pesan ke Telegram. Return True jika berhasil."""
    token = CONFIG["TELEGRAM_BOT_TOKEN"]
    chat_id = CONFIG["TELEGRAM_CHAT_ID"]

    if token == "YOUR_BOT_TOKEN_HERE" or chat_id == "YOUR_CHAT_ID_HERE":
        log.warning("⚠️  Token/Chat ID Telegram belum diatur! Alert hanya ditampilkan di konsol.")
        log.warning(f"📢 ALERT MESSAGE: {message}")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML",
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        log.info(f"✅ Telegram alert terkirim ke chat_id={chat_id}")
        return True
    except requests.RequestException as e:
        log.error(f"❌ Gagal kirim Telegram alert: {e}")
        return False


# ─────────────────────────────────────────────
#  TCP VERIFICATION
# ─────────────────────────────────────────────
def verify_via_tcp(ip: str, port: int, timeout: float) -> bool:
    """
    Coba koneksi TCP ke ip:port.
    Return True jika berhasil (node masih hidup), False jika gagal.
    """
    log.info(f"🔌 SYS: Initiating TCP check for {ip}:{port}...")
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            log.info(f"✅ TCP: Check OK. Node {ip} is reachable. Suppressing alert.")
            return True
    except (socket.timeout, ConnectionRefusedError, OSError) as e:
        log.warning(f"❌ TCP: Connection to {ip}:{port} failed — {e}")
        return False


# ─────────────────────────────────────────────
#  WATCHDOG THREAD
# ─────────────────────────────────────────────
def watchdog_loop():
    """
    Loop yang memeriksa setiap agent secara berkala.
    Jika heartbeat hilang → verifikasi TCP → kirim alert jika perlu.
    """
    log.info("👁️  Watchdog thread started.")
    while True:
        time.sleep(CONFIG["CHECK_INTERVAL_SEC"])
        now = time.time()

        with agents_lock:
            snapshot = dict(agents)

        for ip, info in snapshot.items():
            elapsed = now - info["last_seen"]
            name = info.get("name", ip)

            if elapsed > CONFIG["HEARTBEAT_TIMEOUT_SEC"]:
                # Heartbeat hilang
                with agents_lock:
                    agents[ip]["status"] = "warning"

                log.warning(
                    f"⚠️  WARN: Missed heartbeat from {ip} ({name}) — "
                    f"last seen {elapsed:.1f}s ago"
                )

                # Cek apakah sudah dikirim alert
                with alerted_lock:
                    already_alerted = ip in alerted_agents

                if not already_alerted:
                    # Step 1: Verifikasi TCP
                    tcp_ok = verify_via_tcp(ip, CONFIG["TCP_CHECK_PORT"], CONFIG["TCP_CONNECT_TIMEOUT_SEC"])

                    if tcp_ok:
                        # Node masih hidup via TCP, mungkin hanya UDP yang bermasalah
                        with agents_lock:
                            agents[ip]["status"] = "tcp_only"
                        log.info(f"ℹ️  {ip} ({name}) hanya bisa dijangkau via TCP. Monitoring lanjut...")
                    else:
                        # Node benar-benar tidak bisa dihubungi → EMERGENCY
                        with agents_lock:
                            agents[ip]["status"] = "emergency"

                        timestamp = datetime.now().strftime("%H:%M:%S pada %d/%m/%Y")
                        alert_msg = (
                            f"🚨 <b>PULSEGUARD EMERGENCY ALERT</b> 🚨\n\n"
                            f"⛔ Node terputus dari jaringan secara tidak wajar!\n\n"
                            f"🖥️  <b>Node:</b> {name}\n"
                            f"🌐 <b>IP:</b> {ip}\n"
                            f"⏰ <b>Waktu:</b> {timestamp}\n"
                            f"📊 <b>Last seen:</b> {elapsed:.1f} detik yang lalu\n\n"
                            f"UDP & TCP verification sama-sama GAGAL.\n"
                            f"Segera periksa perangkat!"
                        )
                        log.critical(
                            f"🚨 EMERGENCY: Node {ip} ({name}) tidak dapat dihubungi "
                            f"via UDP maupun TCP! Mengirim alert..."
                        )
                        send_telegram_alert(alert_msg)

                        with alerted_lock:
                            alerted_agents.add(ip)
            else:
                # Heartbeat normal — reset jika sebelumnya emergency
                with agents_lock:
                    if agents[ip]["status"] != "online":
                        log.info(f"💚 Node {ip} ({name}) kembali online.")
                    agents[ip]["status"] = "online"

                with alerted_lock:
                    if ip in alerted_agents:
                        alerted_agents.discard(ip)
                        recovery_msg = (
                            f"✅ <b>PULSEGUARD RECOVERY</b>\n\n"
                            f"💚 Node kembali online!\n\n"
                            f"🖥️  <b>Node:</b> {name}\n"
                            f"🌐 <b>IP:</b> {ip}\n"
                            f"⏰ <b>Waktu pulih:</b> {datetime.now().strftime('%H:%M:%S pada %d/%m/%Y')}"
                        )
                        send_telegram_alert(recovery_msg)


# ─────────────────────────────────────────────
#  UDP LISTENER THREAD
# ─────────────────────────────────────────────
def udp_listener():
    """
    Mendengarkan paket UDP IM_ALIVE dari semua agent.
    Format paket: "IM_ALIVE|<DEVICE_NAME>"
    """
    host = CONFIG["UDP_LISTEN_HOST"]
    port = CONFIG["UDP_LISTEN_PORT"]

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        log.info(f"📡 NET: Listening on UDP port {port}")

        while True:
            try:
                data, addr = sock.recvfrom(1024)
                ip = addr[0]
                payload = data.decode("utf-8", errors="replace").strip()

                # Parse payload: "IM_ALIVE|DeviceName"
                if payload.startswith("IM_ALIVE"):
                    parts = payload.split("|", 1)
                    device_name = parts[1] if len(parts) > 1 else ip

                    with agents_lock:
                        is_new = ip not in agents
                        agents[ip] = {
                            "name": device_name,
                            "last_seen": time.time(),
                            "status": "online",
                        }

                    if is_new:
                        log.info(f"🆕 New agent registered: {ip} ({device_name})")
                    else:
                        log.debug(f"💓 UDP: Received IM_ALIVE from {ip} ({device_name})")

            except Exception as e:
                log.error(f"UDP listener error: {e}")


# ─────────────────────────────────────────────
#  STATUS PRINTER (opsional, untuk debug)
# ─────────────────────────────────────────────
def status_printer():
    """Cetak status semua agent setiap 10 detik."""
    while True:
        time.sleep(10)
        with agents_lock:
            if not agents:
                log.info("📊 Status: No agents registered yet.")
                continue
            log.info("─" * 50)
            log.info(f"📊 Agent Status Report ({datetime.now().strftime('%H:%M:%S')})")
            for ip, info in agents.items():
                elapsed = time.time() - info["last_seen"]
                status_icon = {"online": "💚", "warning": "⚠️", "emergency": "🚨", "tcp_only": "🔵"}.get(
                    info["status"], "❓"
                )
                log.info(
                    f"  {status_icon} {info['name']:20s} | {ip:15s} | "
                    f"Last: {elapsed:.1f}s | Status: {info['status']}"
                )
            log.info("─" * 50)


# ─────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────
def main():
    log.info("=" * 60)
    log.info("  🛡️  PulseGuard Server v1.0 — Network Heartbeat Monitor")
    log.info("=" * 60)
    log.info(f"  UDP Port    : {CONFIG['UDP_LISTEN_PORT']}")
    log.info(f"  TCP Port    : {CONFIG['TCP_CHECK_PORT']}")
    log.info(f"  Timeout     : {CONFIG['HEARTBEAT_TIMEOUT_SEC']}s")
    log.info(f"  Log File    : {CONFIG['LOG_FILE']}")
    log.info("=" * 60)

    # Thread 1: UDP Listener
    t_udp = threading.Thread(target=udp_listener, daemon=True, name="UDP-Listener")
    t_udp.start()

    # Thread 2: Watchdog
    t_watchdog = threading.Thread(target=watchdog_loop, daemon=True, name="Watchdog")
    t_watchdog.start()

    # Thread 3: Status Printer
    t_status = threading.Thread(target=status_printer, daemon=True, name="Status-Printer")
    t_status.start()

    log.info("✅ All threads started. Server running. Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log.info("\n🛑 Server dihentikan oleh user.")


if __name__ == "__main__":
    main()
