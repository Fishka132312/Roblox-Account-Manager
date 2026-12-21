import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(ROOT, "AccountManager.py")
ICON = os.path.join(ROOT, "icon.ico")
OUT_DIR = os.path.join(ROOT, "installer")
ZIP_PATH = os.path.join(OUT_DIR, "AccountManager.zip")
JSON_PATH = os.path.join(OUT_DIR, "updater.json")
EXE_NAME = "AccountManager.exe"


def build_exe():
    cmd = [sys.executable, "-m", "PyInstaller", "--onefile", "--noconsole", "--clean", "-y",
           "--name", "AccountManager", "--distpath", os.path.join(ROOT, "dist"),
           "--workpath", os.path.join(ROOT, "build"), "--specpath", os.path.join(ROOT, "build"), SOURCE]
    if os.path.isfile(ICON):
        cmd[-1:-1] = ["--icon", ICON, "--add-data", ICON + os.pathsep + "."]
    subprocess.run(cmd, check=True, cwd=ROOT)
    return os.path.join(ROOT, "dist", EXE_NAME)


def make_zip(exe_path):
    os.makedirs(OUT_DIR, exist_ok=True)
    if os.path.isfile(ZIP_PATH):
        os.remove(ZIP_PATH)
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(exe_path, EXE_NAME)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_updater(version, notes):
    data = {}
    if os.path.isfile(JSON_PATH):
        with open(JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    data["name"] = "Account Manager"
    data["version"] = version
    data.setdefault("download", "https://github.com/Fishka132312/Roblox-Account-Manager/raw/main/installer/AccountManager.zip")
    data["sha256"] = sha256_of(ZIP_PATH)
    data["size"] = os.path.getsize(ZIP_PATH)
    data["changelog"] = notes or data.get("changelog", [])
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python build_release.py VERSION [changelog line] [changelog line] ...")
    version, notes = sys.argv[1], sys.argv[2:]
    exe_path = build_exe()
    make_zip(exe_path)
    write_updater(version, notes)
    shutil.rmtree(os.path.join(ROOT, "build"), ignore_errors=True)
    size_mb = os.path.getsize(ZIP_PATH) / 1048576
    ctypes.windll.user32.MessageBoxW(0, "Release %s is ready.\nZip: %.1f MB\nUpload the installer folder to GitHub." % (version, size_mb),
                                     "Account Manager", 0x40)


if __name__ == "__main__":
    main()
