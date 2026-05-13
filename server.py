# server.py
import os
import sys
import sqlite3
import time
import threading
import urllib.request
import zipfile
from datetime import datetime
from flask import Flask, render_template, jsonify
from monitor import DB_PATH

app = Flask(__name__)

SPEEDTEST_URL = "https://install.speedtest.net/app/cli/ookla-speedtest-1.2.0-win64.zip"


def get_speedtest_path():
    folder = os.path.join(os.path.expanduser("~"), "AppData", "Local", "NetMonitor")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "speedtest.exe")    


def download_speedtest_cli():
    """Descarga y extrae el CLI de Ookla automáticamente."""
    exe_path = get_speedtest_path()
    if os.path.exists(exe_path):
        return True, exe_path

    try:
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        zip_path = os.path.join(base, "speedtest_cli.zip")

        print("[speedtest] Descargando Speedtest CLI de Ookla...")
        req = urllib.request.Request(
            SPEEDTEST_URL,
            headers={"User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            with open(zip_path, "wb") as f:
                f.write(r.read())

        with zipfile.ZipFile(zip_path, "r") as z:
            for name in z.namelist():
                if name.endswith("speedtest.exe"):
                    with z.open(name) as src, open(exe_path, "wb") as dst:
                        dst.write(src.read())
                    break

        os.remove(zip_path)
        print("[speedtest] Descarga completada.")
        return True, exe_path

    except Exception as e:
        print(f"[speedtest] Error descargando: {e}")
        return False, str(e)


def query(sql, params=()):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/active")
def api_active():
    rows = query("""
        SELECT proc_name,
               remote_host,
               remote_port,
               COUNT(*) as conn_count,
               MAX(timestamp) as last_seen
        FROM connections
        WHERE timestamp >= datetime('now', '-10 seconds', 'localtime')
        GROUP BY proc_name, remote_host, remote_port
        ORDER BY conn_count DESC
        LIMIT 50
    """)
    return jsonify(rows)


@app.route("/api/traffic")
def api_traffic():
    today = datetime.now().strftime("%Y-%m-%d")
    rows = query("""
        SELECT proc_name,
               MAX(bytes_sent) as bytes_sent,
               MAX(bytes_recv) as bytes_recv
        FROM traffic
        WHERE timestamp LIKE ?
        GROUP BY proc_name
        ORDER BY bytes_recv DESC
        LIMIT 20
    """, (f"{today}%",))
    return jsonify(rows)


@app.route("/api/history")
def api_history():
    today = datetime.now().strftime("%Y-%m-%d")
    rows = query("""
        SELECT timestamp, proc_name, remote_host, remote_port, status
        FROM connections
        WHERE timestamp LIKE ?
        ORDER BY timestamp DESC
        LIMIT 200
    """, (f"{today}%",))
    return jsonify(rows)


@app.route("/api/alerts")
def api_alerts():
    rows = query("""
        SELECT * FROM alerts ORDER BY timestamp DESC LIMIT 30
    """)
    return jsonify(rows)


@app.route("/api/alerts/clear", methods=["POST"])
def clear_alerts():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE alerts SET seen=1")
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/speedtest/status")
def speedtest_status():
    """Verifica si el CLI está disponible o necesita descargarse."""
    exe = get_speedtest_path()
    return jsonify({"available": os.path.exists(exe)})


@app.route("/api/speedtest/install")
def speedtest_install():
    """Descarga el CLI de Ookla si no existe."""
    ok, result = download_speedtest_cli()
    if ok:
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": result})


@app.route("/api/speedtest/download")
def speedtest_download():
    try:
        import subprocess, json
        exe = get_speedtest_path()
        if not os.path.exists(exe):
            return jsonify({"mbps": 0, "error": "CLI no instalado"})
        result = subprocess.run(
            [exe, "--format=json", "--accept-license", "--accept-gdpr"],
            capture_output=True, text=True, timeout=60,
            creationflags=0x08000000
        )
        data = json.loads(result.stdout)
        mbps = data["download"]["bandwidth"] * 8 / 1_000_000
        return jsonify({"mbps": round(mbps, 1), "server": data["server"]["name"]})
    except Exception as e:
        return jsonify({"mbps": 0, "error": str(e)})


@app.route("/api/speedtest/upload")
def speedtest_upload():
    try:
        import subprocess, json
        exe = get_speedtest_path()
        if not os.path.exists(exe):
            return jsonify({"mbps": 0, "error": "CLI no instalado"})
        result = subprocess.run(
            [exe, "--format=json", "--accept-license", "--accept-gdpr"],
            capture_output=True, text=True, timeout=60,
            creationflags=0x08000000
        )
        data = json.loads(result.stdout)
        mbps = data["upload"]["bandwidth"] * 8 / 1_000_000
        return jsonify({"mbps": round(mbps, 1)})
    except Exception as e:
        return jsonify({"mbps": 0, "error": str(e)})


def run_server():
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)