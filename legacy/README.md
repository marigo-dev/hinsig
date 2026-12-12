# Legacy desktop app

The original Tkinter/PyInstaller application is intentionally kept at the
repository root for now so the current `dist/TrivagoBot/TrivagoBot.exe` build
continues to work.

The SaaS backend imports the proven legacy modules through
`backend/app/services/legacy_bridge.py`. As the SaaS version matures, move
browser automation, analytics, recommendations, and notification logic into
dedicated backend services.

## Run or Build on Windows

Install Python with Tcl/Tk support and Google Chrome. From the repository root:

```powershell
python -m pip install -r requirements.txt
.\run.bat
```

Run `.\build.bat` from the same directory to generate
`dist/TrivagoBot/TrivagoBot.exe`. Keep the entire `dist/TrivagoBot` directory
together when moving the build to another computer.

Local integrations may use `credentials.json`, `db_config.json`, and
`email_config.json`. The build script copies these files into the output if
they are present. Use a clean environment without these files for builds that
will be shared.
