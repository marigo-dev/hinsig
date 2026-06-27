@echo off
chcp 65001 >nul
title Hinsig Revenue Intelligence — Kurulum
color 0A

echo.
echo  ============================================================
echo    Hinsig Revenue Intelligence — Otomatik Kurulum
echo  ============================================================
echo.

:: ── PYTHON ───────────────────────────────────────────────────
echo  [1/5] Python kontrol ediliyor...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo        Python bulunamadi, kuruluyor...
    winget install Python.Python.3.11 --accept-source-agreements --accept-package-agreements --silent
    if %errorlevel% neq 0 (
        echo        [HATA] Python winget ile kurulamadi.
        echo        Lutfen https://python.org adresinden manuel kurun.
        pause & exit /b 1
    )
    :: PATH'i guncelle
    for /f "tokens=*" %%i in ('powershell -NoProfile -Command "[System.Environment]::GetEnvironmentVariable(\"Path\",\"Machine\") + \";\" + [System.Environment]::GetEnvironmentVariable(\"Path\",\"User\")"') do set "PATH=%%i"
    echo        Python kuruldu.
) else (
    for /f "tokens=*" %%v in ('python --version 2^>^&1') do echo        %%v zaten kurulu. OK
)

:: ── GOOGLE CHROME ─────────────────────────────────────────────
echo.
echo  [2/5] Google Chrome kontrol ediliyor...
if exist "C:\Program Files\Google\Chrome\Application\chrome.exe" (
    echo        Chrome zaten kurulu. OK
) else if exist "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe" (
    echo        Chrome zaten kurulu. OK
) else (
    echo        Chrome bulunamadi, kuruluyor...
    winget install Google.Chrome --accept-source-agreements --accept-package-agreements --silent
    echo        Chrome kuruldu.
)

:: ── PYTHON PAKETLERİ ──────────────────────────────────────────
echo.
echo  [3/5] Python paketleri kuruluyor...
echo        (selenium, matplotlib, psycopg2, requests, openpyxl, pdfplumber...)
echo.
pip install --quiet --disable-pip-version-check ^
    selenium ^
    webdriver-manager ^
    psycopg2-binary ^
    requests ^
    matplotlib ^
    openpyxl ^
    pdfplumber ^
    pillow
if %errorlevel% neq 0 (
    echo        [HATA] Paket kurulumunda sorun olustu.
    pause & exit /b 1
)
echo        Tum paketler kuruldu. OK

:: ── POSTGRESQL ────────────────────────────────────────────────
echo.
echo  [4/5] PostgreSQL kontrol ediliyor...
sc query postgresql-x64-17 >nul 2>&1
if %errorlevel% equ 0 (
    echo        PostgreSQL zaten kurulu. OK
    goto :pg_kurulu
)
sc query postgresql-x64-16 >nul 2>&1
if %errorlevel% equ 0 (
    echo        PostgreSQL zaten kurulu. OK
    goto :pg_kurulu
)
where psql >nul 2>&1
if %errorlevel% equ 0 (
    echo        PostgreSQL zaten kurulu. OK
    goto :pg_kurulu
)

echo        PostgreSQL bulunamadi, kuruluyor...
echo.
echo  *** ONEMLI: PostgreSQL kurulum sihirbazi acilacak.
echo      "postgres" kullanicisi icin bir sifre belirleyin.
echo      Port: 5432 olarak birakin.
echo      Kurulumu tamamladiktan sonra bu pencereye geri donun.
echo.
pause

winget install PostgreSQL.PostgreSQL.17 --accept-source-agreements --accept-package-agreements
if %errorlevel% neq 0 (
    echo        [HATA] PostgreSQL winget ile kurulamadi.
    echo        Lutfen https://www.postgresql.org/download/windows/ adresinden kurun.
    pause & exit /b 1
)

:: PATH guncelle
for /f "tokens=*" %%i in ('powershell -NoProfile -Command "[System.Environment]::GetEnvironmentVariable(\"Path\",\"Machine\") + \";\" + [System.Environment]::GetEnvironmentVariable(\"Path\",\"User\")"') do set "PATH=%%i"

:pg_kurulu

:: ── VERİTABANI KURULUMU ───────────────────────────────────────
echo.
echo  [5/5] Veritabani olusturuluyor...
echo.
set /p PG_PASS=  PostgreSQL "postgres" sifrenizi girin (Enter = bos):

:: Gecici Python setup dosyasi olustur
set SETUP_PY=%TEMP%\hinsig_setup.py
(
echo import psycopg2, sys, json, os
echo.
echo pwd = r"""%PG_PASS%"""
echo script_dir = r"""%~dp0"""
echo.
echo # Veritabani olustur
echo try:
echo     conn = psycopg2.connect^(host="localhost", port=5432, user="postgres", password=pwd, dbname="postgres"^)
echo     conn.autocommit = True
echo     cur = conn.cursor^(^)
echo     cur.execute^("SELECT 1 FROM pg_database WHERE datname='trivago_bot'"^)
echo     if not cur.fetchone^(^):
echo         cur.execute^("CREATE DATABASE trivago_bot ENCODING 'UTF8'"^)
echo         print^("  Veritabani olusturuldu: trivago_bot"^)
echo     else:
echo         print^("  Veritabani zaten mevcut: trivago_bot"^)
echo     cur.close^(^); conn.close^(^)
echo except Exception as e:
echo     print^(f"  [HATA] Baglanti kurulamadi: {e}"^)
echo     print^("  Sifrenizi kontrol edin veya PostgreSQL servisinin calistigini dogrulayin."^)
echo     sys.exit^(1^)
echo.
echo # Schema yukle
echo try:
echo     conn = psycopg2.connect^(host="localhost", port=5432, user="postgres", password=pwd, dbname="trivago_bot"^)
echo     schema_path = os.path.join^(script_dir, "schema.sql"^)
echo     with open^(schema_path, "r", encoding="utf-8"^) as f:
echo         sql = f.read^(^)
echo     cur = conn.cursor^(^)
echo     cur.execute^(sql^)
echo     conn.commit^(^)
echo     print^("  Tablolar olusturuldu. OK"^)
echo     cur.close^(^); conn.close^(^)
echo except Exception as e:
echo     print^(f"  [HATA] Schema uygulanamadi: {e}"^)
echo     sys.exit^(1^)
echo.
echo # db_config.json guncelle
echo try:
echo     cfg_path = os.path.join^(script_dir, "db_config.json"^)
echo     with open^(cfg_path, "r", encoding="utf-8"^) as f:
echo         cfg = json.load^(f^)
echo     cfg["password"] = pwd
echo     cfg["enabled"] = True
echo     with open^(cfg_path, "w", encoding="utf-8"^) as f:
echo         json.dump^(cfg, f, indent=2, ensure_ascii=False^)
echo     print^("  db_config.json guncellendi. OK"^)
echo except Exception as e:
echo     print^(f"  [UYARI] db_config.json guncellenemedi: {e}"^)
echo.
echo print^(^)
echo print^("  Veritabani kurulumu tamamlandi!"^)
) > "%SETUP_PY%"

python "%SETUP_PY%"
if %errorlevel% neq 0 (
    del "%SETUP_PY%" >nul 2>&1
    echo.
    echo  [HATA] Veritabani kurulumu basarisiz.
    pause & exit /b 1
)
del "%SETUP_PY%" >nul 2>&1

:: ── TAMAMLANDI ────────────────────────────────────────────────
echo.
echo  ============================================================
echo    Kurulum TAMAMLANDI!
echo.
echo    Programi baslatmak icin:  run.bat
echo  ============================================================
echo.
pause
