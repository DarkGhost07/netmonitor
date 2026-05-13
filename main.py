# main.py
import threading
import webbrowser
import time
import sys

from monitor import background_loop, init_db
from server import run_server
from systray import run_tray

def main():
    stop_event = threading.Event()

    # 1. Inicializar base de datos
    init_db()

    # 2. Hilo: monitor de red (cada 3 segundos)
    t_monitor = threading.Thread(target=background_loop, args=(stop_event,), daemon=True)
    t_monitor.start()

    # 3. Hilo: servidor Flask
    t_server = threading.Thread(target=run_server, daemon=True)
    t_server.start()

    # 4. Esperar que Flask arranque y abrir navegador
    time.sleep(1.5)
    webbrowser.open("http://localhost:5000")

    # 5. Bandeja del sistema (bloqueante — mantiene el proceso vivo)
    run_tray(stop_event)

    # Si no hay bandeja, esperar señal de parada
    if not stop_event.is_set():
        stop_event.wait()

    sys.exit(0)


if __name__ == "__main__":
    main()