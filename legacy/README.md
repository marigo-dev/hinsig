# Legacy desktop app

The original Tkinter/PyInstaller application is intentionally kept at the
repository root for now so the current `dist/TrivagoBot/TrivagoBot.exe` build
continues to work.

The SaaS backend imports the proven legacy modules through
`backend/app/services/legacy_bridge.py`. As the SaaS version matures, move
browser automation, analytics, recommendations, and notification logic into
dedicated backend services.
