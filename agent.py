#!/usr/bin/env python3
"""
PulseGuard Agent - Heartbeat Sender
=====================================
Berjalan di laptop/node yang ingin dipantau.
Mengirim paket UDP IM_ALIVE ke server setiap N detik,
dan membuka port TCP untuk verifikasi dari server.

Jalankan: python agent.py
"""

import socket
import threading
import time
import logging
import platform
import os

# ─────────────────────────────────────────────
#  KONFIGURASI — Sesuaikan di sini
# ─────────────────────────────────────────────
CONFIG = {
    # Server target
    "SERVER_HOST": "192.168.1.2",   # Ganti dengan IP server PulseGuard kamu
    "SERVER_UDP_PORT": 50051,

    # Identitas agent ini
    "DEVICE_NAME": platform.node(),  # Otomatis pakai hostname, atau ganti manual: "DEV-LAPTOP-01"

    # Heartbeat
    "HEARTBEAT_INTERVAL_SEC": 2,    # Kirim paket setiap N detik

    # TCP Verification listener
    "TCP_LISTEN_PORT": 50052,        # Port yang dibuka untuk verifikasi TCP dari server

    # Logging
    "LOG_FILE": "pulseguard_agent.log",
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
log = logging.getLogger("PulseGuard-Agent")


# ─────────────────────────────────────────────
#  UDP HEARTBEAT SENDER
# ─────────────────────────────────────────────
def heartbeat_sender():
    """
    Kirim paket UDP IM_ALIVE ke server secara periodik.
    Format: "IM_ALIVE|<DEVICE_NAME>"
    """
    server = CONFIG["SERVER_HOST"]
    port = CONFIG["SERVER_UDP_PORT"]
    interval = CONFIG["HEARTBEAT_INTERVAL_SEC"]
    device_name = CONFIG["DEVICE_NAME"]
    payload = f"IM_ALIVE|{device_name}".encode("utf-8")

    log.info(f"💓 Heartbeat sender started → {server}:{port} every {interval}s")
    log.info(f"🖥️  Device name: {device_name}")

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        while True:
            try:
                sock.sendto(payload, (server, port))
                log.debug(f"📤 UDP: Sent IM_ALIVE to {server}:{port}")
            except OSError as e:
                log.error(f"❌ Failed to send UDP heartbeat: {e}")
            time.sleep(interval)


# ─────────────────────────────────────────────
#  TCP VERIFICATION LISTENER
# ─────────────────────────────────────────────
def tcp_verification_listener():
    """
    Buka server TCP kecil untuk merespons verifikasi dari PulseGuard server.
    Server hanya perlu berhasil connect — tidak perlu kirim data apapun.
    """
    port = CONFIG["TCP_LISTEN_PORT"]

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_sock:
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock.bind(("0.0.0.0", port))
        server_sock.listen(5)
        log.info(f"🔌 TCP verification listener started on port {port}")

        while True:
            try:
                conn, addr = server_sock.accept()
                with conn:
                    log.info(f"🔌 TCP: Verification connection accepted from {addr[0]}")
                    # Kirim ACK singkat dan tutup — koneksi yang berhasil sudah cukup
                    conn.sendall(b"PULSEGUARD_ACK")
            except Exception as e:
                log.error(f"TCP listener error: {e}")


# ─────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────
def main():
    log.info("=" * 60)
    log.info("  💻 PulseGuard Agent v1.0")
    log.info("=" * 60)
    log.info(f"  Device Name  : {CONFIG['DEVICE_NAME']}")
    log.info(f"  Server       : {CONFIG['SERVER_HOST']}:{CONFIG['SERVER_UDP_PORT']}")
    log.info(f"  Interval     : {CONFIG['HEARTBEAT_INTERVAL_SEC']}s")
    log.info(f"  TCP Port     : {CONFIG['TCP_LISTEN_PORT']}")
    log.info("=" * 60)

    # Thread 1: UDP Heartbeat Sender
    t_hb = threading.Thread(target=heartbeat_sender, daemon=True, name="Heartbeat-Sender")
    t_hb.start()

    # Thread 2: TCP Verification Listener
    t_tcp = threading.Thread(target=tcp_verification_listener, daemon=True, name="TCP-Listener")
    t_tcp.start()

    log.info("✅ Agent running. Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log.info("\n🛑 Agent dihentikan oleh user.")


if __name__ == "__main__":
    main()
