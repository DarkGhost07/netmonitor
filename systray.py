# systray.py
import threading
import webbrowser
import sys
import os

try:
    import pystray
    from PIL import Image, ImageDraw
    HAS_TRAY = True
except ImportError:
    HAS_TRAY = False


def create_icon_image():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([4, 4, 60, 60], fill=(30, 144, 255))
    draw.ellipse([16, 16, 48, 48], fill=(255, 255, 255))
    draw.ellipse([24, 24, 40, 40], fill=(30, 144, 255))
    return img


def resource_path(relative):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative)


def run_tray(stop_event):
    if not HAS_TRAY:
        print("[tray] pystray/Pillow no disponible, saltando bandeja.")
        return

    def open_dashboard(icon, item):
        webbrowser.open("http://localhost:5000")

    def quit_app(icon, item):
        stop_event.set()
        icon.stop()

    ico_path = resource_path("netmonitor.ico")
    if os.path.exists(ico_path):
        image = Image.open(ico_path)
    else:
        image = create_icon_image()

    menu = pystray.Menu(
        pystray.MenuItem("📊 Abrir Dashboard", open_dashboard, default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("❌ Salir", quit_app),
    )

    icon = pystray.Icon("NetMonitor", image, "NetMonitor", menu)
    icon.run()