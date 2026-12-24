import ctypes
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(ROOT, "AccountManager.py")
ICON = os.path.join(ROOT, "icon.ico")
OUT_DIR = os.path.join(ROOT, "installer")
JSON_PATH = os.path.join(OUT_DIR, "updater.json")
EXE_NAME = "AccountManager.exe"


def build_exe():
    if not os.path.isfile(ICON):
        raise SystemExit("icon.ico was not found next to build_release.py")
    work = os.path.join(tempfile.gettempdir(), "pi_build")    # temporary files stay outside the project
    subprocess.run([sys.executable, "-m", "PyInstaller", "--onefile", "--noconsole", "--uac-admin", "-y",
                    "--icon", ICON, "--add-data", ICON + os.pathsep + ".", "--name", "AccountManager",
                    "--distpath", OUT_DIR, "--workpath", work, "--specpath", work, SOURCE], check=True, cwd=ROOT)
    return os.path.join(OUT_DIR, EXE_NAME)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_updater(version, date, notes, exe_path):
    data = {}
    if os.path.isfile(JSON_PATH):
        with open(JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    data["name"] = "Account Manager"
    data["version"] = version
    data["date"] = date
    data.setdefault("download", "https://github.com/Fishka132312/Roblox-Account-Manager/raw/main/installer/AccountManager.zip")
    data["exe_sha256"] = sha256_of(exe_path)
    data["changelog"] = notes
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_version():
    # one higher than the newest of: the number in the source and the one in updater.json
    with open(SOURCE, "r", encoding="utf-8") as f:
        found = [re.search(r'^APP_VERSION = "([\d.]+)"', f.read(), re.M).group(1)]
    if os.path.isfile(JSON_PATH):
        with open(JSON_PATH, "r", encoding="utf-8") as f:
            found.append(json.load(f).get("version", "0"))
    parts = max([int(n) for n in v.split(".")] for v in found)
    parts[-1] += 1
    return ".".join(map(str, parts))


def set_version(version, date):
    with open(SOURCE, "r", encoding="utf-8", newline="") as f:
        text = f.read()
    new = re.sub(r'^APP_VERSION = "[\d.]+"', 'APP_VERSION = "%s"' % version, text, count=1, flags=re.M)
    new = re.sub(r'^APP_DATE = "[\d.]*"', 'APP_DATE = "%s"' % date, new, count=1, flags=re.M)
    with open(SOURCE, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    return text


def main():
    # python build_release.py ["what changed" ...]   the version goes up by itself
    # python build_release.py 2.0.0 ["what changed"]  or set it yourself
    args = sys.argv[1:]
    version = args.pop(0) if args and re.fullmatch(r"\d+(\.\d+)+", args[0]) else next_version()
    notes = args
    date = datetime.date.today().strftime("%d.%m.%Y")
    old_source = set_version(version, date)
    try:
        exe_path = build_exe()
    except BaseException:
        with open(SOURCE, "w", encoding="utf-8", newline="") as f:
            f.write(old_source)    # nothing was built, keep the old number
        raise
    write_updater(version, date, notes, exe_path)
    size_mb = os.path.getsize(exe_path) / 1048576
    ctypes.windll.user32.MessageBoxW(0, "Release %s is ready.\nExe: %.1f MB\nCommit and push the installer folder, GitHub will build the zip." % (version, size_mb),
                                     "Account Manager", 0x40)


if __name__ == "__main__":
    main()
