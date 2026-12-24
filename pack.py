import datetime
import hashlib
import json
import os
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(ROOT, "installer")
EXE_PATH = os.path.join(OUT_DIR, "AccountManager.exe")
ZIP_PATH = os.path.join(OUT_DIR, "AccountManager.zip")
JSON_PATH = os.path.join(OUT_DIR, "updater.json")


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def bump(version):
    parts = version.split(".")
    parts[-1] = str(int(parts[-1]) + 1)
    return ".".join(parts)


def main():
    # Fixed timestamp: the same exe always gives the same zip
    info = zipfile.ZipInfo("AccountManager/AccountManager.exe", date_time=(2020, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    with open(EXE_PATH, "rb") as f, zipfile.ZipFile(ZIP_PATH, "w") as z:
        z.writestr(info, f.read())

    with open(JSON_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    exe_hash = sha256_of(EXE_PATH)
    # A new exe uploaded without a new version number: raise the last number
    if data.get("exe_sha256") not in (None, exe_hash):
        data["version"] = bump(data["version"])
        data["date"] = datetime.date.today().strftime("%d.%m.%Y")
    data["exe_sha256"] = exe_hash
    data["sha256"] = sha256_of(ZIP_PATH)
    data["size"] = os.path.getsize(ZIP_PATH)
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
