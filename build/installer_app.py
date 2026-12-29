#!/usr/bin/env python3
"""مثبّت ورشة المركز — ملف exe واحد يثبّت البرنامج ويحدّثه.

البيانات في %APPDATA%\\WarshatAlMarkaz لا تُمس أبداً.
يدعم /SILENT و /NORESTART لتحديث البرنامج نفسه.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

APP = "WarshatAlMarkaz"
VERSION = "1.0.5"


def payload_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base / "payload.zip"


def install_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "Programs" / APP


def make_shortcut(target: Path, link: Path):
    link.parent.mkdir(parents=True, exist_ok=True)
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
        "$s.TargetPath='%s';$s.WorkingDirectory='%s';$s.Save()"
        % (str(link).replace("'", "''"), str(target).replace("'", "''"),
           str(target.parent).replace("'", "''"))
    )
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       creationflags=flags, timeout=60, check=False)
    except Exception:
        pass
    if link.exists():
        return
    vbs = Path(tempfile.gettempdir()) / "warshat-shortcut.vbs"
    vbs.write_text(
        'Set s = CreateObject("WScript.Shell").CreateShortcut("%s")\n'
        's.TargetPath = "%s"\n'
        's.WorkingDirectory = "%s"\n'
        's.Save\n' % (link, target, target.parent), encoding="utf-8")
    try:
        subprocess.run(["cscript", "//nologo", str(vbs)],
                       creationflags=flags, timeout=60, check=False)
    except Exception:
        pass


def register_uninstall(dest: Path):
    try:
        import winreg
        key = winreg.CreateKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Uninstall\WarshatAlMarkaz")
        uninstall = (
            'powershell -NoProfile -Command "'
            f"Remove-Item -Recurse -Force '{dest}';"
            "Remove-Item -Force \"$env:USERPROFILE\\Desktop\\Warshat AlMarkaz.lnk\" "
            "-ErrorAction SilentlyContinue;"
            "Remove-Item -Force \"$env:APPDATA\\Microsoft\\Windows\\Start Menu\\"
            "Programs\\Warshat AlMarkaz.lnk\" -ErrorAction SilentlyContinue\""
        )
        for name, value in [
            ("DisplayName", "ورشة المركز — أزهار الربيع مول"),
            ("DisplayVersion", VERSION),
            ("Publisher", "Azhar Al Rabie Mall"),
            ("InstallLocation", str(dest)),
            ("UninstallString", uninstall),
            ("DisplayIcon", str(dest / f"{APP}.exe")),
        ]:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        winreg.CloseKey(key)
    except Exception:
        pass


def _copy_file(src: Path, dst: Path):
    # نسخ يدوي: shutil.copy2 يستدعي CopyFile2 غير المتاح في بعض البيئات
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        shutil.copyfileobj(fin, fout, 1024 * 256)


def _copy_tree(src: Path, dst: Path):
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.is_dir():
            _copy_tree(item, dst / item.name)
        else:
            _copy_file(item, dst / item.name)


def do_install(progress=lambda msg: None) -> Path:
    dest = install_dir()
    progress("جارٍ فك ملفات البرنامج...")
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(payload_path()) as zf:
            zf.extractall(tmp)
        src = Path(tmp) / APP
        if not (src / f"{APP}.exe").exists():
            src = Path(tmp)
        progress("جارٍ التثبيت...")
        dest.mkdir(parents=True, exist_ok=True)
        # استبدال ملفات البرنامج فقط؛ البيانات خارج هذا المجلد
        for item in src.iterdir():
            target = dest / item.name
            if item.is_dir():
                if target.exists():
                    shutil.rmtree(target)
                _copy_tree(item, target)
            else:
                _copy_file(item, target)
    exe = dest / f"{APP}.exe"
    desktop = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop"
    start_menu = (Path(os.environ.get("APPDATA", Path.home()))
                  / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    progress("جارٍ إنشاء الاختصارات...")
    make_shortcut(exe, desktop / "Warshat AlMarkaz.lnk")
    make_shortcut(exe, start_menu / "Warshat AlMarkaz.lnk")
    register_uninstall(dest)
    progress("اكتمل التثبيت")
    return exe


def main():
    silent = any(a.upper().startswith("/SILENT") or a.upper() == "/VERYSILENT"
                 for a in sys.argv[1:])
    if silent:
        try:
            exe = do_install()
            if any(a.upper() == "/RESTART" for a in sys.argv[1:]):
                subprocess.Popen([str(exe)], close_fds=True)
            return 0
        except Exception as exc:
            log = Path(tempfile.gettempdir()) / "warshat-install-error.log"
            log.write_text(str(exc), encoding="utf-8")
            return 1
    import ctypes
    MB_YESNO, MB_ICONINFORMATION, MB_ICONERROR = 0x4, 0x40, 0x10
    IDYES = 6
    answer = ctypes.windll.user32.MessageBoxW(
        None,
        "ورشة المركز — إدارة صيانة القطع في أزهار الربيع مول\n"
        f"الإصدار {VERSION}\n\n"
        "سيُثبَّت البرنامج على هذا الجهاز، وبياناتك الحالية لن تُمس.\n"
        "هل تريد التثبيت الآن؟",
        "تثبيت ورشة المركز", MB_YESNO | MB_ICONINFORMATION)
    if answer != IDYES:
        return 0
    try:
        exe = do_install()
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(
            None, f"تعذّر التثبيت: {exc}", "ورشة المركز", MB_ICONERROR)
        return 1
    answer = ctypes.windll.user32.MessageBoxW(
        None, "اكتمل التثبيت بنجاح.\nتشغيل البرنامج الآن؟",
        "ورشة المركز", MB_YESNO | MB_ICONINFORMATION)
    if answer == IDYES:
        subprocess.Popen([str(exe)], close_fds=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
