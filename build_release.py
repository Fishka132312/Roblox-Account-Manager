import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(ROOT, "AccountManager.py")
ICON = os.path.join(ROOT, "icon.ico")
OUT_DIR = os.path.join(ROOT, "installer")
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


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_updater(version, notes, exe_path):
    data = {}
    if os.path.isfile(JSON_PATH):
        with open(JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    data["name"] = "Account Manager"
    data["version"] = version
    data.setdefault("download", "https://github.com/Fishka132312/Roblox-Account-Manager/raw/main/installer/AccountManager.zip")
    data["exe_sha256"] = sha256_of(exe_path)
    data["changelog"] = notes or data.get("changelog", [])
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python build_release.py VERSION [changelog line] [changelog line] ...")
    version, notes = sys.argv[1], sys.argv[2:]
    exe_path = build_exe()
    os.makedirs(OUT_DIR, exist_ok=True)
    release_path = shutil.copy2(exe_path, os.path.join(OUT_DIR, EXE_NAME))
    write_updater(version, notes, release_path)
    shutil.rmtree(os.path.join(ROOT, "build"), ignore_errors=True)
    size_mb = os.path.getsize(release_path) / 1048576
    ctypes.windll.user32.MessageBoxW(0, "Release %s is ready.\nExe: %.1f MB\nCommit and push the installer folder, GitHub will build the zip." % (version, size_mb),
                                     "Account Manager", 0x40)


if __name__ == "__main__":
    main()
