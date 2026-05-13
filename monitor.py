# monitor.py
import psutil
import sqlite3
import socket
import time
import threading
from datetime import datetime
from collections import defaultdict

DB_PATH = "netmonitor.db"
_resolver_cache = {}
_cache_lock = threading.Lock()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS connections (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp   TEXT NOT NULL,
            proc_name   TEXT,
            pid         INTEGER,
            remote_ip   TEXT,
            remote_host TEXT,
            remote_port INTEGER,
            status      TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS traffic (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp   TEXT NOT NULL,
            proc_name   TEXT,
            bytes_sent  INTEGER,
            bytes_recv  INTEGER
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp   TEXT NOT NULL,
            proc_name   TEXT,
            message     TEXT,
            seen        INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()

def send_notification(title, message):
    try:
        from win10toast import ToastNotifier
        toaster = ToastNotifier()
        toaster.show_toast(title, message, duration=5, threaded=True)
    except Exception:
        pass


def resolve_ip(ip):
    """Resuelve IP a hostname con caché para no saturar DNS."""
    if ip in ("0.0.0.0", "127.0.0.1", "::", "::1"):
        return ip
    with _cache_lock:
        if ip in _resolver_cache:
            return _resolver_cache[ip]
    try:
        host = socket.gethostbyaddr(ip)[0]
        # Simplifica: queda solo el dominio raíz (ej: lax17s55-in-f14.1e100.net → google.com)
        parts = host.split(".")
        if len(parts) >= 2:
            host = ".".join(parts[-2:])
    except Exception:
        host = ip
    with _cache_lock:
        _resolver_cache[ip] = host
    return host


def get_active_connections():
    """Devuelve lista de conexiones activas con info de proceso."""
    connections = []
    try:
        all_conns = psutil.net_connections(kind="inet")
    except Exception:
        return connections

    pid_cache = {}

    for conn in all_conns:
        if conn.status not in ("ESTABLISHED", "SYN_SENT"):
            continue
        if not conn.raddr:
            continue

        pid = conn.pid
        if pid is None:
            continue

        if pid not in pid_cache:
            try:
                p = psutil.Process(pid)
                pid_cache[pid] = p.name()
            except Exception:
                pid_cache[pid] = f"PID-{pid}"

        proc_name = pid_cache[pid]
        remote_ip = conn.raddr.ip
        remote_port = conn.raddr.port
        remote_host = resolve_ip(remote_ip)

        connections.append({
            "proc_name":   proc_name,
            "pid":         pid,
            "remote_ip":   remote_ip,
            "remote_host": remote_host,
            "remote_port": remote_port,
            "status":      conn.status,
        })

    return connections


_prev_net_io = {}

def get_per_proc_traffic():
    """Tráfico acumulado por proceso (bytes_sent / bytes_recv)."""
    result = defaultdict(lambda: {"bytes_sent": 0, "bytes_recv": 0})
    try:
        per_proc = psutil.net_io_counters(pernic=False)
        # psutil no da tráfico por proceso directamente en Windows;
        # usamos el total del sistema y lo distribuimos proporcionalmente
        # por nº de conexiones activas como aproximación.
        conns = get_active_connections()
        count = defaultdict(int)
        for c in conns:
            count[c["proc_name"]] += 1
        total_conns = sum(count.values()) or 1

        for proc, n in count.items():
            share = n / total_conns
            result[proc]["bytes_sent"] = int(per_proc.bytes_sent * share)
            result[proc]["bytes_recv"] = int(per_proc.bytes_recv * share)
    except Exception:
        pass
    return result


ALERT_THRESHOLD_MB = 2000  # alerta si proceso supera 2000 MB recibidos

def save_snapshot():
    """Guarda un snapshot de conexiones y tráfico en la DB."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conns = get_active_connections()
    traffic = get_per_proc_traffic()

    conn_db = sqlite3.connect(DB_PATH)
    c = conn_db.cursor()

    for conn in conns:
        c.execute("""
            INSERT INTO connections (timestamp, proc_name, pid, remote_ip, remote_host, remote_port, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (now, conn["proc_name"], conn["pid"], conn["remote_ip"],
              conn["remote_host"], conn["remote_port"], conn["status"]))

    for proc_name, io in traffic.items():
        c.execute("""
            INSERT INTO traffic (timestamp, proc_name, bytes_sent, bytes_recv)
            VALUES (?, ?, ?, ?)
        """, (now, proc_name, io["bytes_sent"], io["bytes_recv"]))

        recv_mb = io["bytes_recv"] / (1024 * 1024)
        if recv_mb > ALERT_THRESHOLD_MB:
            msg = f"Alto consumo: {recv_mb:.1f} MB recibidos"
            c.execute("""
                INSERT INTO alerts (timestamp, proc_name, message)
                VALUES (?, ?, ?)
            """, (now, proc_name, msg))
            send_notification(f"⚠️ {proc_name}", msg)

    conn_db.commit()
    conn_db.close()


def background_loop(stop_event):
    """Bucle principal — cada 3 segundos captura y guarda."""
    init_db()
    while not stop_event.is_set():
        try:
            save_snapshot()
        except Exception as e:
            print(f"[monitor] error: {e}")
        stop_event.wait(3)