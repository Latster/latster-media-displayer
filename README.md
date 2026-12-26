<p align="center">
  <img src="https://i.imgur.com/DhcFWPc.png" alt="Latster_title"/>
</p>

<p align="center">
  <img src="https://i.imgur.com/chEn03v.png" alt="Compact Horizontal View" width="56%" align="middle" />
  &nbsp;&nbsp;
  <img src="https://i.imgur.com/Me2Lzwn.png" alt="Expanded Vertical View" width="40%" align="middle" />
</p>

# Latster Media Displayer

Simple, lightweight desktop displays for images, GIFs, and folder slideshows on Linux.  
Built as part of the Latster desktop series.

---

## What it does

- **Draw displays anywhere on your desktop:** Click **New Display**, drag and click the width and height you want, and attach media right on top of the display area.
- **Media and folders:** Supports PNG, JPG, GIF, WebP, BMP, TIFF, SVG, and more. Attach a single file or a folder that cycles from first to last at your chosen minutes and seconds rate.
- **Fit modes and rounded corners:** Choose between **Cover**, **Contain**, **Stretch**, or **Center**, and adjust the corner radius while keeping quadrilateral shape.
- **Low CPU and RAM usage:** Runs in a single process, scales media to your display size and pauses GIF or WebP when covered or hidden.
---

## Install (Ubuntu / Debian, Fedora, Arch)

1. Download the repository:
   ```bash
   git clone https://github.com/Latster/latster-media-displayer.git
   cd latster-media-displayer
   ```

2. Run the setup script (installs GTK3 / PyGObject / Pillow dependencies, sets `Ctrl+Alt+D` as the toggle shortcut on GNOME Wayland, and registers the app icon):
   ```bash
   bash install/setup.sh
   ```

   Or install dependencies manually on Ubuntu / Debian:
   ```bash
   sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 python3-pil gir1.2-keybinder-3.0
   ```

---

## How to use it

```bash
# Open the app
python3 latster-media-displayer.py

# Draw a new display
python3 latster-media-displayer.py new

# Toggle all displays
python3 latster-media-displayer.py toggle

# Open settings
python3 latster-media-displayer.py settings

# Stop all displays
python3 latster-media-displayer.py quit
```

---

## Start automatically on login

Turn on **Start on desktop startup** in the **Settings** tab, or create `~/.config/autostart/latster-media-displayer.desktop`:

```ini
[Desktop Entry]
Type=Application
Name=Latster Media Displayer
Exec=python3 /PATH/TO/latster-media-displayer/latster-media-displayer.py --background
Terminal=false
X-GNOME-Autostart-enabled=true
```
