import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
ASSETS_DIR = os.path.join(ROOT, "assets")
ICO_PATH = os.path.join(SPECPATH, "latster_logo.ico")
PNG_PATH = os.path.join(ASSETS_DIR, "latster_logo.png")
if sys.platform.startswith("win") and not os.path.isfile(ICO_PATH) and os.path.isfile(PNG_PATH):
    try:
        from PIL import Image
        Image.open(PNG_PATH).save(
            ICO_PATH,
            format="ICO",
            sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
    except Exception:
        pass
ICON_FILE = ICO_PATH if (sys.platform.startswith("win") and os.path.isfile(ICO_PATH)) else PNG_PATH

EXCLUDES = [
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DExtras",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DRender",
    "PySide6.QtBluetooth",
    "PySide6.QtCharts",
    "PySide6.QtConcurrent",
    "PySide6.QtDataVisualization",
    "PySide6.QtLocation",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtNetwork",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtPrintSupport",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickControls2",
    "PySide6.QtQuickWidgets",
    "PySide6.QtRemoteObjects",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtStateMachine",
    "PySide6.QtTest",
    "PySide6.QtWebChannel",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebSockets",
    "tkinter",
    "unittest",
    "pydoc",
]

HIDDEN_IMPORTS = [
    "PySide6.QtSvg",
    "latster_settings",
    "media_core",
    "media_core.bounds",
    "media_core.config",
    "media_core.display_window",
    "media_core.media",
    "media_core.overlay",
    "media_core.packs",
    "platform_api",
    "platform_api.autostart",
    "platform_api.desktop",
    "platform_api.paths",
    "platform_api.single_instance",
    "PIL.BmpImagePlugin",
    "PIL.GifImagePlugin",
    "PIL.IcoImagePlugin",
    "PIL.Image",
    "PIL.ImageOps",
    "PIL.ImageSequence",
    "PIL.JpegImagePlugin",
    "PIL.PngImagePlugin",
    "PIL.TiffImagePlugin",
    "PIL.WebPImagePlugin",
]

a = Analysis(
    [os.path.join(ROOT, "latster-media-displayer.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[(ASSETS_DIR, "assets")],
    hiddenimports=HIDDEN_IMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="latster-media-displayer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=ICON_FILE,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="latster-media-displayer",
)
