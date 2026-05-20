#!/usr/bin/env python3
"""
PulseGuard Test Suite — Jalankan di satu mesin untuk simulasi lokal
===================================================================
Script ini menjalankan server + beberapa agent simulasi dalam satu mesin
sehingga kamu bisa melihat seluruh flow bekerja tanpa perlu banyak laptop.

Skenario:
  - Agent A (LAPTOP-NORMAL): selalu mengirim heartbeat → tetap online
  - Agent B (LAPTOP-PANIC):  berhenti mengirim setelah 8 detik → trigger emergency flow

Jalankan: python test_local.py
"""

import socket
import threading
import time
import logging
import sys

# ─────────────────────────────────────────────
#  CONFIG LOKAL (localhost)
# ─────────────────────────────────────────────
SERVER_UDP_PORT   = 50051
AGENT_B_TCP_PORT  = 50053   # Port TCP untuk Agent B (LAPTOP-PANIC)
AGENT_A_TCP_PORT  = 50054   # Port TCP untuk Agent A (LAPTOP-NORMAL)

logging.basicConfig(
    level=logging.DEBUG,
    format="[%(asctime)s.%(msecs)03d] %(levelname)s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("Test")


# ─────────────────────────────────────────────
#  MOCK SERVER (versi ringkas, tanpa Telegram)
# ─────────────────────────────────────────────
agents_state = {}
agents_lock  = threading.Lock()
alerted      = set()
alerted_lock = threading.Lock()

TCP_CHECK_PORTS = {
    "127.0.0.1:LAPTOP-PANIC":  AGENT_B_TCP_PORT,
    "127.0.0.1:LAPTOP-NORMAL": AGENT_A_TCP_PORT,
}

def mock_telegram(msg: str):
    """Simulasi pengiriman Telegram — hanya print ke konsol."""
    border = "═" * 55
    print(f"\n{border}")
    print("  🚨 [MOCK TELEGRAM ALERT] 🚨")
    print(border)
    for line in msg.split("\n"):
        print(f"  {line}")
    print(f"{border}\n")


def server_udp_listener():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", SERVER_UDP_PORT))
        log.info(f"[SERVER] 📡 UDP listening on port {SERVER_UDP_PORT}")
        while True:
            data, addr = sock.recvfrom(1024)
            ip = addr[0]
            payload = data.decode().strip()
            if payload.startswith("IM_ALIVE"):
                parts = payload.split("|", 1)
                name = parts[1] if len(parts) > 1 else ip
                key = f"{ip}:{name}"
                with agents_lock:
                    agents_state[key] = {"name": name, "ip": ip, "last_seen": time.time(), "status": "online"}
                log.debug(f"[SERVER] 💓 UDP received IM_ALIVE from {name} ({ip})")


def server_watchdog():
    time.sleep(2)  # beri waktu agent startup
    log.info("[SERVER] 👁️  Watchdog started")
    while True:
        time.sleep(1)
        now = time.time()
        with agents_lock:
            snapshot = dict(agents_state)

        for key, info in snapshot.items():
            elapsed  = now - info["last_seen"]
            name     = info["name"]
            ip       = info["ip"]

            if elapsed > 5:
                with agents_lock:
                    agents_state[key]["status"] = "warning"
                log.warning(f"[SERVER] ⚠️  Missed heartbeat: {name} ({ip}) — {elapsed:.1f}s ago")

                with alerted_lock:
                    already = key in alerted

                if not already:
                    # Verifikasi TCP
                    tcp_port = TCP_CHECK_PORTS.get(key, 50052)
                    log.info(f"[SERVER] 🔌 Initiating TCP verification to {ip}:{tcp_port}...")
                    tcp_ok = False
                    try:
                        with socket.create_connection((ip, tcp_port), timeout=3):
                            tcp_ok = True
                            log.info(f"[SERVER] ✅ TCP OK — {name} masih bisa dijangkau, suppress alert.")
                    except Exception as e:
                        log.warning(f"[SERVER] ❌ TCP FAILED to {name}: {e}")

                    if not tcp_ok:
                        with agents_lock:
                            agents_state[key]["status"] = "emergency"
                        msg = (
                            f"🚨 PULSEGUARD EMERGENCY ALERT 🚨\n\n"
                            f"Node terputus dari jaringan!\n"
                            f"Node: {name}\n"
                            f"IP: {ip}\n"
                            f"Last seen: {elapsed:.1f}s yang lalu\n"
                            f"UDP & TCP verification: GAGAL"
                        )
                        mock_telegram(msg)
                        with alerted_lock:
                            alerted.add(key)
            else:
                with agents_lock:
                    prev_status = agents_state[key]["status"]
                    agents_state[key]["status"] = "online"

                with alerted_lock:
                    if key in alerted:
                        alerted.discard(key)
                        mock_telegram(f"✅ RECOVERY: {name} ({ip}) kembali online!")


# ─────────────────────────────────────────────
#  MOCK AGENTS
# ─────────────────────────────────────────────
def run_tcp_listener(port: int, label: str):
    """Buka listener TCP kecil untuk verifikasi."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("0.0.0.0", port))
        s.listen(5)
        log.info(f"[{label}] 🔌 TCP listener on port {port}")
        while True:
            conn, addr = s.accept()
            with conn:
                log.info(f"[{label}] 🔌 TCP verification from {addr[0]}")
                conn.sendall(b"PULSEGUARD_ACK")


def agent_normal():
    """Agent A: Selalu kirim heartbeat — tidak pernah putus."""
    name = "LAPTOP-NORMAL"
    payload = f"IM_ALIVE|{name}".encode()

    # Mulai TCP listener
    t = threading.Thread(target=run_tcp_listener, args=(AGENT_A_TCP_PORT, name), daemon=True)
    t.start()
    time.sleep(0.5)

    log.info(f"[{name}] 💓 Starting normal heartbeat sender")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        while True:
            sock.sendto(payload, ("127.0.0.1", SERVER_UDP_PORT))
            log.debug(f"[{name}] 📤 Sent IM_ALIVE")
            time.sleep(2)


def agent_panic():
    """
    Agent B: Mengirim heartbeat selama 8 detik,
    lalu BERHENTI (simulasi laptop dimatikan/dicuri).
    TCP listener juga ditutup setelah 10 detik.
    """
    name = "LAPTOP-PANIC"
    payload = f"IM_ALIVE|{name}".encode()

    # TCP listener — akan ditutup setelah 10 detik
    tcp_stop = threading.Event()

    def tcp_listen_limited():
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.settimeout(1)
            s.bind(("0.0.0.0", AGENT_B_TCP_PORT))
            s.listen(5)
            log.info(f"[{name}] 🔌 TCP listener on port {AGENT_B_TCP_PORT} (will close in ~10s)")
            while not tcp_stop.is_set():
                try:
                    conn, addr = s.accept()
                    with conn:
                        log.info(f"[{name}] 🔌 TCP verification from {addr[0]}")
                        conn.sendall(b"PULSEGUARD_ACK")
                except socket.timeout:
                    continue
        log.info(f"[{name}] 🔌 TCP listener CLOSED (simulating full disconnect)")

    t_tcp = threading.Thread(target=tcp_listen_limited, daemon=True)
    t_tcp.start()

    log.info(f"[{name}] 💓 Starting heartbeat — will STOP after 8 seconds!")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        start = time.time()
        while time.time() - start < 8:
            sock.sendto(payload, ("127.0.0.1", SERVER_UDP_PORT))
            log.debug(f"[{name}] 📤 Sent IM_ALIVE")
            time.sleep(2)

    log.warning(f"[{name}] ⚡ STOPPED sending heartbeat! (simulating panic event)")
    time.sleep(2)  # Beri sedikit buffer sebelum TCP juga ditutup
    tcp_stop.set()


# ─────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────
def main():
    print("\n" + "═" * 60)
    print("  🧪 PulseGuard Local Test Suite")
    print("═" * 60)
    print("  Skenario:")
    print("  • LAPTOP-NORMAL  → selalu online (heartbeat terus)")
    print("  • LAPTOP-PANIC   → putus setelah 8 detik → trigger flow")
    print("═" * 60)
    print("  Tunggu ~15 detik untuk melihat EMERGENCY alert!\n")

    # Server threads
    threading.Thread(target=server_udp_listener, daemon=True, name="SRV-UDP").start()
    threading.Thread(target=server_watchdog,    daemon=True, name="SRV-Watchdog").start()

    time.sleep(0.5)

    # Agent threads
    threading.Thread(target=agent_normal, daemon=True, name="AGT-Normal").start()
    threading.Thread(target=agent_panic,  daemon=True, name="AGT-Panic").start()

    print("[Test] ✅ All components started. Watch the logs above!\n")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[Test] 🛑 Test dihentikan.")


if __name__ == "__main__":
    main()
