# Marvel VFX Studio & Arena (PC + Android APK)

Real-time **Marvel hand-gesture VFX, hero costumes, and 2-player Battle Mode** built with OpenCV & MediaPipe — available as both a **PC Desktop App** and a **standalone Android `.apk` game** (auto-built via GitHub Actions!).

## Download the Standalone Android `.apk`

Every push to `main` automatically builds **`Marvel-VFX-Arena.apk`** in GitHub Actions and publishes it to:
- **Releases → `latest` → `Marvel-VFX-Arena.apk`**
- **Actions → Build Android APK → Artifacts → `Marvel-VFX-Arena-APK`**

Install on any Android phone (allow *Install unknown apps* once) — launches straight into fullscreen portrait mode with native camera permission!

## Project Structure

- `marvel-vfx-studio/` — **PC Desktop App** (OpenCV + MediaPipe Tasks + dark cinema `tkinter` UI, 7 heroes + Auto, costumes, portrait `9:16`, fullscreen, 2P Battle Mode with split-frame tracking)
- `marvel-vfx-mobile/` — **Mobile Web Game (PWA)** (front/rear cam, Web Audio SFX, hybrid gesture + touch controls, local HTTPS server for Wi-Fi testing)
- `android/` — **Native Android APK Gradle Project** wrapping `marvel-vfx-mobile` with `WebViewAssetLoader` (serves assets over `https://appassets.androidplatform.net/` so camera works natively)
- `.github/workflows/build-apk.yml` — **Cloud APK Builder** (zero Android Studio needed on your PC!)
- `auto_sync_github.bat` — One-click commit & push to sync changes to GitHub and trigger a fresh `.apk` build

## Quick Start

### PC Desktop App
```powershell
cd marvel-vfx-studio
python app.py
```

### Auto-Sync to GitHub (Triggers New APK Build!)
Double-click `auto_sync_github.bat` after making any changes.
