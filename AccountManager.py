# Account Manager by fi6ka. Copyright (C) 2026 fi6ka. Licensed under GPL-3.0, see LICENSE.
import base64
import colorsys
import ctypes
import datetime as _dt
import glob
import hashlib
import json
import math
import os
import queue
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import io
import traceback
import urllib.parse
import uuid
from collections import deque
from ctypes import wintypes
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog, colorchooser
from tkinter import font as tkfont

import requests

try:
    import psutil
except ImportError:
    psutil = None

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None

BASE_DIR = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
APP_DIR = os.path.join(BASE_DIR, "RobloxMultiData")


def resource_path(name):
    # bundled file inside the onefile exe (sys._MEIPASS), else next to the exe / script
    p = os.path.join(getattr(sys, "_MEIPASS", BASE_DIR), name)
    return p if os.path.isfile(p) else os.path.join(BASE_DIR, name)


try:
    import pystray
except Exception:
    pystray = None
COOKIES_DIR = os.path.join(APP_DIR, "cookies")
ACCOUNTS_FILE = os.path.join(APP_DIR, "accounts.json")
LOGIN_LOG = os.path.join(APP_DIR, "login_error.log")
APP_TITLE = "Account Manager"
APP_VERSION = "1.0.6"    # raised by build_release.py
SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")
STATS_FILE = os.path.join(APP_DIR, "sessions.json")
PRESET_IMG_DIR = os.path.join(APP_DIR, "preset_images")
ROBLOX_EXE = "RobloxPlayerBeta.exe"

BG = "#0b0d12"
BG2 = "#11141b"
BG3 = "#171b24"
FG = "#e9ecf3"
FG_DIM = "#8a91a6"
ACCENT = "#5b8cff"
ACCENT_TXT = "#a9c0ff"
ACCENT2 = "#7d9eff"
PINK = "#f472b6"
AMBER = "#f2b134"
ORANGE = "#f2843a"
TEAL = "#2dd4bf"
GREEN = "#35c46f"
BLUE = "#6ea8ff"
RED = "#f07a82"
OK_GREEN = "#35c46f"
GRAY_TXT = "#a4abbd"
GRAY_RING = "#596176"
GRAY_TINT = "#8b92a6"
BAD_RED = "#e5484d"
BORDER = "#262c39"
CARD_SEL = "#172338"
GRAD_A = "#4f7ae0"
GRAD_B = "#4f7ae0"

K32 = ctypes.WinDLL("kernel32", use_last_error=True)
K32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
K32.CreateMutexW.restype = ctypes.c_void_p
K32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
K32.CreateEventW.restype = ctypes.c_void_p
K32.WaitForSingleObject.argtypes = [ctypes.c_void_p, wintypes.DWORD]
K32.WaitForSingleObject.restype = wintypes.DWORD
K32.SetEvent.argtypes = [ctypes.c_void_p]
K32.ResetEvent.argtypes = [ctypes.c_void_p]
K32.CloseHandle.argtypes = [ctypes.c_void_p]
K32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p
]
K32.CreateFileW.restype = ctypes.c_void_p
INVALID_HANDLE = ctypes.c_void_p(-1).value
COOKIES_DAT = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Roblox", "LocalStorage", "RobloxCookies.dat")

ERROR_ALREADY_EXISTS = 183
NO_WINDOW = 0x08000000

JS_GET_PASSWORD = (
    "(function(){var e=document.querySelectorAll('input[type=password]');"
    "for(var i=0;i<e.length;i++){if(e[i].value){return e[i].value;}}return '';})()"
)

JS_FILL_USER = (
    "(function(u){var e=document.getElementById('login-username')||document.querySelector('input[name=username]');"
    "if(!e){return '';}var s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;"
    "s.call(e,u);e.dispatchEvent(new Event('input',{bubbles:true}));return 'done';})(%s)"
)

PRESENCE_LABELS = {0: ("Offline", FG_DIM), 1: ("Online", BLUE), 2: ("In game", GREEN), 3: ("In studio", ACCENT_TXT)}


class Multi:
    # Owns Roblox singleton objects; active only if nobody else (a running Roblox) owned them first
    def __init__(self):
        self.mutex = None
        self.event = None
        self.cookie_lock = None
        self.active = False

    def lock_cookies(self):
        # Deny writes to the shared Roblox cookie file so new clients do not log out the old ones
        if not os.path.exists(COOKIES_DAT):
            return
        h = K32.CreateFileW(COOKIES_DAT, 0x80000000, 1, None, 3, 0x80, None)
        if h and h != INVALID_HANDLE:
            self.cookie_lock = h

    def start(self):
        self.stop()
        self.mutex = K32.CreateMutexW(None, True, "ROBLOX_singletonMutex")
        already = ctypes.get_last_error() == ERROR_ALREADY_EXISTS
        self.event = K32.CreateEventW(None, True, False, "ROBLOX_singletonEvent")
        self.active = bool(self.mutex) and not already
        if self.active:
            self.lock_cookies()
        else:
            self.stop()
        return self.active

    def stop(self):
        for h in (self.mutex, self.event, self.cookie_lock):
            if h:
                K32.CloseHandle(h)
        self.mutex = None
        self.event = None
        self.cookie_lock = None
        self.active = False


def kill_roblox():
    subprocess.run(["taskkill", "/F", "/IM", ROBLOX_EXE], capture_output=True, creationflags=NO_WINDOW)


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def dpapi(data, protect):
    # Windows DPAPI: data can be decrypted only by this Windows user
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise OSError("DPAPI failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def enc_text(text):
    if not text:
        return ""
    return base64.b64encode(dpapi(text.encode("utf-8"), True)).decode("ascii")


def dec_text(text):
    if not text:
        return ""
    try:
        return dpapi(base64.b64decode(text), False).decode("utf-8")
    except Exception:
        return ""


def take_over_previous():
    # New instance asks the previous manager to close, then waits until its lock is free
    quit_evt = K32.CreateEventW(None, True, False, "RobloxMultiManagerQuit")
    lock = K32.CreateMutexW(None, False, "RobloxMultiManagerLock")
    if not quit_evt or not lock:
        raise RuntimeError("Another copy runs as administrator and cannot be closed from here. Close it first.")
    if K32.WaitForSingleObject(lock, 0) not in (0, 0x80):
        K32.SetEvent(quit_evt)
        if K32.WaitForSingleObject(lock, 15000) not in (0, 0x80):
            raise RuntimeError("Previous instance did not close")
    K32.ResetEvent(quit_evt)
    return quit_evt, lock


def load_accounts():
    if not os.path.exists(ACCOUNTS_FILE):
        return []
    try:
        with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def save_accounts(accounts):
    os.makedirs(APP_DIR, exist_ok=True)
    with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
        json.dump(accounts, f, ensure_ascii=False, indent=2)


def save_cookie(user_id, cookie):
    os.makedirs(COOKIES_DIR, exist_ok=True)
    with open(os.path.join(COOKIES_DIR, "%s.bin" % user_id), "wb") as f:
        f.write(dpapi(cookie.encode("utf-8"), True))


def load_cookie(user_id):
    with open(os.path.join(COOKIES_DIR, "%s.bin" % user_id), "rb") as f:
        return dpapi(f.read(), False).decode("utf-8")


def delete_cookie(user_id):
    path = os.path.join(COOKIES_DIR, "%s.bin" % user_id)
    if os.path.exists(path):
        os.remove(path)


def make_session(cookie):
    s = requests.Session()
    s.cookies.set(".ROBLOSECURITY", cookie.strip().strip('"'), domain=".roblox.com")
    s.headers["User-Agent"] = "Mozilla/5.0"
    s.headers["Accept"] = "application/json"
    return s


def get_user(cookie):
    r = make_session(cookie).get("https://users.roblox.com/v1/users/authenticated", timeout=15)
    if r.status_code != 200:
        raise RuntimeError("HTTP %d: %s" % (r.status_code, r.text[:200]))
    d = r.json()
    return d["id"], d["name"]


def post_with_csrf(session, url, body, timeout=15):
    headers = {"Referer": "https://www.roblox.com/", "Origin": "https://www.roblox.com"}
    r = session.post(url, json=body, headers=headers, timeout=timeout)
    token = r.headers.get("x-csrf-token")
    if token:
        headers["x-csrf-token"] = token
        r = session.post(url, json=body, headers=headers, timeout=timeout)
    return r


def get_ticket(cookie):
    s = make_session(cookie)
    r = None
    for _ in range(3):
        r = post_with_csrf(s, "https://auth.roblox.com/v1/authentication-ticket", {})
        ticket = r.headers.get("rbx-authentication-ticket")
        if ticket:
            return ticket
        if r.status_code != 403:
            break
    raise RuntimeError("No auth ticket: HTTP %d %s" % (r.status_code, r.text[:150]))


def fetch_presence(cookie, user_ids):
    if not cookie or not user_ids:
        return {}
    s = make_session(cookie)
    r = post_with_csrf(s, "https://presence.roblox.com/v1/presence/users", {"userIds": user_ids})
    if r.status_code != 200:
        return {}
    return {p["userId"]: p.get("userPresenceType", 0) for p in r.json().get("userPresences", [])}


def fetch_presence_full(cookie, user_ids):
    # uid -> {"type": presence type, "place": root place id or None, "game": game name or ""}
    if not cookie or not user_ids:
        return {}
    s = make_session(cookie)
    r = post_with_csrf(s, "https://presence.roblox.com/v1/presence/users", {"userIds": user_ids})
    if r.status_code != 200:
        return {}
    out = {}
    for p in r.json().get("userPresences", []):
        t = p.get("userPresenceType", 0)
        out[p["userId"]] = {
            "type": t, "place": p.get("rootPlaceId") or p.get("placeId"),
            "game": (p.get("lastLocation") or "") if t == 2 else "",
        }
    return out


def fetch_avatar_urls(user_ids):
    if not user_ids:
        return {}
    ids = ",".join(str(i) for i in user_ids)
    url = "https://thumbnails.roblox.com/v1/users/avatar-headshot?userIds=%s&size=48x48&format=Png&isCircular=true" % ids
    r = requests.get(url, timeout=15)
    if r.status_code != 200:
        return {}
    return {d["targetId"]: d["imageUrl"] for d in r.json().get("data", []) if d.get("imageUrl")}


def user_id_by_name(name):
    r = requests.post(
        "https://users.roblox.com/v1/usernames/users",
        json={"usernames": [name], "excludeBannedUsers": False},
        timeout=15,
    )
    data = r.json().get("data", [])
    if not data:
        raise RuntimeError("User not found: %s" % name)
    return data[0]["id"]


UA = {"User-Agent": "Mozilla/5.0"}
FONT = ("Segoe UI", 9)
FONT_B = ("Segoe UI", 9, "bold")
FONT_S = ("Segoe UI", 8)
FONT_H = ("Segoe UI Semibold", 17)
FONT_BIG = ("Segoe UI", 13, "bold")
MONO = ("Consolas", 9)
PRIORITIES = {"Idle": "Idle", "Below normal": "BelowNormal", "Normal": "Normal", "Above normal": "AboveNormal"}
DEFAULT_SETTINGS = {
    "opts": {},
    "delay": 8, "recent_places": [], "presets": [], "priority": "Normal",
    "auto_priority": False, "antiafk": False, "afk_minutes": 10, "columns": 3,
    "accent": "#5b8cff",
}


# ---------------------------------------------------------------- auto update (GitHub)
UPDATE_REPO = "Fishka132312/Roblox-Account-Manager"
UPDATE_JSON_URL = "https://raw.githubusercontent.com/%s/main/installer/updater.json" % UPDATE_REPO
UPDATE_EXE_URL = "https://github.com/%s/raw/main/installer/AccountManager.exe" % UPDATE_REPO


UPDATE_CHECK_EVERY = 60    # seconds between checks while the app is open


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def version_tuple(v):
    return tuple(int(n) for n in re.findall(r"\d+", str(v)))


def fetch_update_info():
    r = requests.get(UPDATE_JSON_URL, timeout=15)
    r.raise_for_status()
    info = r.json()
    if not info.get("exe_sha256"):
        raise ValueError("updater.json has no exe_sha256")
    return info


def download_update(sha256, dest, progress):
    r = requests.get(UPDATE_EXE_URL, stream=True, timeout=(10, 60))
    r.raise_for_status()
    total, done, last = int(r.headers.get("content-length") or 0), 0, -1
    h = hashlib.sha256()
    with open(dest, "wb") as f:
        for chunk in r.iter_content(1 << 18):
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            pct = done * 100 // total if total else 0
            if pct != last:
                last = pct
                progress(pct)
    if h.hexdigest() != sha256:
        raise ValueError("The downloaded file does not match updater.json. Try again in a few minutes.")


def swap_exe(exe, new):
    # Windows lets a running exe be renamed, but not overwritten
    old = "%s.%d.old" % (exe, int(time.time()))
    os.replace(exe, old)
    try:
        os.replace(new, exe)
    except OSError:
        os.replace(old, exe)
        raise


def remove_old_exes():
    if not getattr(sys, "frozen", False):
        return
    for path in glob.glob(glob.escape(sys.executable) + ".*.old"):
        try:
            os.remove(path)
        except OSError:
            pass    # still in use, removed at a later start


# ---------------------------------------------------------------- settings
def load_settings():
    data = dict(DEFAULT_SETTINGS)
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data.update(json.load(f))
    except (OSError, ValueError):
        pass
    return data


_SAVE_LOCK = threading.Lock()


def save_settings(data):
    os.makedirs(APP_DIR, exist_ok=True)
    txt = None
    for _ in range(5):
        try:
            txt = json.dumps(data, ensure_ascii=False, indent=2)
            break
        except RuntimeError:    # dict changed in another thread while dumping
            time.sleep(0.05)
    if txt is None:
        return
    with _SAVE_LOCK:
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(txt)
        os.replace(tmp, SETTINGS_FILE)


# ---------------------------------------------------------------- roblox api
def get_user_full(cookie):
    r = make_session(cookie).get("https://users.roblox.com/v1/users/authenticated", timeout=15)
    if r.status_code != 200:
        raise RuntimeError("HTTP %d: %s" % (r.status_code, r.text[:120]))
    d = r.json()
    return d["id"], d["name"], d.get("displayName") or d["name"]


def parse_place(text):
    text = (text or "").strip()
    if text.isdigit():
        return text
    m = re.search(r"/games/(\d+)", text)
    if m:
        return m.group(1)
    raise RuntimeError("Enter a Place ID or a game link")


def fetch_servers(place, limit=50, order="Desc"):
    # Roblox returns the servers already sorted: Desc = fullest first, Asc = emptiest first
    r = requests.get(
        "https://games.roblox.com/v1/games/%s/servers/Public" % place,
        params={"sortOrder": order, "limit": limit, "excludeFullGames": "true"},
        headers=UA, timeout=15,
    )
    if r.status_code == 429:
        raise RuntimeError("Roblox rate limit, try again in a few seconds")
    if r.status_code != 200:
        raise RuntimeError("Server list failed: HTTP %d" % r.status_code)
    return r.json().get("data", [])


def random_server(place):
    servers = [s for s in fetch_servers(place) if s.get("playing", 0) < s.get("maxPlayers", 1)]
    if not servers:
        raise RuntimeError("No public servers found for this place")
    return random.choice(servers)


def game_name(place):
    try:
        uni = requests.get("https://apis.roblox.com/universes/v1/places/%s/universe" % place, headers=UA, timeout=10).json()["universeId"]
        data = requests.get("https://games.roblox.com/v1/games", params={"universeIds": uni}, headers=UA, timeout=10).json()["data"]
        return data[0]["name"]
    except Exception:
        return None


def search_games(query):
    r = requests.get(
        "https://apis.roblox.com/search-api/omni-search",
        params={"searchQuery": query, "pageToken": "", "sessionId": str(uuid.uuid4()), "pageType": "all"},
        headers=UA, timeout=15,
    )
    if r.status_code != 200:
        raise RuntimeError("Search failed: HTTP %d" % r.status_code)
    out, seen = [], set()
    for group in r.json().get("searchResults", []):
        for c in group.get("contents", []):
            pid = c.get("rootPlaceId")
            if pid and c.get("name") and pid not in seen:
                seen.add(pid)
                out.append({
                    "name": c["name"], "place": str(pid), "universe": c.get("universeId"),
                    "players": c.get("playerCount"), "up": c.get("totalUpVotes"), "down": c.get("totalDownVotes"),
                })
    return out


def fetch_game_icons(universe_ids):
    # universe id -> icon url (batches of 50)
    ids = [str(i) for i in dict.fromkeys(universe_ids) if i]
    out = {}
    for i in range(0, len(ids), 50):
        r = requests.get(
            "https://thumbnails.roblox.com/v1/games/icons",
            params={"universeIds": ",".join(ids[i:i + 50]), "returnPolicy": "PlaceHolder",
                    "size": "256x256", "format": "Png", "isCircular": "false"},
            headers=UA, timeout=15,
        )
        if r.status_code != 200:
            continue
        for d in r.json().get("data", []):
            if d.get("imageUrl"):
                out[str(d["targetId"])] = d["imageUrl"]
    return out


def fetch_place_info(place):
    # place id -> (game name, icon url); a part is None when Roblox does not tell
    try:
        uni = requests.get("https://apis.roblox.com/universes/v1/places/%s/universe" % place,
                           headers=UA, timeout=10).json()["universeId"]
    except Exception:
        return None, None
    name = url = None
    try:
        name = requests.get("https://games.roblox.com/v1/games", params={"universeIds": uni},
                            headers=UA, timeout=10).json()["data"][0]["name"]
    except Exception:
        pass
    try:
        url = fetch_game_icons([uni]).get(str(uni))
    except Exception:
        pass
    return name, url


def resolve_launch(mode, place_text, job, private, player):
    # Returns (launcher params, description, place id or None). Network lookups happen once per launch sequence.
    if mode == "game":
        place = parse_place(place_text)
        return {"request": "RequestGame", "placeId": place}, "place %s" % place, place
    if mode == "server":
        place = parse_place(place_text)
        job = job.strip()
        if not job:
            job = random_server(place)["id"]
        return {"request": "RequestGameJob", "placeId": place, "gameId": job}, "place %s / server %s" % (place, job), place
    if mode == "private":
        link = private.strip()
        pm = re.search(r"/games/(\d+)", link)
        cm = re.search(r"privateServerLinkCode=([^&]+)", link)
        if not pm or not cm:
            raise RuntimeError("Bad private server link (need .../games/ID?privateServerLinkCode=...)")
        return {"request": "RequestPrivateGame", "placeId": pm.group(1), "linkCode": cm.group(1)}, "private server, place %s" % pm.group(1), pm.group(1)
    if mode == "player":
        if not player.strip():
            raise RuntimeError("Enter a username to follow")
        uid = user_id_by_name(player.strip())
        return {"request": "RequestFollowUser", "userId": str(uid)}, "following %s" % player.strip(), None
    raise RuntimeError("Unknown mode")


def find_player_exe():
    # Newest installed RobloxPlayerBeta.exe; launching it directly skips the bootstrapper that closes running clients
    roots = [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Roblox", "Versions"),
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Roblox", "Versions"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Roblox", "Versions"),
    ]
    best = None
    for root in roots:
        if not os.path.isdir(root):
            continue
        for d in os.listdir(root):
            exe = os.path.join(root, d, ROBLOX_EXE)
            if os.path.isfile(exe) and (best is None or os.path.getmtime(exe) > os.path.getmtime(best)):
                best = exe
    return best


def launch_account(cookie, params, method="exe", flags=0):
    # Returns (method, Popen or None)
    ticket = get_ticket(cookie)
    tracker = str(random.randint(10 ** 10, 10 ** 11 - 1))
    params = dict(params)
    params["browserTrackerId"] = tracker
    params["isPlayTogetherGame"] = "false"
    launcher = "https://assetgame.roblox.com/game/PlaceLauncher.ashx?" + urllib.parse.urlencode(params)
    exe = find_player_exe() if method == "exe" else None
    if exe:
        proc = subprocess.Popen(
            [
                exe, "--app", "-t", ticket, "-j", launcher, "-b", tracker,
                "--launchtime=%d" % int(time.time() * 1000), "--rloc", "en_us", "--gloc", "en_us",
            ],
            cwd=os.path.dirname(exe), creationflags=flags,
        )
        return "exe", proc
    uri = (
        "roblox-player:1+launchmode:play+gameinfo:%s+launchtime:%d+placelauncherurl:%s"
        "+browsertrackerid:%s+robloxLocale:en_us+gameLocale:en_us+channel:+LaunchExp:InApp"
        % (ticket, int(time.time() * 1000), urllib.parse.quote(launcher, safe=""), tracker)
    )
    os.startfile(uri)
    return "protocol", None


# ---------------------------------------------------------------- process stats / windows
_PS = {}


def collect_stats():
    # {pid: (cpu_percent or None, memory_mb)} for every running Roblox client
    res = {}
    if psutil:
        seen = set()
        for p in psutil.process_iter(["name"]):
            if (p.info.get("name") or "").lower() != ROBLOX_EXE.lower():
                continue
            seen.add(p.pid)
            try:
                proc = _PS.setdefault(p.pid, p)
                cpu = proc.cpu_percent(None) / (psutil.cpu_count() or 1)
                res[p.pid] = (cpu, proc.memory_info().rss / 1048576.0)
            except Exception:
                pass
        for pid in list(_PS):
            if pid not in seen:
                _PS.pop(pid, None)
        return res
    out = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq " + ROBLOX_EXE, "/FO", "CSV", "/NH"],
        capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW,
    ).stdout
    for line in out.splitlines():
        parts = [x.strip('"') for x in line.split('","')]
        if len(parts) >= 5 and parts[0].lower() == ROBLOX_EXE.lower():
            try:
                res[int(parts[1])] = (None, int(re.sub(r"\D", "", parts[4])) / 1024.0)
            except ValueError:
                pass
    return res


def find_roblox_windows(pids):
    user32 = ctypes.windll.user32
    wins = []
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lp):
        if user32.IsWindowVisible(hwnd):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids:
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, buf, 256)
                if buf.value:
                    wins.append(hwnd)
        return True

    user32.EnumWindows(enum_proc(cb), 0)
    return wins


# ---------------------------------------------------------------- live window preview (Monitor tab)
MON_PREV_W, MON_PREV_H = 348, 110   # preview area inside a monitor card
MON_HIST = 90                       # samples kept for the sparklines (2 s each)

_GDI = ctypes.WinDLL("gdi32", use_last_error=True)
_U32 = ctypes.WinDLL("user32", use_last_error=True)
_VP = ctypes.c_void_p
_GDI.CreateCompatibleDC.argtypes = [_VP]
_GDI.CreateCompatibleDC.restype = _VP
_GDI.CreateCompatibleBitmap.argtypes = [_VP, ctypes.c_int, ctypes.c_int]
_GDI.CreateCompatibleBitmap.restype = _VP
_GDI.SelectObject.argtypes = [_VP, _VP]
_GDI.SelectObject.restype = _VP
_GDI.DeleteObject.argtypes = [_VP]
_GDI.DeleteDC.argtypes = [_VP]
_GDI.SetStretchBltMode.argtypes = [_VP, ctypes.c_int]
_GDI.StretchBlt.argtypes = [_VP, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                            _VP, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
_GDI.GetDIBits.argtypes = [_VP, _VP, ctypes.c_uint, ctypes.c_uint, _VP, _VP, ctypes.c_uint]
_U32.GetWindowDC.argtypes = [_VP]
_U32.GetWindowDC.restype = _VP
_U32.ReleaseDC.argtypes = [_VP, _VP]
_U32.PrintWindow.argtypes = [_VP, _VP, wintypes.UINT]
_U32.IsIconic.argtypes = [_VP]
_U32.GetWindowRect.argtypes = [_VP, _VP]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]


def find_window_map(pids):
    # {pid: hwnd} - the biggest visible titled window of every given process
    user32 = ctypes.windll.user32
    best = {}
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lp):
        if user32.IsWindowVisible(hwnd):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids:
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, buf, 256)
                if buf.value:
                    rc = wintypes.RECT()
                    user32.GetWindowRect(hwnd, ctypes.byref(rc))
                    area = max(0, rc.right - rc.left) * max(0, rc.bottom - rc.top)
                    if area >= best.get(pid.value, (-1, None))[0]:
                        best[pid.value] = (area, hwnd)
        return True

    user32.EnumWindows(enum_proc(cb), 0)
    return {pid: v[1] for pid, v in best.items()}


def capture_window(hwnd, max_w=MON_PREV_W, max_h=MON_PREV_H):
    # Screenshot of what the game window currently shows (works even if it is covered by other windows).
    # Returns a small PIL image, or None (minimized / failed - the caller keeps the previous frame).
    if Image is None or not hwnd or _U32.IsIconic(hwnd):
        return None
    rc = wintypes.RECT()
    if not _U32.GetWindowRect(hwnd, ctypes.byref(rc)):
        return None
    w, h = rc.right - rc.left, rc.bottom - rc.top
    if w < 50 or h < 50:
        return None
    scale = min(max_w / float(w), max_h / float(h), 1.0)
    tw, th = max(1, int(w * scale)), max(1, int(h * scale))
    src = _U32.GetWindowDC(hwnd)
    if not src:
        return None
    full_dc = full_bmp = full_old = small_dc = small_bmp = small_old = None
    try:
        full_dc = _GDI.CreateCompatibleDC(src)
        full_bmp = _GDI.CreateCompatibleBitmap(src, w, h)
        full_old = _GDI.SelectObject(full_dc, full_bmp)
        if not _U32.PrintWindow(hwnd, full_dc, 2):      # 2 = PW_RENDERFULLCONTENT (DirectX/GPU windows)
            return None
        small_dc = _GDI.CreateCompatibleDC(src)
        small_bmp = _GDI.CreateCompatibleBitmap(src, tw, th)
        small_old = _GDI.SelectObject(small_dc, small_bmp)
        _GDI.SetStretchBltMode(small_dc, 4)             # HALFTONE = good downscaling
        _GDI.StretchBlt(small_dc, 0, 0, tw, th, full_dc, 0, 0, w, h, 0x00CC0020)
        bi = BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount = tw, -th, 1, 32
        buf = ctypes.create_string_buffer(tw * th * 4)
        got = _GDI.GetDIBits(small_dc, small_bmp, 0, th, buf, ctypes.byref(bi), 0)
        if not got:
            return None
        return Image.frombuffer("RGBA", (tw, th), buf, "raw", "BGRA", 0, 1).convert("RGB")
    except Exception:
        return None
    finally:
        if full_dc:
            if full_old:
                _GDI.SelectObject(full_dc, full_old)
            _GDI.DeleteDC(full_dc)
        if full_bmp:
            _GDI.DeleteObject(full_bmp)
        if small_dc:
            if small_old:
                _GDI.SelectObject(small_dc, small_old)
            _GDI.DeleteDC(small_dc)
        if small_bmp:
            _GDI.DeleteObject(small_bmp)
        _U32.ReleaseDC(hwnd, src)


# ---------------------------------------------------------------- window layout engine (Layout tab)
LAYOUT_DEFAULTS = {
    "monitor": 0, "cols": 0, "gap": 0, "margin": 0,
    "size_mode": "fit", "w": 640, "h": 360,
    "stretch_last": True, "borderless": True, "bypass_min": True, "full_monitor": False,
    "auto_capture": False, "wait_ms": 1500, "hotkeys": False, "live_apply": True, "keep_layout": True, "hide_covered": False,
}
WS_CAPTION, WS_THICKFRAME = 0x00C00000, 0x00040000
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 0x1, 0x2, 0x4, 0x10
SWP_FRAMECHANGED, SWP_NOSENDCHANGING = 0x20, 0x400

_WU = ctypes.WinDLL("user32", use_last_error=True)
_WU.GetWindowLongW.argtypes = [_VP, ctypes.c_int]
_WU.GetWindowLongW.restype = ctypes.c_long
_WU.SetWindowLongW.argtypes = [_VP, ctypes.c_int, ctypes.c_long]
_WU.SetWindowLongW.restype = ctypes.c_long
_WU.SetWindowPos.argtypes = [_VP, _VP, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
_WU.SetWindowPos.restype = wintypes.BOOL
_WU.GetWindowRect.argtypes = [_VP, ctypes.POINTER(wintypes.RECT)]
_WU.MoveWindow.argtypes = [_VP, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL]
_WU.ShowWindow.argtypes = [_VP, ctypes.c_int]
_WU.WindowFromPoint.argtypes = [wintypes.POINT]
_WU.WindowFromPoint.restype = _VP
_WU.GetAncestor.argtypes = [_VP, wintypes.UINT]
_WU.GetAncestor.restype = _VP
_WU.GetAsyncKeyState.argtypes = [ctypes.c_int]
_WU.GetAsyncKeyState.restype = ctypes.c_short
_WU.SetForegroundWindow.argtypes = [_VP]
_WU.GetForegroundWindow.restype = _VP
for _fn in (_WU.IsWindow, _WU.IsIconic, _WU.IsZoomed):
    _fn.argtypes = [_VP]
    _fn.restype = wintypes.BOOL
_WU.RegisterHotKey.argtypes = [_VP, ctypes.c_int, wintypes.UINT, wintypes.UINT]
_WU.RegisterHotKey.restype = wintypes.BOOL
_WU.UnregisterHotKey.argtypes = [_VP, ctypes.c_int]
_WU.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), _VP, wintypes.UINT, wintypes.UINT]
_WU.GetMessageW.restype = ctypes.c_int
_WU.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), _VP, wintypes.UINT, wintypes.UINT, wintypes.UINT]
_WU.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


def list_monitors():
    # primary first; each: rect / work = (l, t, r, b)
    mons = []
    proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, _VP, _VP, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(hmon, _hdc, _rc, _lp):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        if _WU.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            a, w = mi.rcMonitor, mi.rcWork
            mons.append(dict(rect=(a.left, a.top, a.right, a.bottom), work=(w.left, w.top, w.right, w.bottom),
                             w=a.right - a.left, h=a.bottom - a.top, primary=bool(mi.dwFlags & 1)))
        return True

    _WU.GetMonitorInfoW.argtypes = [_VP, ctypes.POINTER(MONITORINFO)]
    _WU.EnumDisplayMonitors.argtypes = [_VP, _VP, proc_t, wintypes.LPARAM]
    _WU.EnumDisplayMonitors(None, None, proc_t(cb), 0)
    if not mons:
        sw, sh = _WU.GetSystemMetrics(0), _WU.GetSystemMetrics(1)
        mons.append(dict(rect=(0, 0, sw, sh), work=(0, 0, sw, sh), w=sw, h=sh, primary=True))
    mons.sort(key=lambda m: not m["primary"])
    return mons


def auto_cols(n, aw, ah, gap):
    # column count that gives cells closest to 16:10, without too many empty cells
    best, best_score = 1, 1e18
    for c in range(1, n + 1):
        r = -(-n // c)
        cw, ch = (aw - gap * (c - 1)) / float(c), (ah - gap * (r - 1)) / float(r)
        if cw <= 0 or ch <= 0:
            continue
        score = abs(math.log((cw / ch) / 1.6)) + 0.5 * ((c * r - n) / float(c * r))
        if score < best_score:
            best, best_score = c, score
    return best


def compute_layout(n, area, cfg):
    # -> [(x, y, w, h)] for n windows inside area = (l, t, r, b)
    if n <= 0:
        return []
    l, t, r, b = area
    m, gap = cfg["margin"], cfg["gap"]
    l, t, r, b = l + m, t + m, r - m, b - m
    aw, ah = max(1, r - l), max(1, b - t)
    custom = cfg["size_mode"] == "custom"
    if custom:
        w, h = max(1, cfg["w"]), max(1, cfg["h"])
        cols = cfg["cols"] or max(1, (aw + gap) // (w + gap))
    else:
        cols = cfg["cols"] or auto_cols(n, aw, ah, gap)
    cols = max(1, min(cols, n))
    rows = -(-n // cols)
    if not custom:
        w, h = (aw - gap * (cols - 1)) / float(cols), (ah - gap * (rows - 1)) / float(rows)
        w, h = max(1, w), max(1, h)

    def step(count, size, avail):
        # spacing between cells; windows overlap evenly when they would not fit
        if count <= 1:
            return 0
        if (count - 1) * (size + gap) + size <= avail:
            return size + gap
        return max(0, (avail - size) / float(count - 1))

    sx, sy = step(cols, w, aw), step(rows, h, ah)
    out = []
    for i in range(n):
        rr, cc = divmod(i, cols)
        cw, x = w, l + cc * sx
        if not custom and cfg["stretch_last"] and rr == rows - 1:
            k = n - (rows - 1) * cols
            if k < cols:
                cw = (aw - gap * (k - 1)) / float(k)
                x = l + cc * (cw + gap)
        out.append((int(round(x)), int(round(t + rr * sy)), int(round(cw)), int(round(h))))
    return out


def pick_free_cells(area, cfg, busy, count):
    # custom size: cells for `count` windows, least covered by the `busy` rects (x, y, w, h) first
    l, t, r, b = area
    m, gap = cfg["margin"], cfg["gap"]
    aw, ah = max(1, r - l - 2 * m), max(1, b - t - 2 * m)
    w, h = max(1, cfg["w"]), max(1, cfg["h"])
    cols = cfg["cols"] or max(1, (aw + gap) // (w + gap))
    rows = max(1, (ah + gap) // (h + gap))
    cells = compute_layout(cols * rows, area, cfg)
    busy, out = list(busy), []
    for _ in range(count):
        best, best_cov = None, None
        for c in cells:
            if c in out:
                continue
            area_c = float(max(1, c[2] * c[3]))
            cov = 0.0
            for bx, by, bw, bh in busy:
                ix = min(c[0] + c[2], bx + bw) - max(c[0], bx)
                iy = min(c[1] + c[3], by + bh) - max(c[1], by)
                if ix > 0 and iy > 0:
                    cov += ix * iy / area_c
            if best_cov is None or cov < best_cov - 1e-9:
                best, best_cov = c, cov
        if best is None:
            best = cells[len(out) % len(cells)]
        out.append(best)
        busy.append(best)
    return out


def place_window(hwnd, rect, cfg, orig, keep_min=False):
    # move / resize one window -> (got_size, last_error); got_size is None when it matches what was asked.
    # keep_min: a minimized window is restored without taking the focus, moved, and minimized again
    was_icon = bool(_WU.IsWindow(hwnd) and _WU.IsIconic(hwnd))
    res = _place_window(hwnd, rect, cfg, orig, keep_min and was_icon)
    if keep_min and was_icon and _WU.IsWindow(hwnd):
        _WU.ShowWindow(hwnd, 7)          # SW_SHOWMINNOACTIVE
    return res


def _place_window(hwnd, rect, cfg, orig, soft=False):
    if not _WU.IsWindow(hwnd):
        return None, 0
    style = _WU.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
    orig.setdefault(hwnd, style)
    if _WU.IsIconic(hwnd) or _WU.IsZoomed(hwnd):
        _WU.ShowWindow(hwnd, 4 if soft else 9)       # SW_SHOWNOACTIVATE / SW_RESTORE
        style = _WU.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
    mask = WS_CAPTION | WS_THICKFRAME
    new = (style & ~mask) if cfg["borderless"] else ((style & ~mask) | (orig[hwnd] & mask))
    flags = SWP_NOZORDER | SWP_NOACTIVATE
    if new != style:
        _WU.SetWindowLongW(hwnd, -16, ctypes.c_long(new).value)
        flags |= SWP_FRAMECHANGED
    x, y, w, h = rect

    def size_now():
        rc = wintypes.RECT()
        _WU.GetWindowRect(hwnd, ctypes.byref(rc))
        return rc.right - rc.left, rc.bottom - rc.top

    ctypes.set_last_error(0)
    tries = []
    if cfg["bypass_min"]:
        tries.append(flags | SWP_NOSENDCHANGING)   # skips the WM_GETMINMAXINFO clamp
    tries.append(flags)
    err = 0
    for fl in tries:
        ctypes.set_last_error(0)
        ok = _WU.SetWindowPos(hwnd, None, x, y, w, h, fl)
        if not ok:
            err = ctypes.get_last_error()
        if size_now() == (w, h):
            return None, 0
    ctypes.set_last_error(0)
    _WU.MoveWindow(hwnd, x, y, w, h, True)           # last resort: plain MoveWindow
    err = err or ctypes.get_last_error()
    got = size_now()
    return (None if got == (w, h) else got), err


def window_is_covered(hwnd, n=8, ignore=None):
    # True when (almost) no point of a grid over the window shows this window (it is behind other windows)
    # windows listed in `ignore` (other Roblox windows) do not count as covering
    ignore = ignore or ()
    rc = wintypes.RECT()
    if not _WU.GetWindowRect(hwnd, ctypes.byref(rc)):
        return False
    w, h = rc.right - rc.left, rc.bottom - rc.top
    if w <= 0 or h <= 0:
        return False
    seen = 0
    for i in range(n):
        for j in range(n):
            pt = wintypes.POINT(rc.left + int(w * (i + 0.5) / n), rc.top + int(h * (j + 0.5) / n))
            top = _WU.WindowFromPoint(pt)
            if top:
                root_hwnd = _WU.GetAncestor(top, 2) or top
                if top == hwnd or root_hwnd == hwnd or root_hwnd in ignore:
                    seen += 1
    return seen <= n * n // 20


def focus_window(hwnd):
    if _WU.IsIconic(hwnd):
        _WU.ShowWindow(hwnd, 9)
    _WU.keybd_event(0x12, 0, 0, 0)       # a tap on Alt lets SetForegroundWindow through
    _WU.keybd_event(0x12, 0, 2, 0)
    _WU.SetForegroundWindow(hwnd)


class HotkeyThread(threading.Thread):
    # bindings: {id: (modifiers, vk, callback, label)}
    def __init__(self, bindings, log):
        threading.Thread.__init__(self, daemon=True)
        self.bindings, self.log, self.tid = bindings, log, None
        self.ready = threading.Event()

    def run(self):
        msg = wintypes.MSG()
        _WU.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)    # creates this thread's message queue
        self.tid = ctypes.windll.kernel32.GetCurrentThreadId()
        self.ready.set()
        failed = [b[3] for hid, b in self.bindings.items() if not _WU.RegisterHotKey(None, hid, b[0] | 0x4000, b[1])]
        if failed:
            self.log("Hotkey(s) already used by another program: %s" % ", ".join(failed))
        while _WU.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312 and msg.wParam in self.bindings:
                try:
                    self.bindings[msg.wParam][2]()
                except Exception:
                    traceback.print_exc()
        for hid in self.bindings:
            _WU.UnregisterHotKey(None, hid)

    def stop(self):
        if self.ready.wait(1) and self.tid:
            _WU.PostThreadMessageW(self.tid, 0x0012, 0, 0)


def _int(v, default, lo=0, hi=99999):
    try:
        return max(lo, min(hi, int(str(v).strip())))
    except (ValueError, TypeError):
        return default


def send_afk_key(pids):
    user32 = ctypes.windll.user32
    wins = find_roblox_windows(set(pids))
    for hwnd in wins:
        user32.PostMessageW(hwnd, 0x100, 0x20, 0x00390001)
        user32.PostMessageW(hwnd, 0x101, 0x20, 0xC0390001)
    return len(wins)


# ---------------------------------------------------------------- low-load mode (CPU cap, EcoQoS, priority)
_KT = ctypes.WinDLL("kernel32", use_last_error=True)
_KT.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_KT.OpenProcess.restype = ctypes.c_void_p
_KT.CloseHandle.argtypes = [ctypes.c_void_p]
_KT.SetPriorityClass.argtypes = [ctypes.c_void_p, wintypes.DWORD]
_KT.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_KT.CreateJobObjectW.restype = ctypes.c_void_p
_KT.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
_KT.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
try:
    _KT.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
except AttributeError:
    pass

PRIO_CLASS = {"Idle": 0x40, "BelowNormal": 0x4000, "Normal": 0x20, "AboveNormal": 0x8000}
PRIO_NAMES = {0x40: "Idle", 0x4000: "Below normal", 0x20: "Normal", 0x8000: "Above normal", 0x80: "High",
              0x100: "Realtime"}
_KT.GetPriorityClass.argtypes = [ctypes.c_void_p]
_KT.GetPriorityClass.restype = wintypes.DWORD


def prio_of(pid):
    # current priority class of a process, or None when Windows will not even let us look
    h = _KT.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    try:
        return _KT.GetPriorityClass(h) or None
    finally:
        _KT.CloseHandle(h)


def client_report(pid):
    h = _KT.OpenProcess(0x1000, False, pid)
    if not h:
        return "PID %d: cannot be inspected (Windows error %d)" % (pid, ctypes.get_last_error())
    try:
        cls = _KT.GetPriorityClass(h)
    finally:
        _KT.CloseHandle(h)
    w = _KT.OpenProcess(0x0200, False, pid)
    if w:
        _KT.CloseHandle(w)
        access = "settings can be changed"
        j = _KT.OpenProcess(0x0200 | 0x0100 | 0x0001, False, pid)
        if j:
            _KT.CloseHandle(j)
        else:
            access += ", but the CPU cap is refused (error %d)" % ctypes.get_last_error()
    else:
        access = "Windows REFUSES changes (error %d)" % ctypes.get_last_error()
    return "PID %d: priority %s, %s" % (pid, PRIO_NAMES.get(cls, "unknown"), access)


class _PowerThrottle(ctypes.Structure):
    _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]


class _CpuRate(ctypes.Structure):
    _fields_ = [("ControlFlags", wintypes.DWORD), ("CpuRate", wintypes.DWORD)]


class _MemPrio(ctypes.Structure):
    _fields_ = [("MemoryPriority", wintypes.ULONG)]


class Throttle:
    # Makes Roblox clients cheap: Idle priority, EcoQoS (efficiency cores, low clocks), low memory priority and
    # one hard CPU cap shared by all clients (a Windows job object, % of the whole CPU).
    def __init__(self):
        self.job = None
        self.job_rate = None
        self.done = {}
        self.touched = set()
        self.denied = set()
        self.in_job = set()
        self.first_seen = {}    # pid -> when we first saw the client
        self.last_apply = {}    # pid -> when settings were last (re)applied
        try:
            if is_admin():
                enable_privilege("SeDebugPrivilege")
        except Exception:
            pass

    def set_cap(self, pct):
        if not self.job:
            self.job = _KT.CreateJobObjectW(None, None)
        if not self.job:
            return False
        if self.job_rate != pct:
            info = _CpuRate(0x1 | 0x4, max(1, min(100, pct)) * 100)   # enabled + hard cap
            self.job_rate = pct if _KT.SetInformationJobObject(self.job, 15, ctypes.byref(info), ctypes.sizeof(info)) else None
        return self.job_rate == pct

    def uncap(self):
        if self.job and self.job_rate not in (None, 100):
            self.set_cap(100)

    def apply(self, pids, cfg):
        # returns (clients changed, clients where the CPU cap failed, clients where Windows refused a setting)
        prio = PRIO_CLASS[cfg.get("prio", "Idle")]
        sig = (cfg["cpu"], cfg["eco"], cfg["idle"], cfg["mem"], prio)
        changed = failed = denied = 0
        if cfg["cpu"] >= 100:
            self.uncap()
        capped = cfg["cpu"] < 100 and self.set_cap(cfg["cpu"])
        now = time.time()
        for pid in pids:
            self.first_seen.setdefault(pid, now)
            if self.done.get(pid) == sig:
                # Roblox resets its own priority / EcoQoS now and then, so every client is set again on every tick
                silent = True
            else:
                silent = False
            self.last_apply[pid] = now
            old = self.done.get(pid)
            can_job = True
            h = _KT.OpenProcess(0x0200 | 0x0100 | 0x0001 | 0x1000, False, pid)
            if not h:
                can_job = False
                h = _KT.OpenProcess(0x0200 | 0x1000, False, pid)
            if not h:
                denied += 1
                self.denied.add(pid)
                continue
            try:
                if old and old != sig:
                    # an option that was switched off gets reverted on this client
                    if old[1] and not cfg["eco"]:
                        st = _PowerThrottle(1, 0, 0)
                        _KT.SetProcessInformation(h, 4, ctypes.byref(st), ctypes.sizeof(st))
                    if old[3] and not cfg["mem"]:
                        mp = _MemPrio(5)
                        _KT.SetProcessInformation(h, 0, ctypes.byref(mp), ctypes.sizeof(mp))
                    if old[2] and not cfg["idle"]:
                        _KT.SetPriorityClass(h, 0x20)
                res = []
                if cfg["idle"]:
                    res.append(bool(_KT.SetPriorityClass(h, prio)))
                if cfg["eco"]:
                    st = _PowerThrottle(1, 1, 1)
                    res.append(bool(_KT.SetProcessInformation(h, 4, ctypes.byref(st), ctypes.sizeof(st))))
                if cfg["mem"]:
                    mp = _MemPrio(1)
                    res.append(bool(_KT.SetProcessInformation(h, 0, ctypes.byref(mp), ctypes.sizeof(mp))))
                if res and not any(res):
                    if not silent:
                        denied += 1
                    self.denied.add(pid)
                    continue
                if all(res):
                    self.denied.discard(pid)
                else:
                    if not silent:
                        denied += 1
                    self.denied.add(pid)
                if cfg["cpu"] < 100 and pid not in self.in_job:
                    if capped and can_job and _KT.AssignProcessToJobObject(self.job, h):
                        self.in_job.add(pid)
                    elif not silent:
                        failed += 1
                self.done[pid] = sig
                self.touched.add(pid)
                if not silent:
                    changed += 1
            finally:
                _KT.CloseHandle(h)
        alive = set(pids)
        for pid in list(self.done):
            if pid not in alive:
                self.done.pop(pid, None)
        for d in (self.first_seen, self.last_apply):
            for pid in list(d):
                if pid not in alive:
                    d.pop(pid, None)
        self.in_job &= alive
        self.denied &= alive
        return changed, failed, denied


def restore_clients(throttle, pids, label):
    # give the clients back to Windows: normal QoS and memory priority, chosen CPU priority
    alive = [p for p in pids if p in throttle.touched]
    cls = PRIO_CLASS.get(PRIORITIES.get(label, "Normal"), 0x20)
    for pid in alive:
        h = _KT.OpenProcess(0x0200 | 0x1000, False, pid)
        if not h:
            continue
        try:
            _KT.SetPriorityClass(h, cls)
            st = _PowerThrottle(1, 0, 0)    # system decides again
            _KT.SetProcessInformation(h, 4, ctypes.byref(st), ctypes.sizeof(st))
            mp = _MemPrio(5)                # normal memory priority
            _KT.SetProcessInformation(h, 0, ctypes.byref(mp), ctypes.sizeof(mp))
        finally:
            _KT.CloseHandle(h)
    throttle.touched.clear()
    throttle.done.clear()
    return len(alive)


def set_priority(pids, label):
    # returns how many clients really have the wanted priority afterwards
    if not pids:
        return 0
    cls = PRIORITIES.get(label, "Normal")
    left = []
    for p in pids:
        h = _KT.OpenProcess(0x0200, False, p)
        if h and _KT.SetPriorityClass(h, PRIO_CLASS.get(cls, 0x20)):
            _KT.CloseHandle(h)
            continue
        if h:
            _KT.CloseHandle(h)
        left.append(p)
    if left:
        script = ";".join(
            "(Get-Process -Id %d -ErrorAction SilentlyContinue).PriorityClass='%s'" % (p, cls) for p in left
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, creationflags=NO_WINDOW)
    return sum(1 for p in pids if prio_of(p) == PRIO_CLASS.get(cls, 0x20))


# ---------------------------------------------------------------- memory cleaning
class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class _TOKEN_PRIV(ctypes.Structure):
    _fields_ = [("Count", wintypes.DWORD), ("Luid", _LUID), ("Attributes", wintypes.DWORD)]


K32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
K32.OpenProcess.restype = ctypes.c_void_p


def ram_info():
    # (percent used, used GB, total GB, free bytes)
    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.dwMemoryLoad, (m.ullTotalPhys - m.ullAvailPhys) / 2.0 ** 30, m.ullTotalPhys / 2.0 ** 30, m.ullAvailPhys


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


_ADV = ctypes.WinDLL("advapi32", use_last_error=True)
_ADV.OpenProcessToken.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
_ADV.OpenProcessToken.restype = wintypes.BOOL
_ADV.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
_ADV.LookupPrivilegeValueW.restype = wintypes.BOOL
_ADV.AdjustTokenPrivileges.argtypes = [ctypes.c_void_p, wintypes.BOOL, ctypes.c_void_p, wintypes.DWORD,
                                       ctypes.c_void_p, ctypes.c_void_p]
_ADV.AdjustTokenPrivileges.restype = wintypes.BOOL
K32.GetCurrentProcess.restype = ctypes.c_void_p


def enable_privilege(name):
    # True only when the privilege is really enabled afterwards (ERROR_NOT_ALL_ASSIGNED counts as failure)
    tok = ctypes.c_void_p()
    if not _ADV.OpenProcessToken(K32.GetCurrentProcess(), 0x28, ctypes.byref(tok)):
        return False
    try:
        tp = _TOKEN_PRIV()
        tp.Count = 1
        if not _ADV.LookupPrivilegeValueW(None, name, ctypes.byref(tp.Luid)):
            return False
        tp.Attributes = 2  # SE_PRIVILEGE_ENABLED
        ctypes.set_last_error(0)
        if not _ADV.AdjustTokenPrivileges(tok, False, ctypes.byref(tp), 0, None, None):
            return False
        return ctypes.get_last_error() == 0
    finally:
        K32.CloseHandle(tok)


_NT_TEXT = {0xC0000061: "privilege not held", 0xC0000022: "access denied", 0xC0000005: "access violation",
            0xC0000003: "invalid information class", 0xC0000004: "length mismatch"}


def clean_memory(trim=True, cache=True, modified=True):
    # Frees RAM. Returns a list of problems (empty = everything worked); clean_memory.detail says what each step did.
    # Order matters: working sets -> modified pages (written to disk, they become standby) -> standby list + file cache.
    errs, steps = [], []
    lacking = [p[2:-9] for p in ("SeDebugPrivilege", "SeProfileSingleProcessPrivilege", "SeIncreaseQuotaPrivilege")
               if not enable_privilege(p)]
    steps.append("admin=%s" % is_admin())
    if lacking:
        steps.append("privileges NOT enabled: " + ", ".join(lacking))
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtSetSystemInformation.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
    ntdll.NtSetSystemInformation.restype = ctypes.c_long

    def mem_cmd(n):
        # 2 = empty working sets, 3 = flush modified list, 4 = purge standby list (SystemMemoryListInformation)
        c = ctypes.c_int(n)
        return ntdll.NtSetSystemInformation(80, ctypes.byref(c), 4) & 0xFFFFFFFF

    def nt_text(st):
        return "0x%08X %s" % (st, _NT_TEXT.get(st, "error"))

    if trim:
        st = mem_cmd(2)
        done = 0
        psapi = ctypes.windll.psapi
        arr = (wintypes.DWORD * 8192)()
        need = wintypes.DWORD()
        if psapi.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(need)):
            for i in range(need.value // 4):
                pid = arr[i]
                if pid in (0, 4):
                    continue
                h = K32.OpenProcess(0x0100 | 0x0400, False, pid)  # SET_QUOTA | QUERY_INFORMATION
                if h:
                    if psapi.EmptyWorkingSet(ctypes.c_void_p(h)):
                        done += 1
                    K32.CloseHandle(h)
        steps.append("working sets: system-wide %s, %d process(es) trimmed" % ("ok" if st == 0 else nt_text(st), done))
        if st != 0 and done == 0:
            errs.append("working sets (%s)" % nt_text(st))
    if modified:
        st = mem_cmd(3)
        steps.append("modified pages: " + ("ok" if st == 0 else nt_text(st)))
        if st != 0:
            errs.append("modified pages (%s)" % nt_text(st))
    if cache:
        if modified or trim:
            time.sleep(1.5)     # let the modified pages reach the disk, so they can be dropped from standby too
        ctypes.set_last_error(0)
        ok1 = bool(ctypes.windll.kernel32.SetSystemFileCacheSize(ctypes.c_size_t(-1), ctypes.c_size_t(-1), 0))
        st = mem_cmd(4)
        steps.append("file cache: %s, standby list: %s" % ("ok" if ok1 else "refused", "ok" if st == 0 else nt_text(st)))
        if not ok1 and st != 0:
            errs.append("system file cache / standby list (%s)" % nt_text(st))
    clean_memory.detail = "; ".join(steps)
    return errs


clean_memory.detail = ""


_HELPER_LOCK = threading.Lock()


def cleaner_server(port, token, parent_pid):
    # Runs elevated (started once through the UAC prompt); cleans memory on request of the main app
    srv = socket.socket()
    srv.bind(("127.0.0.1", port))
    srv.listen(2)
    srv.settimeout(2)
    ph = K32.OpenProcess(0x00100000, False, parent_pid)  # SYNCHRONIZE
    while True:
        if ph and K32.WaitForSingleObject(ph, 0) == 0:
            break
        try:
            conn, _a = srv.accept()
        except socket.timeout:
            continue
        except OSError:
            break
        quit_now = False
        try:
            conn.settimeout(15)
            req = json.loads(conn.makefile("r").readline() or "{}")
            if req.get("token") == token:
                cmd = req.get("cmd")
                if cmd == "quit":
                    quit_now = True
                elif cmd == "clean":
                    errs = clean_memory(bool(req.get("trim")), bool(req.get("cache")), bool(req.get("modified")))
                    conn.sendall((json.dumps({"errors": errs, "detail": clean_memory.detail}) + "\n").encode())
                else:
                    conn.sendall((json.dumps({"ok": 1}) + "\n").encode())
        except Exception:
            pass
        finally:
            conn.close()
        if quit_now:
            break


# ---------------------------------------------------------------- roblox client settings (FPS cap, graphics)
DEF = "Roblox default"
GQ_OPTS = [DEF, "1 (lowest)"] + [str(i) for i in range(2, 10)] + ["10 (highest)"]
TEX_OPTS = [DEF, "0 - lowest", "1 - low", "2 - medium", "3 - high"]
AA_OPTS = [DEF, "1x", "2x", "4x"]
API_OPTS = [DEF, "Direct3D 11", "Vulkan", "OpenGL"]
P_DEFAULT = "Roblox default  (change nothing)"
P_LIGHT = "Light"
P_LOW = "Low CPU / GPU  (recommended for many accounts)"
P_LOWEST = "Lowest possible"
P_CUSTOM = "Custom"
GFX_PRESETS = {
    P_DEFAULT: dict(gq=DEF, tex=DEF, aa=DEF, grass=False, union=False, light=False, sky=False, api=DEF),
    P_LIGHT: dict(gq="5", tex="2 - medium", aa="1x", grass=False, union=False, light=False, sky=False, api=DEF),
    P_LOW: dict(gq="3", tex="1 - low", aa="1x", grass=True, union=True, light=False, sky=False, api=DEF),
    P_LOWEST: dict(gq="1 (lowest)", tex="0 - lowest", aa="1x", grass=True, union=True, light=True, sky=True, api=DEF),
}
PERF_DEFAULTS = {
    "mem_auto": False, "mem_pct": 80, "mem_every": 0, "mem_trim": True, "mem_cache": True, "mem_modified": True,
    "fps": 0, "mute": False, "preset": P_DEFAULT,
    "thr_on": False, "thr_cpu": 20, "thr_eco": True, "thr_idle": True, "thr_mem": True,
    "eff_on": False, "eff_prio": "Idle",
    "gq": DEF, "tex": DEF, "aa": DEF, "grass": False, "union": False, "light": False, "sky": False, "api": DEF,
    "frm_on": False, "frm": 1, "mesh_on": False, "mesh": 5, "dpi": False,
    "custom_flags": {}, "custom_written": [],
}


def build_roblox_flags(cfg):
    fl = {}
    try:
        fps = int(cfg.get("fps") or 0)
    except (TypeError, ValueError):
        fps = 0
    if fps > 0:
        fl["DFIntTaskSchedulerTargetFps"] = fps
    tex = cfg.get("tex", DEF)
    if tex != DEF:
        fl["DFFlagTextureQualityOverrideEnabled"] = True
        fl["DFIntTextureQualityOverride"] = int(tex[0])
    aa = {"Off": 1, "1x": 1, "2x": 2, "4x": 4}.get(cfg.get("aa", DEF))
    if aa:
        fl["FIntDebugForceMSAASamples"] = aa
    if cfg.get("grass"):
        fl.update({"FIntFRMMinGrassDistance": 0, "FIntFRMMaxGrassDistance": 0})
    if cfg.get("union"):
        fl.update({"DFIntCSGLevelOfDetailSwitchingDistance": 0, "DFIntCSGLevelOfDetailSwitchingDistanceL12": 0,
                   "DFIntCSGLevelOfDetailSwitchingDistanceL23": 0, "DFIntCSGLevelOfDetailSwitchingDistanceL34": 0})
    if cfg.get("mesh_on"):
        # mesh detail 1 (lowest) .. 5 (highest = Roblox default, nothing is written); distances are common community presets
        lvl = max(1, min(5, int(cfg.get("mesh") or 5)))
        if lvl < 5:
            d = {1: 0, 2: 100, 3: 400, 4: 1000}[lvl]
            fl.update({"DFIntCSGLevelOfDetailSwitchingDistance": d, "DFIntCSGLevelOfDetailSwitchingDistanceL12": d,
                       "DFIntCSGLevelOfDetailSwitchingDistanceL23": d, "DFIntCSGLevelOfDetailSwitchingDistanceL34": d})
    if cfg.get("frm_on"):
        fl["DFIntDebugFRMQualityLevelOverride"] = max(1, min(21, int(cfg.get("frm") or 1)))
    if cfg.get("dpi"):
        fl["DFFlagDisableDPIScale"] = True
    if cfg.get("sky"):
        fl["FFlagDebugSkyGray"] = True
    api = {"Direct3D 11": "FFlagDebugGraphicsPreferD3D11", "Vulkan": "FFlagDebugGraphicsPreferVulkan",
           "OpenGL": "FFlagDebugGraphicsPreferOpenGL"}.get(cfg.get("api", DEF))
    if api:
        fl[api] = True
    for k, v in (cfg.get("custom_flags") or {}).items():
        fl[k] = v
    return fl


_ALL_ON = dict(fps=30, tex="0 - lowest", aa="1x", grass=True, union=True, light=True, sky=True,
               frm_on=True, frm=1, mesh_on=True, mesh=1, dpi=True)
KNOWN_ALLOWED_FLAGS = {
    "DFIntCSGLevelOfDetailSwitchingDistance", "DFIntCSGLevelOfDetailSwitchingDistanceL12",
    "DFIntCSGLevelOfDetailSwitchingDistanceL23", "DFIntCSGLevelOfDetailSwitchingDistanceL34",
    "FFlagHandleAltEnterFullscreenManually", "DFFlagTextureQualityOverrideEnabled", "DFIntTextureQualityOverride",
    "FIntDebugForceMSAASamples", "DFFlagDisableDPIScale", "FFlagDebugGraphicsPreferD3D11", "FFlagDebugSkyGray",
    "DFFlagDebugPauseVoxelizer", "DFIntDebugFRMQualityLevelOverride", "FIntFRMMaxGrassDistance",
    "FIntFRMMinGrassDistance", "FFlagDebugGraphicsPreferVulkan", "FFlagDebugGraphicsPreferOpenGL",
    "FIntGrassMovementReducedMotionFactor",
}
FLAG_NOTES = {
    "FIntDebugForceMSAASamples": "Anti-aliasing samples (1, 2 or 4).",
    "DFIntDebugFRMQualityLevelOverride": "Forces the render quality level (1 lowest - 21 highest).",
    "DFFlagTextureQualityOverrideEnabled": "Lets DFIntTextureQualityOverride take effect.",
    "DFIntTextureQualityOverride": "Texture quality: 0 lowest - 3 highest.",
    "DFIntCSGLevelOfDetailSwitchingDistance": "Distance where far union / mesh parts switch to a simpler model.",
    "DFIntCSGLevelOfDetailSwitchingDistanceL12": "Same, for quality levels 1-2.",
    "DFIntCSGLevelOfDetailSwitchingDistanceL23": "Same, for quality levels 2-3.",
    "DFIntCSGLevelOfDetailSwitchingDistanceL34": "Same, for quality levels 3-4.",
    "DFFlagDisableDPIScale": "Keeps render quality when Windows display scaling is above 100%.",
    "FFlagDebugGraphicsPreferD3D11": "Prefer the Direct3D 11 renderer.",
    "FFlagDebugGraphicsPreferVulkan": "Prefer the Vulkan renderer.",
    "FFlagDebugGraphicsPreferOpenGL": "Prefer the OpenGL renderer.",
    "FFlagDebugSkyGray": "Plain grey sky.",
    "DFFlagDebugPauseVoxelizer": "Pauses the lighting voxelizer.",
    "FIntFRMMinGrassDistance": "Nearest distance where grass is drawn.",
    "FIntFRMMaxGrassDistance": "Farthest distance where grass is drawn (0 = no grass).",
    "FIntGrassMovementReducedMotionFactor": "How much grass moves in the wind (0 = still).",
    "FFlagHandleAltEnterFullscreenManually": "Roblox handles Alt+Enter fullscreen itself.",
}
FLAGS_URL = "https://clientsettingscdn.roblox.com/v2/settings/application/PCDesktopClient"
ALL_FLAG_KEYS = {"FIntRenderLocalLightUpdatesMax", "FIntRenderLocalLightUpdatesMin", "FIntRenderGrassDetailStrands"}
for _api in ("Direct3D 11", "Vulkan", "OpenGL"):
    ALL_FLAG_KEYS |= set(build_roblox_flags(dict(_ALL_ON, api=_api)))


def roblox_version_dirs():
    out = []
    for root in (os.path.join(os.environ.get("LOCALAPPDATA", ""), "Roblox", "Versions"),
                 os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Roblox", "Versions"),
                 os.path.join(os.environ.get("ProgramFiles", ""), "Roblox", "Versions")):
        if os.path.isdir(root):
            for d in os.listdir(root):
                if os.path.isfile(os.path.join(root, d, ROBLOX_EXE)):
                    out.append(os.path.join(root, d))
    return out


def set_graphics_level(level, fps=None, mute=False):
    # level 1..10, the Roblox frame rate cap and / or master volume 0; all off = put back the file Roblox had before
    path = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Roblox", "GlobalBasicSettings_13.xml")
    bak = path + ".accountmanager.bak"
    old_bak = path + ".multihub.bak"
    if os.path.isfile(old_bak) and not os.path.isfile(bak):
        os.replace(old_bak, bak)
    if not os.path.isfile(path):
        return False
    if level is None and not fps and not mute:
        if os.path.isfile(bak):
            shutil.copyfile(bak, path)
            os.remove(bak)
            return True
        return False
    if not os.path.isfile(bak):
        shutil.copyfile(path, bak)
    with open(path, "r", encoding="utf-8") as f:
        txt = f.read()
    wanted = []
    if level is not None:
        wanted += [("int", "GraphicsQualityLevel", str(level)), ("token", "SavedQualityLevel", str(level))]
    if fps:
        wanted.append(("int", "FramerateCap", str(fps)))
    vol_pat = r'<float name="MasterVolume">([^<]*)</float>'
    if mute:
        wanted.append(("float", "MasterVolume", "0"))
    else:
        with open(bak, "r", encoding="utf-8") as f:
            old = re.search(vol_pat, f.read())
        if old:
            wanted.append(("float", "MasterVolume", old.group(1)))    # sound back to what it was
    for tag, name, val in wanted:
        pat = r'(<%s name="%s">)[^<]*(</%s>)' % (tag, name, tag)
        if re.search(pat, txt):
            txt = re.sub(pat, lambda m: m.group(1) + val + m.group(2), txt)
        else:
            txt = txt.replace("</Properties>", '<%s name="%s">%s</%s>\n</Properties>' % (tag, name, val, tag), 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(txt)
    return True


def apply_roblox_settings(cfg):
    # Writes ClientAppSettings.json (only our own flags are touched) and the graphics level. Returns installs written.
    cfg = dict(PERF_DEFAULTS, **(cfg or {}))
    flags = build_roblox_flags(cfg)
    n = 0
    for d in roblox_version_dirs():
        cs = os.path.join(d, "ClientSettings")
        path = os.path.join(cs, "ClientAppSettings.json")
        cur = {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                cur = json.load(f)
        except (OSError, ValueError):
            pass
        if not isinstance(cur, dict):
            cur = {}
        for k in ALL_FLAG_KEYS | set(cfg.get("custom_written") or []):
            cur.pop(k, None)
        cur.update(flags)
        try:
            if cur:
                os.makedirs(cs, exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(cur, f, indent=2)
            elif os.path.isfile(path):
                os.remove(path)
            n += 1
        except OSError:
            pass
    gq = cfg.get("gq", DEF)
    try:
        set_graphics_level(None if gq == DEF else (10 if gq.startswith("10") else int(gq[0])), int(cfg.get("fps") or 0) or None,
                           bool(cfg.get("mute")))
    except (OSError, ValueError):
        pass
    return n


# ---------------------------------------------------------------- launching helpers / automation
OPT_DEFAULTS = {
    "launch_method": "exe", "keep_multi": True, "run_as_admin": True, "close_prev": True, "max_windows": 0, "refresh_cookie": False,
    "show_status": True, "status_every": 30, "check_logins": True,
    "relaunch": False, "watch_every": 60, "relaunch_left": False, "crash_breaker": True, "give_up": 3,
    "afk_action": "click", "afk_lock": True,
}
LAUNCH_LABELS = {
    "exe": "Direct client start  (RobloxPlayerBeta.exe)",
    "link": "roblox-player link  (like Account Manager)",
}
AFK_LABELS = {
    "click": "Mouse click in the window  (opens the window, really clicks)",
    "mouse": "Mouse nudge  (no gameplay effect)",
    "space": "Space key  (the character jumps)",
}


def list_roblox_pids():
    if psutil:
        return {p.pid for p in psutil.process_iter(["name"]) if (p.info.get("name") or "").lower() == ROBLOX_EXE.lower()}
    out = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq " + ROBLOX_EXE, "/FO", "CSV", "/NH"],
        capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW,
    ).stdout
    pids = set()
    for line in out.splitlines():
        parts = [x.strip('"') for x in line.split('","')]
        if len(parts) >= 2 and parts[0].lower() == ROBLOX_EXE.lower():
            try:
                pids.add(int(parts[1]))
            except ValueError:
                pass
    return pids


class PidProc:
    # Popen-like handle for a client we only know by PID (started through the roblox-player link)
    def __init__(self, pid):
        self.pid = pid

    def poll(self):
        h = K32.OpenProcess(0x1000, False, self.pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return 0
        code = wintypes.DWORD()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        K32.CloseHandle(h)
        return None if (ok and code.value == 259) else 0

    def terminate(self):
        subprocess.run(["taskkill", "/PID", str(self.pid), "/F"], capture_output=True, creationflags=NO_WINDOW)


def refresh_cookie(cookie):
    # Asks Roblox for a new .ROBLOSECURITY (this also signs the account out on other devices)
    s_ = make_session(cookie)
    r = post_with_csrf(s_, "https://www.roblox.com/authentication/signoutfromallsessionsandreauthenticate", {})
    old = cookie.strip().strip('"')
    for jar in (r.cookies, s_.cookies):
        for c in jar:
            if c.name == ".ROBLOSECURITY" and c.value and c.value != old:
                return c.value
    raise RuntimeError("no new cookie returned (HTTP %d)" % r.status_code)


class InputLock:
    # Swallows the PHYSICAL keyboard and mouse for a few seconds, so nothing you do disturbs the anti-AFK input.
    # Only real hardware events are eaten: input sent by this program (flagged "injected") passes through.
    # Key-up / button-up always pass, so no key or mouse button can get stuck.
    # Safety: the hooks are removed in stop(), by a watchdog after `max_s` seconds, and Ctrl+Alt+Del always works.
    def __init__(self, max_s=90):
        self.max_s = max_s
        self.tid = None
        self.ok = False
        self.thread = None
        self.timer = None
        self.ready = threading.Event()

    def start(self):
        self.ready.clear()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        self.ready.wait(2)
        if self.ok:
            self.timer = threading.Timer(self.max_s, self.stop)
            self.timer.daemon = True
            self.timer.start()
        return self.ok

    def _loop(self):
        msg = wintypes.MSG()
        _WU.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self.tid = K32.GetCurrentThreadId()
        self.kb_proc = _HOOKPROC(self._on_key)
        self.ms_proc = _HOOKPROC(self._on_mouse)
        mod = K32.GetModuleHandleW(None)
        kb = _WU.SetWindowsHookExW(13, self.kb_proc, mod, 0)
        ms = _WU.SetWindowsHookExW(14, self.ms_proc, mod, 0)
        self.ok = bool(kb and ms)
        self.ready.set()
        if self.ok:
            while _WU.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        for h in (kb, ms):
            if h:
                _WU.UnhookWindowsHookEx(h)
        self.ok = False

    def _on_key(self, n, w, l):
        try:
            if n >= 0 and w in (0x100, 0x104):                  # key down only
                k = ctypes.cast(l, ctypes.POINTER(_KBDLL)).contents
                if not k.flags & 0x12:                          # not injected
                    return 1
        except Exception:
            pass
        return _WU.CallNextHookEx(None, n, w, l)

    def _on_mouse(self, n, w, l):
        try:
            if n >= 0 and w not in (0x202, 0x205, 0x208, 0x20C):   # let button-up through
                m = ctypes.cast(l, ctypes.POINTER(_MSLL)).contents
                if not m.flags & 0x3:                           # not injected
                    return 1
        except Exception:
            pass
        return _WU.CallNextHookEx(None, n, w, l)

    def stop(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        tid, self.tid = self.tid, None
        if tid:
            _WU.PostThreadMessageW(tid, 0x0012, 0, 0)           # WM_QUIT: the loop ends and unhooks
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(2)


AFK_STATE = {"busy": False, "done": 0.0}


def afk_input(pids, action, lock=False, log=None):
    # Brings every window to the front for a moment, sends one tiny input, then gives the focus back.
    # With lock=True your own keyboard and mouse are frozen for the whole run, then released.
    wins = find_window_map(set(pids))
    if not wins:
        return 0
    AFK_STATE["busy"] = True
    guard = InputLock() if lock else None
    if guard is not None and not guard.start():
        guard = None
        if log:
            log("Anti-AFK: could not lock the keyboard / mouse, running without the lock.")
    try:
        return _afk_input_run(wins, action)
    finally:
        if guard is not None:
            guard.stop()
        AFK_STATE["busy"] = False
        AFK_STATE["done"] = time.time()


def _afk_input_run(wins, action):
    # per-monitor DPI for this thread only, so window coordinates and the cursor agree on every monitor
    old_ctx = None
    try:
        f = ctypes.windll.user32.SetThreadDpiAwarenessContext
        f.argtypes, f.restype = [ctypes.c_void_p], ctypes.c_void_p
        old_ctx = f(ctypes.c_void_p(-4))
    except Exception:
        pass
    try:
        return _afk_input_body(wins, action)
    finally:
        if old_ctx:
            try:
                ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(old_ctx))
            except Exception:
                pass


def _afk_input_body(wins, action):
    u = ctypes.windll.user32
    prev = u.GetForegroundWindow()

    def focus(hwnd):
        u.keybd_event(0x12, 0, 0, 0)  # tap Alt so Windows allows the focus switch
        u.SetForegroundWindow(hwnd)
        u.keybd_event(0x12, 0, 2, 0)

    for hwnd in wins.values():
        was_min = bool(u.IsIconic(hwnd))
        if was_min:
            u.ShowWindow(hwnd, 9)
            time.sleep(1.0)
        for _ in range(3):                      # make sure this window really has the focus before the input
            focus(hwnd)
            time.sleep(0.7)
            if u.GetForegroundWindow() == hwnd:
                break
        time.sleep(0.3)
        if action == "space":
            u.keybd_event(0x20, 0x39, 0, 0)
            time.sleep(0.15)
            u.keybd_event(0x20, 0x39, 2, 0)
        elif action == "click":
            rc = wintypes.RECT()
            u.GetWindowRect(hwnd, ctypes.byref(rc))
            old = wintypes.POINT()
            u.GetCursorPos(ctypes.byref(old))
            u.SetCursorPos((rc.left + rc.right) // 2, (rc.top + rc.bottom) // 2)
            time.sleep(0.3)
            u.mouse_event(0x0002, 0, 0, 0, 0)   # left down
            time.sleep(0.15)
            u.mouse_event(0x0004, 0, 0, 0, 0)   # left up
            time.sleep(0.3)
            u.SetCursorPos(old.x, old.y)
        else:
            u.mouse_event(1, 4, 0, 0, 0)
            time.sleep(0.15)
            u.mouse_event(1, -4, 0, 0, 0)
        time.sleep(0.6)
        if was_min:
            u.ShowWindow(hwnd, 6)
            time.sleep(0.3)
    if prev and u.IsWindow(prev):
        # give the window you were in (a game, a browser...) back; a full-screen game may have been minimized
        # while Roblox was in front, so it is restored first, and the focus is retried a few times
        for _ in range(4):
            if u.IsIconic(prev):
                u.ShowWindow(prev, 9)
                time.sleep(0.3)
            focus(prev)
            time.sleep(0.3)
            if u.GetForegroundWindow() == prev:
                break
    return len(wins)


# ---------------------------------------------------------------- login subprocess
def login_window(out_path, username=""):
    # Runs in a separate process because webview.start() must own the main thread
    def log_error():
        os.makedirs(APP_DIR, exist_ok=True)
        with open(LOGIN_LOG, "a", encoding="utf-8") as f:
            f.write(traceback.format_exc() + "\n")

    try:
        try:
            import webview
        except ImportError:
            sys.stderr.write("WEBVIEW_MISSING")
            return

        window = webview.create_window("Roblox login / register", "https://www.roblox.com/login", width=520, height=740)
        state = {"closed": False, "logged": False}

        def on_closed():
            state["closed"] = True

        window.events.closed += on_closed

        def watch():
            password = ""
            prefilled = not username
            while not state["closed"]:
                time.sleep(0.3)
                if not prefilled:
                    try:
                        prefilled = window.evaluate_js(JS_FILL_USER % json.dumps(username)) == "done"
                    except Exception:
                        pass
                try:
                    value = window.evaluate_js(JS_GET_PASSWORD)
                    if value:
                        password = value
                except Exception:
                    pass
                try:
                    for c in window.get_cookies():
                        m = c.get(".ROBLOSECURITY")
                        if m and m.value:
                            with open(out_path, "w", encoding="utf-8") as f:
                                json.dump({"cookie": m.value, "password": password}, f)
                            window.destroy()
                            return
                except Exception:
                    if not state["logged"]:
                        state["logged"] = True
                        log_error()

        webview.start(watch, private_mode=True)
    except Exception:
        log_error()


# ---------------------------------------------------------------- theme
BASE = {"BG": "#0b0d12", "BG2": "#11141b", "BG3": "#171b24", "BORDER": "#262c39"}
ACCENTS = ["#5b8cff", "#8b7cf6", "#2fb6a7", "#34c76b", "#f0a73a", "#f0703c", "#ec5a78", "#e5484d", "#22b8e8"]


def _rgb(c):
    if isinstance(c, str):
        c = c.lstrip("#")
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    return tuple(c)


def mix(a, b, t):
    ra, rb = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(ra[i] + (rb[i] - ra[i]) * t))) for i in range(3))


def shift_hue(c, dh=0.07, ds=0.85):
    import colorsys
    r, g, b = [v / 255.0 for v in _rgb(c)]
    h, sat, v = colorsys.rgb_to_hsv(r, g, b)
    r, g, b = colorsys.hsv_to_rgb((h + dh) % 1.0, min(1.0, sat * ds), v)
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))


def fit_text(f, text, maxw):
    if maxw <= 0:
        return ""
    if f.measure(text) <= maxw:
        return text
    while text and f.measure(text + "\u2026") > maxw:
        text = text[:-1]
    return text + "\u2026" if text else ""


def dark_titlebar(win):
    # Dark caption for a Tk window: immersive dark mode (Win10 1903+) and explicit colours (Win11)
    try:
        win.update_idletasks()
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        u32.GetParent.argtypes = [wintypes.HWND]
        u32.GetParent.restype = wintypes.HWND
        hwnd = u32.GetParent(win.winfo_id()) or win.winfo_id()
        dwm = ctypes.WinDLL("dwmapi")
        dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

        def put(attr, val):
            v = ctypes.c_int(val)
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), 4)

        def bgr(c):
            r, g, b = _rgb(c)
            return (b << 16) | (g << 8) | r

        put(20, 1)
        put(19, 1)
        put(35, bgr(BASE["BG"]))
        put(36, bgr(FG))
        put(34, bgr(BASE["BG2"]))
    except Exception:
        pass


def inset_color():
    return mix(BG3, "#000000", 0.32)


def color_wheel(size, back):
    # hue goes around the circle, saturation grows from the center to the edge
    br, bg, bb = _rgb(back)
    r = size / 2.0
    px = []
    for y in range(size):
        for x in range(size):
            dx, dy = x + 0.5 - r, r - y - 0.5
            d = math.hypot(dx, dy)
            a = max(0.0, min(1.0, r - d))    # soft edge
            c = colorsys.hsv_to_rgb((math.atan2(dy, dx) / (2 * math.pi)) % 1.0, min(1.0, d / r), 1.0)
            px.append(tuple(int(v * 255 * a + k * (1 - a)) for v, k in zip(c, (br, bg, bb))))
    img = Image.new("RGB", (size, size))
    img.putdata(px)
    return img


def ring_image(size=18):
    # the white pointer of the color wheel, drawn once with smooth edges
    from PIL import ImageDraw
    big = Image.new("RGBA", (size * 4, size * 4), (255, 255, 255, 0))
    ImageDraw.Draw(big).ellipse((4, 4, size * 4 - 5, size * 4 - 5), outline=(255, 255, 255, 255), width=10)
    return big.resize((size, size), Image.LANCZOS)


def apply_palette(accent):
    g = globals()
    g["BG"], g["BG2"], g["BG3"], g["BORDER"] = BASE["BG"], BASE["BG2"], BASE["BG3"], BASE["BORDER"]
    g["ACCENT"] = accent
    g["ACCENT_TXT"] = mix(accent, "#ffffff", 0.45)
    g["CARD_SEL"] = mix(g["BG3"], accent, 0.16)
    g["GRAD_A"] = mix(accent, "#000000", 0.14)
    g["ACCENT2"] = mix(accent, "#ffffff", 0.18)
    g["GRAD_B"] = g["GRAD_A"]
    PRESENCE_LABELS[2] = ("In game", GREEN)
    PRESENCE_LABELS[3] = ("In studio", g["ACCENT_TXT"])


def accent_colors():
    # every color on screen that is made from the accent, always in the same order
    mixes = [mix(GRAD_A, "#ffffff", 0.16), mix(ACCENT, "#ffffff", 0.22), mix(ACCENT, "#ffffff", 0.25),
             mix(ACCENT, BG, 0.45), mix(BG3, ACCENT, 0.42), mix(BG3, ACCENT, 0.26)]
    for base, amounts in ((BG, (0.12, 0.14, 0.3)), (BG2, (0.06, 0.08, 0.12, 0.18, 0.28, 0.35)),
                          (BG3, (0.10, 0.12, 0.14, 0.20, 0.28, 0.30, 0.4, 0.45)), (BORDER, (0.25, 0.4, 0.5))):
        mixes += [mix(base, ACCENT, t) for t in amounts]
    return [ACCENT, ACCENT_TXT, CARD_SEL, GRAD_A, ACCENT2] + mixes


SELF_PAINT = {"RButton", "RSlider", "RowCard", "WinRow", "PresetCard", "GameTile", "ServerTile", "RToggle",
              "GlowBadge", "MeterBar"}    # canvases that clear themselves and draw again from the palette
_COLOR_OPTS = ("background", "foreground", "activebackground", "activeforeground", "highlightbackground",
                "highlightcolor", "insertbackground", "selectbackground", "readonlybackground")
_self_paint_cache = {}


def _is_self_paint(widget):
    t = type(widget)
    if t not in _self_paint_cache:
        _self_paint_cache[t] = any(c.__name__ in SELF_PAINT for c in t.__mro__)
    return _self_paint_cache[t]


def recolor_widgets(widget, table, live=False, keep=None):
    # repaints existing widgets instead of building them again
    # live=True (color wheel being dragged): self-painting widgets that are not on screen wait for the final pass
    if keep is None:
        keep = {c.lower() for c in (BG, BG2, BG3, BORDER, FG, FG_DIM, GREEN, BLUE, RED)}

    def swap(old, is_text):
        old = str(old).lower()
        return None if is_text and old in keep else table.get(old)

    try:
        # all options in one call; tk.Misc.configure skips the custom configure() of our own widgets (it returns None)
        cfg = tk.Misc.configure(widget)
    except Exception:
        cfg = None
    if not isinstance(cfg, dict):
        cfg = {}
    for opt in _COLOR_OPTS:
        info = cfg.get(opt)
        if info and len(info) >= 5:
            try:
                new = swap(info[-1], opt == "foreground")
                if new:
                    widget.configure(**{opt: new})
            except tk.TclError:
                pass
    if isinstance(widget, tk.Canvas):
        selfpaint = _is_self_paint(widget)
        if not selfpaint:    # self-painting widgets delete everything and draw again below
            for item in widget.find_all():
                try:
                    icfg = tk.Canvas.itemconfigure(widget, item)
                except Exception:
                    continue
                if not isinstance(icfg, dict):
                    continue
                is_text = "text" in icfg
                for opt in ("fill", "outline"):
                    info = icfg.get(opt)
                    if info and len(info) >= 5:
                        new = swap(info[-1], is_text)
                        if new:
                            try:
                                widget.itemconfigure(item, **{opt: new})
                            except tk.TclError:
                                pass
        paint = getattr(widget, "redraw", None) or getattr(widget, "draw", None)
        if callable(paint) and not (live and selfpaint and not widget.winfo_ismapped()):
            try:
                paint()
            except Exception:
                traceback.print_exc()
    for child in widget.winfo_children():
        recolor_widgets(child, table, live, keep)


class LiveRecolor:
    # Remembers once which colors in the window are made from the accent. While the color wheel is dragged,
    # only what is on screen gets its colors set again: no walk over the window, no reading of colors, and no
    # drawing of cards and buttons from scratch. Everything else catches up when the drag is over (full=True).
    def __init__(self, root, old):
        self.root = root
        self.w_entries = []     # (widget, [(option, slot)], on_screen)
        self.i_entries = []     # (canvas, item, [(option, slot)], on_screen)
        self.rects = {}
        self.buttons = []       # (button, on_screen): buttons are pictures, so they have to be drawn again
        self.last = None
        slots = {}
        for i, c in reversed(list(enumerate(old))):    # the first of equal colors wins, as in recolor_widgets
            slots[c.lower()] = i
        keep = {c.lower() for c in (BG, BG2, BG3, BORDER, FG, FG_DIM, GREEN, BLUE, RED)}
        self._walk(root, slots, keep)

    def _on_screen(self, w):
        try:
            if not w.winfo_viewable():
                return False
            tl = w.winfo_toplevel()
            if tl not in self.rects:
                top = tl.winfo_rooty()
                self.rects[tl] = (top, top + tl.winfo_height())
            top, bottom = self.rects[tl]
            y = w.winfo_rooty()
            return not (y + w.winfo_height() < top or y > bottom)
        except tk.TclError:
            return False

    def _walk(self, w, slots, keep):
        try:
            cfg = tk.Misc.configure(w)    # skips the custom configure() of our own widgets
        except Exception:
            cfg = None
        shown = None
        if isinstance(cfg, dict):
            found = []
            for opt in _COLOR_OPTS:
                info = cfg.get(opt)
                if info and len(info) >= 5:
                    c = str(info[-1]).lower()
                    if opt == "foreground" and c in keep:
                        continue
                    if c in slots:
                        found.append((opt, slots[c]))
            if found:
                shown = self._on_screen(w)
                self.w_entries.append((w, found, shown))
        if isinstance(w, tk.Canvas):
            if type(w).__name__ == "RButton" and getattr(w, "kind", "") in ("accent", "tab_on"):
                self.buttons.append((w, self._on_screen(w)))
            try:
                items = w.find_all()
            except tk.TclError:
                items = ()
            if items:
                if shown is None:
                    shown = self._on_screen(w)
                for item in items:
                    try:
                        icfg = tk.Canvas.itemconfigure(w, item)
                    except Exception:
                        continue
                    if not isinstance(icfg, dict):
                        continue
                    is_text = "text" in icfg
                    found = []
                    for opt in ("fill", "outline"):
                        info = icfg.get(opt)
                        if info and len(info) >= 5:
                            c = str(info[-1]).lower()
                            if is_text and c in keep:
                                continue
                            if c in slots:
                                found.append((opt, slots[c]))
                    if found:
                        self.i_entries.append((w, item, found, shown))
        for child in w.winfo_children():
            self._walk(child, slots, keep)

    def apply(self, colors, full=False):
        if not full and colors == self.last:
            return
        self.last = list(colors)
        call = self.root.tk.call
        for w, found, shown in self.w_entries:
            if not (shown or full):
                continue
            args = []
            for opt, slot in found:
                args += ["-" + opt, colors[slot]]
            try:
                call(w._w, "configure", *args)
            except tk.TclError:
                pass    # the widget is gone
        for w, item, found, shown in self.i_entries:
            if not (shown or full):
                continue
            args = []
            for opt, slot in found:
                args += ["-" + opt, colors[slot]]
            try:
                call(w._w, "itemconfigure", item, *args)
            except tk.TclError:
                pass    # the item was redrawn or deleted since
        if not full:
            for w, shown in self.buttons:    # accent buttons are pictures with the color baked in
                if shown:
                    try:
                        w.draw()
                    except tk.TclError:
                        pass
                    except Exception:
                        traceback.print_exc()


def btn_kinds():
    base = mix(BG3, "#ffffff", 0.05)
    return {
        "normal": (base, FG, mix(base, "#ffffff", 0.09), mix(BORDER, "#ffffff", 0.10)),
        "accent": (GRAD_A, "#ffffff", mix(GRAD_A, "#ffffff", 0.16), mix(ACCENT, "#ffffff", 0.22)),
        "danger": (mix(BG3, BAD_RED, 0.14), RED, mix(BG3, BAD_RED, 0.28), mix(BG3, BAD_RED, 0.45)),
        "tab": (BG2, FG_DIM, mix(BG2, "#ffffff", 0.06), BG2),
        "tab_on": (mix(BG3, ACCENT, 0.20), "#ffffff", mix(BG3, ACCENT, 0.28), mix(BG3, ACCENT, 0.45)),
    }


_IMG_CACHE = {}


def soft_img(w, h, r, c1, c2=None, outline=None, glow=None, gm=3, hl=0.0):
    # Anti-aliased rounded body with optional horizontal gradient, soft outer glow and a top-edge highlight
    key = (w, h, r, c1, c2, outline, glow, gm, hl)
    if key in _IMG_CACHE:
        return _IMG_CACHE[key]
    im = None
    if Image is not None and ImageTk is not None:
        try:
            from PIL import ImageDraw, ImageFilter
            S = 3
            W, H = w + 2 * gm, h + 2 * gm
            base = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
            box = (gm * S, gm * S, (gm + w) * S - 1, (gm + h) * S - 1)
            if glow:
                gl = Image.new("RGBA", base.size, (0, 0, 0, 0))
                ImageDraw.Draw(gl).rounded_rectangle(box, r * S, fill=_rgb(glow) + (105,))
                gl = gl.filter(ImageFilter.GaussianBlur(max(1, gm * S * 0.8)))
                base = Image.alpha_composite(base, gl)
            bw, bh = w * S, h * S
            body = Image.new("RGBA", (bw, bh), _rgb(c1) + (255,))
            if c2:
                other = Image.new("RGBA", (bw, bh), _rgb(c2) + (255,))
                mask = Image.linear_gradient("L").rotate(90).resize((bw, bh))
                body = Image.composite(other, body, mask)
            m = Image.new("L", (bw, bh), 0)
            ImageDraw.Draw(m).rounded_rectangle((0, 0, bw - 1, bh - 1), r * S, fill=255)
            layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
            layer.paste(body, (gm * S, gm * S), m)
            base = Image.alpha_composite(base, layer)
            ov = Image.new("RGBA", base.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            if outline:
                d.rounded_rectangle(box, r * S, outline=_rgb(outline) + (255,), width=S)
            if hl:
                y = box[1] + S + 1
                d.line((box[0] + r * S, y, box[2] - r * S, y), fill=(255, 255, 255, int(255 * hl)), width=S)
            base = Image.alpha_composite(base, ov).resize((W, H), Image.LANCZOS)
            im = ImageTk.PhotoImage(base)
        except Exception:
            im = None
    if len(_IMG_CACHE) > 600:
        _IMG_CACHE.clear()
    _IMG_CACHE[key] = im
    return im


def circle_photo(pil, size):
    from PIL import ImageDraw
    big = size * 4
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(pil.resize((size, size), Image.LANCZOS), (0, 0), mask)
    return ImageTk.PhotoImage(out)


# ---------------------------------------------------------------- rounded widgets
def round_rect(c, x1, y1, x2, y2, r=12, **kw):
    r = max(1, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
           x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


class RButton(tk.Canvas):
    # Button with hover (brighter + soft glow) and pressed (darker + 1px smaller) states
    def __init__(self, parent, text, cmd, kind="normal", padx=14, pady=6, radius=10, font=FONT):
        f = tkfont.Font(font=font)
        self.M = 0 if kind in ("tab", "tab_on") else 4
        self.w = f.measure(text) + 2 * padx
        self.h = f.metrics("linespace") + 2 * pady
        tk.Canvas.__init__(self, parent, width=self.w + 2 * self.M, height=self.h + 2 * self.M, bg=parent.cget("bg"),
                           highlightthickness=0, bd=0, cursor="hand2")
        self.text, self.cmd, self.kind, self.radius, self.font = text, cmd, kind, radius, font
        self.hover = False
        self.pressed = False
        self._img = None
        self.draw()
        self.bind("<Enter>", lambda _e: self.set_hover(True))
        self.bind("<Leave>", lambda _e: self.set_hover(False))
        self.bind("<ButtonPress-1>", self.on_press)
        self.bind("<ButtonRelease-1>", self.on_release)

    def set_hover(self, v):
        self.hover = v
        if not v:
            self.pressed = False
        self.draw()

    def set_kind(self, kind):
        self.kind = kind
        self.draw()

    def on_press(self, _e):
        self.pressed = True
        self.draw()

    def on_release(self, e):
        was = self.pressed
        self.pressed = False
        self.draw()
        M = self.M
        if was and M <= e.x <= M + self.w and M <= e.y <= M + self.h and self.cmd:
            self.cmd()

    def draw(self):
        fill, fg, hov, border = btn_kinds()[self.kind]
        self.delete("all")
        M, w, h, r = self.M, self.w, self.h, self.radius
        if self.kind in ("tab", "tab_on"):
            on = self.kind == "tab_on"
            body = hov if (self.hover and not on) else fill
            if on and self.hover:
                body = hov
            if self.pressed:
                body = mix(body, "#000000", 0.25)
            if on or self.hover or self.pressed:
                round_rect(self, 1, 1, w - 1, h - 1, r, fill=body, outline=border if on else "")
            if on:
                self.create_line(14, h - 5, w - 14, h - 5, fill=ACCENT, width=2, capstyle="round")
            self.create_text(w / 2, h / 2 - (1 if on else 0), text=self.text,
                             fill=fg if (on or not (self.hover or self.pressed)) else FG, font=self.font)
            return
        if self.pressed:
            body = mix(hov, "#000000", 0.30)
        elif self.hover:
            body = hov
        else:
            body = fill
        glow = None
        if self.hover and not self.pressed:
            glow = {"accent": ACCENT, "danger": BAD_RED}.get(self.kind, mix(ACCENT, BG, 0.45))
        ins = 1 if self.pressed else 0
        edge = mix(border, "#ffffff", 0.15) if self.hover and not self.pressed else border
        img = soft_img(w - 2 * ins, h - 2 * ins, r, body, None, edge, glow, M + ins, 0.0 if self.pressed else 0.08)
        if img is not None:
            self._img = img
            self.create_image(0, 0, anchor="nw", image=img)
        else:
            round_rect(self, M + 1 + ins, M + 1 + ins, M + w - 1 - ins, M + h - 1 - ins, r, fill=body, outline=edge)
        txt = "#ffffff" if (self.hover and self.kind == "normal") else fg
        self.create_text(M + w / 2, M + h / 2 + ins, text=self.text, fill=txt, font=self.font)


class REntry(tk.Canvas):
    def __init__(self, parent, var, width=None):
        tk.Canvas.__init__(self, parent, height=32, bg=parent.cget("bg"), highlightthickness=0, bd=0)
        self.focused = False
        self.inset = inset_color()
        self.entry = tk.Entry(
            self, textvariable=var, bg=self.inset, fg=FG, insertbackground=ACCENT, relief="flat", bd=0, font=FONT,
            highlightthickness=0, disabledbackground=self.inset, disabledforeground=FG_DIM,
            readonlybackground=self.inset, selectbackground=ACCENT, selectforeground="#ffffff",
        )
        self.win = self.create_window(11, 16, window=self.entry, anchor="w")
        if width:
            tk.Canvas.configure(self, width=width * 7 + 22)
        tk.Canvas.bind(self, "<Configure>", self._cfg)
        tk.Canvas.bind(self, "<Button-1>", lambda _e: self.entry.focus_set())
        self.entry.bind("<FocusIn>", lambda _e: self._focus(True))
        self.entry.bind("<FocusOut>", lambda _e: self._focus(False))

    def _focus(self, v):
        self.focused = v
        self._cfg()

    def _cfg(self, e=None):
        w = e.width if e else self.winfo_width()
        h = e.height if e else self.winfo_height()
        if w < 20:
            return
        self.delete("box")
        if self.focused:
            round_rect(self, 0, 0, w, h, 10, fill="", outline=mix(BG2, ACCENT, 0.35), width=2, tags="box")
        round_rect(self, 2, 2, w - 2, h - 2, 8, fill=self.inset, outline=ACCENT if self.focused else BORDER, tags="box")
        self.create_line(10, 3, w - 10, 3, fill=mix(self.inset, "#000000", 0.4), tags="box")
        self.tag_lower("box")
        self.coords(self.win, 12, h / 2)
        self.itemconfigure(self.win, width=max(10, w - 24))

    def bind(self, seq, func=None, add=None):
        if seq in ("<FocusIn>", "<FocusOut>", "<Return>", "<Key>", "<KeyRelease>"):
            return self.entry.bind(seq, func, "+")
        return tk.Canvas.bind(self, seq, func, add)

    def configure(self, cnf=None, **kw):
        if "state" in kw:
            self.entry.configure(state=kw.pop("state"))
        if cnf or kw:
            return tk.Canvas.configure(self, cnf, **kw)

    config = configure


class RFrame(tk.Canvas):
    # Rounded container; put children into .inner
    def __init__(self, parent, fill=None, border=None, radius=14, inset=8, **kw):
        tk.Canvas.__init__(self, parent, bg=parent.cget("bg"), highlightthickness=0, bd=0, **kw)
        self.fill = fill or BG3
        self.border = border or BORDER
        self.radius, self.inset = radius, inset
        self.inner = tk.Frame(self, bg=self.fill)
        self.win = self.create_window(inset, inset, window=self.inner, anchor="nw")
        tk.Canvas.bind(self, "<Configure>", self._cfg)

    def _cfg(self, e):
        self.delete("box")
        r = self.radius
        round_rect(self, 1, 3, e.width - 1, e.height - 1, r, fill=mix(self.cget("bg"), "#000000", 0.45), outline="",
                   tags="box")
        round_rect(self, 1, 1, e.width - 1, e.height - 3, r, fill=self.fill, outline=self.border, tags="box")
        self.create_line(r + 2, 2, e.width - r - 2, 2, fill=mix(self.fill, "#ffffff", 0.06), tags="box")
        self.tag_lower("box")
        self.itemconfigure(self.win, width=max(10, e.width - 2 * self.inset), height=max(10, e.height - 2 * self.inset))


class RSlider(tk.Canvas):
    def __init__(self, parent, var, lo, hi, cmd, width=260):
        tk.Canvas.__init__(self, parent, width=width, height=26, bg=parent.cget("bg"), highlightthickness=0, bd=0,
                           cursor="hand2")
        self.var, self.lo, self.hi, self.cmd, self.w = var, lo, hi, cmd, width - 44
        self.draw()
        self.bind("<Button-1>", self.on_move)
        self.bind("<B1-Motion>", self.on_move)
        self.bind("<ButtonRelease-1>", lambda _e: self.cmd())

    def on_move(self, e):
        t = max(0.0, min(1.0, (e.x - 10) / float(self.w - 4)))
        self.var.set(int(round(self.lo + t * (self.hi - self.lo))))
        self.draw()

    def draw(self):
        self.delete("all")
        t = (self.var.get() - self.lo) / float(self.hi - self.lo)
        x = 10 + t * (self.w - 4)
        round_rect(self, 8, 10, self.w + 8, 16, 3, fill=BG3, outline=BORDER)
        if x > 12:
            round_rect(self, 8, 10, max(14, x), 16, 3, fill=ACCENT, outline=ACCENT)
        self.create_oval(x - 7, 6, x + 7, 20, fill="#ffffff", outline=ACCENT, width=2)
        self.create_text(self.w + 26, 13, text=str(self.var.get()), fill=FG, font=FONT_S, anchor="w")


class RowCard(tk.Canvas):
    H = 78

    def __init__(self, parent, uid, on_click, on_right, avatar, on_drag=None):
        tk.Canvas.__init__(self, parent, height=self.H, bg=parent.cget("bg"), highlightthickness=0, bd=0, cursor="hand2")
        self.uid = uid
        self.sel = False
        self.drag = False
        self.dim = False
        self.hov = False
        self.avatar = avatar
        self.fs = tkfont.Font(font=FONT_S)
        self.fb = tkfont.Font(font=FONT_B)
        self.fp = tkfont.Font(font=("Segoe UI Semibold", 8))
        self.title = self.sub = self.st = self.stat = ""
        self.st_color = FG_DIM
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))
        self.bind("<Button-1>", lambda e: (on_click(e, uid), on_drag and on_drag("start", e, uid)))
        self.bind("<Button-3>", lambda e: on_right(e, uid))
        if on_drag:
            self.bind("<B1-Motion>", lambda e: on_drag("move", e, uid))
            self.bind("<ButtonRelease-1>", lambda e: on_drag("end", e, uid))

    def _hover(self, v):
        if self.hov != v:
            self.hov = v
            self.redraw()

    def update_state(self, **kw):
        changed = False
        for k, v in kw.items():
            if getattr(self, k) != v:
                setattr(self, k, v)
                changed = True
        if changed:
            self.redraw()

    def redraw(self):
        w = self.winfo_width()
        if w < 60:
            return
        H = self.H
        mid = H / 2
        self.delete("all")
        if self.dim:
            round_rect(self, 1, 1, w - 1, H - 1, 14, fill=BG2, outline=mix(OK_GREEN, BG2, 0.55))
            return
        if self.drag:
            round_rect(self, 0, 0, w, H, 14, fill=mix(BG3, OK_GREEN, 0.14), outline=OK_GREEN, width=3)
            return
        st = self.st
        if st == "Invalid cookie":
            ring, txt, tint = RED, RED, RED
        elif st.startswith(("Running", "In game", "In studio")):
            ring, txt, tint = OK_GREEN, OK_GREEN, OK_GREEN
        elif st.startswith("Online"):
            ring, txt, tint = BLUE, BLUE, BLUE
        elif st:
            ring, txt, tint = GRAY_RING, GRAY_TXT, GRAY_TINT
        else:
            ring, txt, tint = BORDER, FG_DIM, GRAY_TINT
        x1, y1, x2, y2 = 4, 4, w - 4, H - 6
        if self.sel:
            round_rect(self, 0, 0, w, H - 2, 17, fill=mix(BG2, ACCENT, 0.06), outline="")
            round_rect(self, 2, 2, w - 2, H - 4, 15, fill=mix(BG2, ACCENT, 0.12), outline="")
        else:
            round_rect(self, x1 + 1, y1 + 3, x2 - 1, y2 + 3, 13, fill=mix(BG2, "#000000", 0.5), outline="")
        fill = mix(BG3, ACCENT, 0.10) if self.sel else (mix(BG3, "#ffffff", 0.04) if self.hov else BG3)
        edge = ACCENT if self.sel else (mix(BORDER, "#ffffff", 0.12) if self.hov else BORDER)
        round_rect(self, x1, y1, x2, y2, 13, fill=fill, outline=edge)
        self.create_line(x1 + 14, y1 + 1.5, x2 - 14, y1 + 1.5, fill=mix(fill, "#ffffff", 0.07))
        if self.sel:
            round_rect(self, x1 + 1, y1 + 14, x1 + 5, y2 - 14, 2, fill=ACCENT, outline="")
        mid = (y1 + y2) / 2
        aw = max(30, self.avatar.width())
        rr = aw / 2 + 3
        ax = x1 + 20 + rr
        self.create_oval(ax - rr, mid - rr, ax + rr, mid + rr, outline=ring, width=2)
        self.create_image(ax, mid, image=self.avatar)
        tx = ax + rr + 16
        right = x2 - 18
        pill_l = right
        if st:
            ph = self.fp.metrics("linespace") + 12
            pw = self.fp.measure(st) + 12 + 6 + 7 + 12
            pill_l = right - pw
            py = mid - 12
            round_rect(self, pill_l, py - ph / 2, right, py + ph / 2, ph / 2, fill=mix(fill, tint, 0.16),
                       outline=mix(fill, tint, 0.42))
            self.create_oval(pill_l + 12, py - 3, pill_l + 18, py + 3, fill=tint, outline="")
            self.create_text(pill_l + 25, py, text=st, anchor="w", fill=txt, font=("Segoe UI Semibold", 8))
        self.create_text(tx, mid - 12, text=fit_text(self.fb, self.title, pill_l - tx - 16), anchor="w", fill=FG,
                         font=FONT_B)
        stat_w = self.fs.measure(self.stat) if self.stat else 0
        name, _sep, used = self.sub.partition("   ")
        room = right - tx - (stat_w + 14 if stat_w else 0)
        name = fit_text(self.fs, name, room)
        self.create_text(tx, mid + 11, text=name, anchor="w", fill=FG_DIM, font=FONT_S)
        if used:
            ux = tx + self.fs.measure(name) + 10
            used = fit_text(self.fs, used, tx + room - ux)
            if used:
                self.create_text(ux, mid + 11, text=used, anchor="w", fill=mix(FG_DIM, fill, 0.4), font=FONT_S)
        if self.stat:
            self.create_text(right, mid + 11, text=self.stat, anchor="e", fill=FG_DIM, font=FONT_S)


class WinRow(tk.Canvas):
    H = 46

    def __init__(self, parent, app, pid, on_toggle):
        tk.Canvas.__init__(self, parent, height=self.H, bg=parent.cget("bg"), highlightthickness=0, bd=0, cursor="hand2")
        self.app, self.pid = app, pid
        self.state = {}
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Double-1>", lambda _e: on_toggle(pid))
        self.bind("<Motion>", self.on_motion)
        self.bind("<Leave>", lambda _e: self.delete("tip"))

    def update_state(self, **kw):
        if kw != self.state:
            self.state = kw
            self.redraw()

    def redraw(self):
        w = self.winfo_width()
        s = self.state
        if w < 120 or not s:
            return
        self.delete("all")
        mid = self.H / 2
        round_rect(self, 1, 1, w - 1, self.H - 1, 12, fill=BG3, outline=BORDER)
        self.create_text(18, mid, text="%d" % s["n"], fill=FG_DIM, font=FONT_B)
        img = self.app.pre_avatar(s["uid"], 30) if s["uid"] is not None else None
        if img is not None:
            self.create_image(58, mid, image=img)
        else:
            self.create_oval(43, mid - 15, 73, mid + 15, fill=BG, outline=BORDER)
            self.create_text(58, mid, text=(s["name"][:1] or "?").upper(), fill=FG_DIM, font=FONT_B)
        self.create_text(90, mid, text="PID %d" % s["pid"], anchor="w", fill=FG_DIM, font=FONT_S)
        self.create_text(170, mid, text=s["pos"], anchor="w", fill=FG, font=FONT_S)
        self.create_text(w - 14, mid, text="In grid" if s["in_grid"] else "Out of grid", anchor="e",
                         fill=GREEN if s["in_grid"] else FG_DIM, font=FONT_S)

    def on_motion(self, e):
        self.delete("tip")
        s = self.state
        if s and 43 <= e.x <= 73:
            t = self.create_text(84, self.H / 2, text=s["name"], anchor="w", fill=FG, font=FONT_S, tags="tip")
            bx = self.bbox(t)
            r = self.create_rectangle(bx[0] - 7, bx[1] - 3, bx[2] + 7, bx[3] + 3, fill=BG, outline=ACCENT, tags="tip")
            self.tag_raise(t, r)


class PresetCard(tk.Canvas):
    H = 108

    def __init__(self, parent, app, idx, preset, names, on_click, on_double):
        tk.Canvas.__init__(self, parent, height=self.H, bg=parent.cget("bg"), highlightthickness=0, bd=0, cursor="hand2")
        self.app, self.idx, self.p, self.names = app, idx, preset, names
        self.sel = idx == app.pre_sel_idx
        self.hits = []
        self.fn = tkfont.Font(font=FONT_S)
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Button-1>", lambda _e: on_click(idx))
        self.bind("<Double-1>", lambda _e: on_double(idx))
        self.bind("<Motion>", self.on_motion)
        self.bind("<Leave>", lambda _e: self.delete("tip"))

    def set_sel(self, v):
        if self.sel != v:
            self.sel = v
            self.redraw()

    def opts(self):
        return self.app.settings.get("preset_opts") or {}

    def redraw(self):
        w = self.winfo_width()
        if w < 120:
            return
        app, p = self.app, self.p
        self.delete("all")
        self.hits = []
        fill = CARD_SEL if self.sel else BG3
        if self.sel:
            round_rect(self, 0, 0, w, self.H, 18, fill=mix(BG2, ACCENT, 0.08), outline="")
        round_rect(self, 5, 7, w - 5, self.H - 1, 14, fill=mix(BG2, "#000000", 0.5), outline="")
        round_rect(self, 3, 3, w - 3, self.H - 5, 14, fill=fill, outline=ACCENT if self.sel else BORDER)
        self.create_line(18, 4.5, w - 18, 4.5, fill=mix(fill, "#ffffff", 0.08))
        thumb = app.pre_thumb(p.get("image"), 64)
        if thumb is not None:
            self.create_image(20 + 32, 22 + 32, image=thumb)
        else:
            round_rect(self, 20, 22, 84, 86, 14, fill=mix(BG, ACCENT, 0.12), outline=mix(BORDER, ACCENT, 0.4))
            self.create_text(52, 54, text=(p["name"][:1] or "?").upper(), fill=ACCENT_TXT, font=FONT_H)
        ids = p.get("accounts") or []
        saved = time.strftime("%Y-%m-%d %H:%M", time.localtime(p["saved"])) if p.get("saved") else "-"
        label = "%d account(s)" % len(ids) if ids else "selected accounts"
        ph = self.fn.metrics("linespace") + 10
        pw = self.fn.measure(label) + 20
        pr = w - 20
        round_rect(self, pr - pw, 22, pr, 22 + ph, ph / 2, fill=mix(fill, ACCENT, 0.14), outline=mix(fill, ACCENT, 0.4))
        self.create_text(pr - pw / 2, 22 + ph / 2, text=label, fill=ACCENT_TXT, font=FONT_S)
        self.create_text(pr, 22 + ph + 14, text=saved, anchor="e", fill=mix(FG_DIM, fill, 0.2), font=FONT_S)
        tf = tkfont.Font(font=("Segoe UI Semibold", 11))
        self.create_text(104, 32, text=fit_text(tf, p["name"], pr - pw - 104 - 14), anchor="w", fill=FG,
                         font=("Segoe UI Semibold", 11))
        x0, cy = 104, 72
        room = w - x0 - 20
        if not ids:
            self.create_text(x0, cy, text="(uses the accounts selected on the left)", anchor="w", fill=FG_DIM, font=FONT_S)
        else:
            size, step = 28, 19
            fit = max(1, (room - size) // step + 1)
            shown = ids if len(ids) <= fit else ids[:max(1, fit - 1)]
            for k, uid in enumerate(shown):
                x = x0 + k * step
                img = app.pre_avatar(uid, size)
                nm = self.names.get(uid, "(deleted account)")
                self.create_oval(x - 2, cy - size / 2 - 2, x + size + 2, cy + size / 2 + 2, fill=fill,
                                 outline=mix(fill, "#ffffff", 0.14))
                if img is not None:
                    self.create_image(x + size / 2, cy, image=img)
                else:
                    self.create_oval(x, cy - size / 2, x + size, cy + size / 2, fill=BG, outline=BORDER)
                    self.create_text(x + size / 2, cy, text=(nm[:1] or "?").upper(), fill=FG_DIM, font=FONT_S)
                self.hits.append((x, x + step, nm))
            if len(shown) < len(ids):
                x = x0 + len(shown) * step
                self.create_oval(x - 2, cy - size / 2 - 2, x + size + 2, cy + size / 2 + 2, fill=mix(fill, ACCENT, 0.18),
                                 outline=mix(fill, ACCENT, 0.4))
                self.create_text(x + size / 2, cy, text="+%d" % (len(ids) - len(shown)), fill=ACCENT_TXT, font=FONT_S)

    def on_motion(self, e):
        self.delete("tip")
        for x1, x2, nm in self.hits:
            if x1 <= e.x <= x2 and 56 <= e.y <= 90:
                cx = min(max((x1 + x2) / 2, 60), max(60, self.winfo_width() - 60))
                t = self.create_text(cx, 48, text=nm, fill=FG, font=FONT_S, tags="tip")
                bx = self.bbox(t)
                r = self.create_rectangle(bx[0] - 7, bx[1] - 3, bx[2] + 7, bx[3] + 3, fill=BG, outline=ACCENT, tags="tip")
                self.tag_raise(t, r)
                return


def comma(txt):
    return txt.replace(".", ",")


def draw_spark(cv, vals, color, kind):
    cv.delete("all")
    w, h = cv.winfo_width(), cv.winfo_height()
    if w < 20 or h < 8 or len(vals) < 2:
        return
    vals = list(vals)
    lo, hi = min(vals), max(vals)
    if kind == "cpu":
        lo, hi = 0.0, max(hi * 1.2, 5.0)
    else:
        span = max(hi - lo, 64.0)
        mid = (hi + lo) / 2.0
        lo, hi = mid - span / 2.0, mid + span / 2.0
    pad = 3
    step = (w - 2 * pad) / float(MON_HIST - 1)
    n = len(vals)
    pts = []
    for i, v in enumerate(vals):
        x = w - pad - (n - 1 - i) * step
        y = h - pad - (v - lo) / (hi - lo) * (h - 2 * pad)
        pts += [x, y]
    cv.create_polygon([pts[0], h - pad] + pts + [pts[-2], h - pad], fill=mix(BG2, color, 0.22), outline="")
    cv.create_line(*pts, fill=color, width=1.6)


class MonCard(RFrame):
    # One live card per Roblox window: preview, CPU/RAM graphs, uptime, quick controls
    W, H = 150, 262     # only minimums: the grid stretches the width, the height follows the content (_fit)

    def __init__(self, parent, pid, app):
        RFrame.__init__(self, parent, width=self.W, height=self.H, radius=16, inset=12)
        self._pkey = None
        self.pid, self.app, self.photo = pid, app, None
        inn = self.inner
        self.lb_title = mklabel(inn, "", font=("Segoe UI", 10, "bold"))
        self.lb_title.pack(anchor="w")
        self.subrow = tk.Frame(inn, bg=inn.cget("bg"))
        self.subrow.pack(fill="x")
        self.subrow.grid_columnconfigure(1, weight=1)
        self.lb_sub = mklabel(self.subrow, "Roblox", dim=True, font=FONT_S)
        self.lb_sub.grid(row=0, column=0, sticky="w")
        self.lb_up = mklabel(self.subrow, "", dim=True, font=FONT_S)
        self.lb_up.grid(row=0, column=1, sticky="e")
        self._stack = False
        self.subrow.bind("<Configure>", lambda _e: self._lay_sub())
        self.prev = tk.Canvas(inn, width=40, height=MON_PREV_H, bg="#0e1016", highlightthickness=0, bd=0)
        self.prev.pack(fill="x", pady=(6, 6))
        self.prev.bind("<Configure>", lambda _e: self._draw_prev())
        self.lb_cpu, self.sp_cpu = self._row(inn)
        self.lb_ram, self.sp_ram = self._row(inn)
        self.bot = tk.Frame(inn, bg=inn.cget("bg"))
        self.bot.pack(fill="x", pady=(6, 0))
        self.btns = [
            mkbtn(self.bot, "Size", lambda: app.mon_resize(pid), "normal", padx=7, pady=3),
            mkbtn(self.bot, "Focus", lambda: app.mon_focus(pid), "normal", padx=7, pady=3),
            mkbtn(self.bot, "Min", lambda: app.mon_minimize(pid), "normal", padx=7, pady=3),
            mkbtn(self.bot, "Close", lambda: app.mon_close(pid), "danger", padx=7, pady=3),
        ]
        self._bmode = None
        self.bot.bind("<Configure>", lambda _e: self._lay_btns())

    def _lay_btns(self):
        # one row of 4 buttons when they fit, otherwise 2 x 2 - never cut off
        w = self.bot.winfo_width()
        if w < 30:
            return
        need = sum(b.w + 6 for b in self.btns)
        mode = 1 if need <= w else 2
        if mode == self._bmode:
            return
        self._bmode = mode
        cols = 4 if mode == 1 else 2
        for c in range(4):
            self.bot.grid_columnconfigure(c, weight=1 if c < cols else 0)
        for i, b in enumerate(self.btns):
            b.grid(row=i // cols, column=i % cols, padx=3, pady=2)
        self.after_idle(self._fit)

    def _lay_sub(self):
        # status and uptime side by side, or one under the other when the card is narrow
        w = self.subrow.winfo_width()
        if w < 30:
            return
        stack = w < self.lb_sub.winfo_reqwidth() + self.lb_up.winfo_reqwidth() + 8
        if stack == self._stack:
            return
        self._stack = stack
        if stack:
            self.lb_up.grid_configure(row=1, column=0, columnspan=2, sticky="w")
        else:
            self.lb_up.grid_configure(row=0, column=1, columnspan=1, sticky="e")
        self.after_idle(self._fit)

    def _fit(self):
        # the card is exactly as tall as its content, so nothing at the bottom gets clipped
        try:
            self.inner.update_idletasks()
            need = self.inner.winfo_reqheight() + 2 * self.inset
            if abs(int(float(self.cget("height"))) - need) > 1:
                self.configure(height=need)
        except tk.TclError:
            pass

    @staticmethod
    def _row(parent):
        row = tk.Frame(parent, bg=parent.cget("bg"))
        row.pack(fill="x", pady=2)
        lb = mklabel(row, "", font=FONT, width=13, anchor="w")
        lb.pack(side="left")
        sp = tk.Canvas(row, height=20, bg=BG2, highlightthickness=1, highlightbackground=BORDER, bd=0)
        sp.pack(side="left", fill="x", expand=True)
        return lb, sp

    def refresh(self):
        a, pid = self.app, self.pid
        uid = a.pid_uid(pid)
        acc = a.find(uid) if uid is not None else None
        self.lb_title.config(text=acc["name"] if acc else "Roblox  PID %d" % pid)
        cpu, mem = a.stats.get(pid, (None, 0))
        self.lb_cpu.config(text="CPU  " + (comma("%.1f%%" % cpu) if cpu is not None else "-"))
        self.lb_ram.config(text="RAM  " + comma("%.2f GB" % (mem / 1024.0)))
        up = int(time.time() - a.mon_start.get(pid, time.time()))
        if up >= 3600:
            self.lb_up.config(text="open %dh %02dm" % (up // 3600, up % 3600 // 60))
        else:
            self.lb_up.config(text="open %dm %02ds" % (up // 60, up % 60))
        st = a.ingame_since.get(uid) if uid is not None else None
        if uid is None:
            self.lb_sub.config(text="Roblox  (not started here)", fg=FG_DIM)
        elif st and st[0] == pid:
            g = int(time.time() - st[1])
            self.lb_sub.config(text="In game  %s" % (("%dh %02dm" % (g // 3600, g % 3600 // 60)) if g >= 3600
                                                    else ("%dm %02ds" % (g // 60, g % 60))), fg=GREEN)
        elif st is None and uid in a.own_pres:
            self.lb_sub.config(text="Not in a game", fg=FG_DIM)
        else:
            self.lb_sub.config(text="checking game status...", fg=FG_DIM)
        hist = a.mon_hist.get(pid)
        if hist:
            draw_spark(self.sp_cpu, hist["cpu"], "#3b82f6", "cpu")
            draw_spark(self.sp_ram, hist["mem"], "#8b5cf6", "mem")
        self._draw_prev()
        self._lay_sub()
        self.after_idle(self._fit)

    def _draw_prev(self):
        # the preview picture is scaled down to the card width (never scaled up)
        a, pid = self.app, self.pid
        cw = max(40, self.prev.winfo_width())
        im = a.mon_frame.get(pid)
        key = (a.mon_frame_ver.get(pid, 0), cw, im is None)
        if key == self._pkey:
            return
        self._pkey = key
        self.prev.delete("all")
        if im is None:
            msg = "Install Pillow for previews" if Image is None else "waiting for window..."
            self.prev.create_text(cw // 2, MON_PREV_H // 2, text=msg, fill=FG_DIM, font=FONT_S)
            return
        iw, ih = im.size
        sc = min(1.0, (cw - 2) / float(iw), MON_PREV_H / float(ih))
        if sc < 1.0:
            im = im.resize((max(1, int(iw * sc)), max(1, int(ih * sc))), Image.BILINEAR)
        self.photo = ImageTk.PhotoImage(im)
        self.prev.create_image(cw // 2, MON_PREV_H // 2, image=self.photo)


def wrap_lines(text, font, maxw, maxlines=2):
    f = tkfont.Font(font=font)
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if f.measure(t) <= maxw:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    lines.append(cur)
    cut = len(lines) > maxlines
    lines = lines[:maxlines]
    for i, ln in enumerate(lines):
        last = cut and i == len(lines) - 1
        if last or f.measure(ln) > maxw:
            while ln and f.measure(ln + "\u2026") > maxw:
                ln = ln[:-1]
            lines[i] = ln + "\u2026"
    return lines


class GameTile(tk.Canvas):
    # One search result: game icon, name, players online, like ratio, place id
    W, H, ICON = 170, 252, 150

    def __init__(self, parent, game, on_click, on_double):
        tk.Canvas.__init__(self, parent, width=self.W, height=self.H, bg=parent.cget("bg"),
                           highlightthickness=0, bd=0, cursor="hand2")
        self.game, self.photo = game, None
        self.sel = self.hover = False
        self.lines = wrap_lines(game["name"], FONT_B, self.W - 24, 2)
        self.bind("<Enter>", lambda _e: self._set(hover=True))
        self.bind("<Leave>", lambda _e: self._set(hover=False))
        self.bind("<Button-1>", lambda _e: on_click(self))
        self.bind("<Double-Button-1>", lambda _e: on_double(self))
        self.draw()

    def _set(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.draw()

    def set_sel(self, v):
        self._set(sel=v)

    def set_icon(self, photo):
        self.photo = photo
        self.draw()

    def draw(self):
        W, H, I = self.W, self.H, self.ICON
        self.delete("all")
        fill = CARD_SEL if self.sel else (mix(BG3, "#ffffff", 0.05) if self.hover else BG3)
        border = ACCENT if self.sel else (mix(BORDER, ACCENT, 0.5) if self.hover else BORDER)
        round_rect(self, 1, 1, W - 1, H - 1, 16, fill=fill, outline=border)
        x0, y0 = (W - I) // 2, 10
        if self.photo is not None:
            self.create_image(W // 2, y0 + I // 2, image=self.photo)
        else:
            round_rect(self, x0, y0, x0 + I, y0 + I, 14, fill=BG2, outline=BORDER)
            self.create_text(W // 2, y0 + I // 2, text=(self.game["name"][:1] or "?").upper(), fill=FG_DIM,
                             font=("Segoe UI", 28, "bold"))
        y = y0 + I + 8
        for ln in self.lines:
            self.create_text(12, y, text=ln, anchor="nw", fill=FG, font=FONT_B)
            y += 16
        sy = H - 34
        p = self.game.get("players")
        if isinstance(p, int):
            self.create_oval(13, sy - 3, 19, sy + 3, fill=GREEN, outline="")
            self.create_text(25, sy, text="{:,} playing".format(p), anchor="w", fill=FG_DIM, font=FONT_S)
        up, down = self.game.get("up") or 0, self.game.get("down") or 0
        if up + down > 0:
            pct = int(round(100.0 * up / (up + down)))
            self.create_text(W - 12, sy, text="%d%%" % pct, anchor="e", font=FONT_S,
                             fill=GREEN if pct >= 80 else (FG if pct >= 60 else RED))
        self.create_text(12, H - 16, text="ID  " + self.game["place"], anchor="w", fill=FG_DIM, font=FONT_S)


def make_round_icon(data, size, radius):
    # PNG bytes -> Pillow image with rounded corners; None when Pillow is not installed
    if Image is None:
        return None
    from PIL import ImageDraw
    im = Image.open(io.BytesIO(data)).convert("RGBA").resize((size, size), Image.LANCZOS)
    big = size * 4
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, big - 1, big - 1), radius=radius * 4, fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(im, (0, 0), mask)
    return out


class ServerTile(tk.Canvas):
    # One public server: game icon, players count + bar, ping / fps, job id
    W, H, ICON = 268, 112, 56

    def __init__(self, parent, server, letter, on_click, on_double):
        tk.Canvas.__init__(self, parent, width=self.W, height=self.H, bg=parent.cget("bg"),
                           highlightthickness=0, bd=0, cursor="hand2")
        self.server = server
        self.letter = (letter or "?")[:1].upper()
        self.icon = None
        self.sel = self.hover = False
        self.bind("<Enter>", lambda _e: self._set(hover=True))
        self.bind("<Leave>", lambda _e: self._set(hover=False))
        self.bind("<Button-1>", lambda _e: on_click(self))
        self.bind("<Double-Button-1>", lambda _e: on_double(self))
        self.draw()

    def _set(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.draw()

    def set_sel(self, v):
        self._set(sel=v)

    def set_icon(self, photo):
        self.icon = photo
        self.draw()

    def draw(self):
        W, H, I = self.W, self.H, self.ICON
        s = self.server
        self.delete("all")
        fill = CARD_SEL if self.sel else (mix(BG3, "#ffffff", 0.05) if self.hover else BG3)
        border = ACCENT if self.sel else (mix(BORDER, ACCENT, 0.5) if self.hover else BORDER)
        round_rect(self, 1, 1, W - 1, H - 1, 16, fill=fill, outline=border)
        x0, y0 = 12, 12
        if self.icon is not None:
            self.create_image(x0 + I // 2, y0 + I // 2, image=self.icon)
        else:
            round_rect(self, x0, y0, x0 + I, y0 + I, 12, fill=BG2, outline=BORDER)
            self.create_text(x0 + I // 2, y0 + I // 2, text=self.letter, fill=FG_DIM, font=("Segoe UI", 20, "bold"))
        tx = x0 + I + 12
        pl, mx = s.get("playing"), s.get("maxPlayers")
        self.create_text(tx, y0 - 1, text="%s / %s" % (pl if pl is not None else "?", mx or "?"),
                         anchor="nw", fill=FG, font=FONT_BIG)
        self.create_text(W - 12, y0 + 10, text="players", anchor="e", fill=FG_DIM, font=FONT_S)
        bx0, bx1, by = tx, W - 12, y0 + 30
        round_rect(self, bx0, by, bx1, by + 6, 3, fill=BG2, outline="")
        if isinstance(pl, int) and mx:
            frac = max(0.0, min(1.0, pl / float(mx)))
            if frac > 0:
                col = GREEN if frac < 0.6 else ("#f0b84a" if frac < 0.9 else RED)
                round_rect(self, bx0, by, bx0 + max(6, int((bx1 - bx0) * frac)), by + 6, 3, fill=col, outline="")
        ping, fps = s.get("ping"), s.get("fps")
        bits = []
        if isinstance(ping, (int, float)):
            bits.append("%d ms" % ping)
        if isinstance(fps, (int, float)) and fps:
            bits.append("%d FPS" % fps)
        self.create_text(tx, y0 + 44, text="   \u2022   ".join(bits) or "no stats", anchor="nw",
                         fill=FG_DIM, font=FONT_S)
        self.create_line(12, 82, W - 12, 82, fill=BORDER)
        jid = s.get("id", "")
        self.create_text(12, H - 15, text="Job  " + (jid[:22] + "\u2026" if len(jid) > 22 else jid),
                         anchor="w", fill=FG_DIM, font=FONT_S)


# ---------------------------------------------------------------- play statistics (Home charts)
def load_sessions():
    sess, afk = [], {}
    try:
        with open(STATS_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        sess = [x for x in d.get("sessions", []) if isinstance(x, dict) and "s" in x and "e" in x]
        afk = d.get("afk") or {}
    except (OSError, ValueError, AttributeError):
        pass
    cutoff = time.time() - 400 * 86400
    return {"sessions": [x for x in sess if x["e"] >= cutoff][-20000:], "afk": afk}


def save_sessions(db):
    os.makedirs(APP_DIR, exist_ok=True)
    txt = None
    for _ in range(5):
        try:
            txt = json.dumps(db, ensure_ascii=False, separators=(",", ":"))
            break
        except RuntimeError:
            time.sleep(0.05)
    if txt is None:
        return
    with _SAVE_LOCK:
        tmp = STATS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(txt)
        os.replace(tmp, STATS_FILE)


def fmt_dur(sec):
    sec = int(sec)
    if sec >= 3600:
        return "%dh %02dm" % (sec // 3600, sec % 3600 // 60)
    if sec >= 60:
        return "%dm" % (sec // 60)
    return "%ds" % sec


def fmt_axis(sec):
    if sec >= 3600:
        return "%dh" % (sec // 3600) if sec % 3600 == 0 else "%.1fh" % (sec / 3600.0)
    return "%dm" % (sec // 60)


def stats_window_start(now, days):
    if not days:
        return None
    d0 = _dt.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    return (d0 - _dt.timedelta(days=days - 1)).timestamp()


def stats_aggregate(sessions, now, days):
    # days: 7 / 30 / None (all time). Everything is clipped to the window and split into local hours.
    ws = stats_window_start(now, days)
    hours, by_acc, by_place = {}, {}, {}
    total = count = longest = 0
    for r in sessions:
        a = max(r["s"], ws) if ws else r["s"]
        b = min(r["e"], now)
        if b - a < 1 or b - a > 400 * 86400:
            continue
        dur = b - a
        total += dur
        count += 1
        longest = max(longest, dur)
        acc = by_acc.setdefault(r.get("u"), [r.get("n") or str(r.get("u")), 0])
        acc[0] = r.get("n") or acc[0]
        acc[1] += dur
        pk = r.get("p") or r.get("g") or "?"
        pl = by_place.setdefault(pk, [r.get("g") or ("Place " + pk if r.get("p") else "Unknown game"), 0])
        if r.get("g"):
            pl[0] = r["g"]
        pl[1] += dur
        t = a
        while t < b:
            lt = time.localtime(t)
            h0 = t - lt.tm_min * 60 - lt.tm_sec
            nxt = h0 + 3600
            hours[h0] = hours.get(h0, 0) + (min(b, nxt) - t)
            t = nxt
    per_hour, per_wd, per_day = [0] * 24, [0] * 7, {}
    for h0, sec in hours.items():
        lt = time.localtime(h0 + 1)
        per_hour[lt.tm_hour] += sec
        per_wd[lt.tm_wday] += sec
        k = (lt.tm_year, lt.tm_mon, lt.tm_mday)
        per_day[k] = per_day.get(k, 0) + sec
    today = _dt.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    if days:
        nd = days
    elif per_day:
        first = _dt.datetime(*min(per_day))
        nd = min(90, max(7, (today - first).days + 1))
    else:
        nd = 7
    day_labels, day_vals = [], []
    for i in range(nd - 1, -1, -1):
        d = today - _dt.timedelta(days=i)
        day_labels.append("%02d.%02d" % (d.day, d.month))
        day_vals.append(per_day.get((d.year, d.month, d.day), 0))
    return {
        "total": total, "count": count, "avg": total / count if count else 0, "longest": longest,
        "day_labels": day_labels, "day_vals": day_vals, "per_hour": per_hour, "per_wd": per_wd,
        "by_acc": sorted(((v[0], v[1]) for v in by_acc.values()), key=lambda x: -x[1]),
        "by_place": sorted(((v[0], v[1]) for v in by_place.values()), key=lambda x: -x[1]),
        "ws": ws,
    }


def _nice_axis(v):
    steps = [60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 14400, 21600, 43200, 86400, 172800]
    raw = v / 4.0
    step = next((x for x in steps if x >= raw), steps[-1])
    return step, step * max(1, int(math.ceil(v / float(step))))


def _chart_empty(cv, w, h, text="No data yet - it appears once an account is in a game."):
    cv.create_text(w / 2, h / 2, text=text, fill=FG_DIM, font=FONT_S)


def draw_vbars(cv, labels, vals, color, hi=None, label_every=None):
    cv.delete("all")
    w, h = cv.winfo_width(), cv.winfo_height()
    cv._bars = []
    if w < 80 or h < 80:
        return
    if not any(vals):
        _chart_empty(cv, w, h)
        return
    pl, pr, pt, pb = 38, 8, 22, 20
    pw, ph = w - pl - pr, h - pt - pb
    step, ymax = _nice_axis(max(vals))
    for k in range(int(ymax // step) + 1):
        y = pt + ph - ph * (k * step) / float(ymax)
        cv.create_line(pl, y, w - pr, y, fill=BORDER)
        cv.create_text(pl - 6, y, text=fmt_axis(k * step), anchor="e", fill=FG_DIM, font=FONT_S)
    n = len(vals)
    slot = pw / float(n)
    bw = max(2.0, slot * 0.68)
    every = label_every or max(1, int(math.ceil(n * 32.0 / pw)))
    for i, v in enumerate(vals):
        cx = pl + slot * (i + 0.5)
        x1, x2 = cx - bw / 2, cx + bw / 2
        bh = ph * v / float(ymax)
        col = ACCENT_TXT if i == hi else color
        if bh >= 1:
            if bw >= 8:
                round_rect(cv, x1, pt + ph - max(bh, 6), x2, pt + ph, 3, fill=col, outline="")
            else:
                cv.create_rectangle(x1, pt + ph - bh, x2, pt + ph, fill=col, outline="")
        if (i % every == 0) if label_every else ((n - 1 - i) % every == 0):
            cv.create_text(cx, h - pb + 11, text=labels[i], fill=FG_DIM, font=FONT_S)
        cv._bars.append((pl + slot * i, pl + slot * (i + 1), labels[i], v))
    cv._geo = (pt, pt + ph)
    cv.create_text(pl, 8, anchor="w", text="", tags="ro", fill=FG, font=FONT_S)
    if not getattr(cv, "_hover_bound", False):
        cv._hover_bound = True

        def move(e):
            cv.delete("hov")
            for x1, x2, lab, v in getattr(cv, "_bars", []):
                if x1 <= e.x < x2:
                    cv.itemconfigure("ro", text="%s   %s" % (lab, fmt_dur(v)))
                    y1, y2 = cv._geo
                    cv.create_rectangle(x1 + 1, y1, x2 - 1, y2, outline=ACCENT, tags="hov")
                    return
            cv.itemconfigure("ro", text="")

        cv.bind("<Motion>", move)
        cv.bind("<Leave>", lambda _e: (cv.delete("hov"), cv.itemconfigure("ro", text="")))


def draw_hbars(cv, items, color, max_rows=8):
    cv.delete("all")
    w, h = cv.winfo_width(), cv.winfo_height()
    if w < 120 or h < 60:
        return
    if not items:
        _chart_empty(cv, w, h)
        return
    f = tkfont.Font(font=FONT)
    rows = items[:max_rows]
    lab_w = min(170, int(w * 0.4))
    val_w = 66
    x0 = lab_w + 8
    rh = min(26, max(18, (h - 10) // max(len(rows), 1)))
    mx = float(rows[0][1]) or 1.0
    for i, (lab, v) in enumerate(rows):
        yc = 8 + i * rh + rh / 2
        while len(lab) > 1 and f.measure(lab) > lab_w:
            lab = lab[:-2].rstrip() + "\u2026"
        cv.create_text(2, yc, text=lab, anchor="w", fill=FG, font=FONT)
        bl = max(3.0, (w - x0 - val_w) * v / mx)
        round_rect(cv, x0, yc - 6, x0 + bl, yc + 6, 5, fill=color, outline="")
        cv.create_text(x0 + bl + 6, yc, text=fmt_dur(v), anchor="w", fill=FG_DIM, font=FONT_S)
    if len(items) > max_rows:
        cv.create_text(2, 8 + len(rows) * rh + 6, text="+ %d more" % (len(items) - max_rows), anchor="w",
                       fill=FG_DIM, font=FONT_S)


class StatTile(RFrame):
    def __init__(self, parent, caption):
        RFrame.__init__(self, parent, radius=14, inset=10, height=64, width=90)
        self.val = mklabel(self.inner, "-", font=FONT_BIG)
        self.val.pack(anchor="w")
        mklabel(self.inner, caption, dim=True, font=FONT_S).pack(anchor="w")

    def set(self, text):
        self.val.config(text=text)


class ChartCard(RFrame):
    def __init__(self, parent, title, subtitle, drawer, height=250):
        RFrame.__init__(self, parent, radius=16, inset=12, height=height, width=240)
        mklabel(self.inner, title, font=FONT_B).pack(anchor="w")
        mklabel(self.inner, subtitle, dim=True, font=FONT_S).pack(anchor="w")
        self.cv = tk.Canvas(self.inner, bg=self.fill, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True, pady=(6, 0))
        self.drawer, self.data = drawer, None
        self.cv.bind("<Configure>", lambda _e: self.redraw())

    def set_data(self, *args):
        self.data = args
        self.redraw()

    def redraw(self):
        if self.data is not None:
            self.drawer(self.cv, *self.data)


# ---------------------------------------------------------------- ui helpers
class RToggle(tk.Canvas):
    # Modern radio / checkbox drawn on a canvas; works like the Tk widgets it replaces
    def __init__(self, parent, text, var, cmd=None, value=None, radio=False, font=FONT):
        self.f = tkfont.Font(font=font)
        tk.Canvas.__init__(self, parent, bg=parent.cget("bg"), highlightthickness=0, bd=0, cursor="hand2", height=26)
        self.text, self.var, self.cmd, self.value, self.radio, self.font = text, var, cmd, value, radio, font
        self.state, self.hov, self.fg = "normal", False, None
        self._fit()
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))
        self._tid = var.trace_add("write", self._tr)
        tk.Canvas.bind(self, "<Destroy>", self._gone, "+")

    def _fit(self):
        tk.Canvas.configure(self, width=30 + self.f.measure(self.text) + 8)
        self.draw()

    def _tr(self, *_a):
        try:
            self.draw()
        except tk.TclError:
            pass

    def _gone(self, _e):
        try:
            self.var.trace_remove("write", self._tid)
        except Exception:
            pass

    def _hover(self, v):
        self.hov = v
        self.draw()

    def _click(self, _e):
        if self.state == "disabled":
            return
        if self.radio:
            self.var.set(self.value)
        else:
            self.var.set(not bool(self.var.get()))
        if self.cmd:
            self.cmd()

    def invoke(self):
        self._click(None)

    def select(self):
        self.var.set(self.value if self.radio else True)

    def deselect(self):
        if not self.radio:
            self.var.set(False)

    def configure(self, cnf=None, **kw):
        ch = False
        for k in ("state", "text", "fg"):
            if k in kw:
                setattr(self, k, kw.pop(k))
                ch = True
        if cnf or kw:
            tk.Canvas.configure(self, cnf, **kw)
        if ch:
            self._fit()

    config = configure

    def draw(self):
        self.delete("all")
        on = (self.var.get() == self.value) if self.radio else bool(self.var.get())
        dis = self.state == "disabled"
        ink = mix(BORDER, "#ffffff", 0.32 if self.hov else 0.2)
        cy = 13
        if dis:
            ink = BORDER
        if self.radio:
            if on and not dis:
                self.create_oval(2, cy - 9, 20, cy + 9, outline=mix(BG2, ACCENT, 0.28), width=2)
            self.create_oval(4, cy - 7, 18, cy + 7, fill=inset_color(), outline=ACCENT if on and not dis else ink, width=2)
            if on:
                self.create_oval(8, cy - 3, 14, cy + 3, fill=FG_DIM if dis else ACCENT, outline="")
        else:
            if on and not dis:
                round_rect(self, 1, cy - 10, 21, cy + 10, 7, fill=mix(BG2, ACCENT, 0.18), outline="")
            round_rect(self, 3, cy - 8, 19, cy + 8, 5, fill=(FG_DIM if dis else ACCENT) if on else inset_color(),
                       outline=(FG_DIM if dis else ACCENT) if on else ink)
            if on:
                r, g, b = _rgb(ACCENT)
                tick = "#071018" if (r * 0.299 + g * 0.587 + b * 0.114) > 150 else "#ffffff"
                self.create_line(7, cy, 10, cy + 3, 15, cy - 3, fill=tick, width=2, capstyle="round", joinstyle="round")
        self.create_text(28, cy, text=self.text, anchor="w", font=self.font,
                         fill=FG_DIM if dis else (self.fg or FG))


class GlowBadge(tk.Canvas):
    # Solid status badge (green / red); falls back to a shorter label when there is little room
    GM = 2

    def __init__(self, parent, text="", fg=None):
        tk.Canvas.__init__(self, parent, bg=parent.cget("bg"), highlightthickness=0, bd=0)
        self.text, self.col, self.idx = text, fg or BAD_RED, 0
        self.f = tkfont.Font(font=FONT_B)
        self._img = None
        self.draw()

    def configure(self, cnf=None, **kw):
        ch = False
        if "text" in kw:
            self.text = kw.pop("text")
            ch = True
        if "fg" in kw:
            self.col = kw.pop("fg")
            ch = True
        if cnf or kw:
            tk.Canvas.configure(self, cnf, **kw)
        if ch:
            self.draw()

    config = configure

    def labels(self):
        head, sep, tail = self.text.partition(": ")
        return [self.text, "Multi: " + tail, tail] if sep and tail else [self.text]

    def static_widths(self):
        # worst-case widths of the three label variants
        pad = 28 + 2 * self.GM
        return [self.f.measure(t) + pad for t in ("Multi-instance: NOT ACTIVE", "Multi: NOT ACTIVE", "NOT ACTIVE")]

    def set_variant(self, idx):
        if idx != self.idx:
            self.idx = idx
            self.draw()

    def draw(self):
        gm = self.GM
        labels = self.labels()
        label = labels[min(self.idx, len(labels) - 1)]
        w, h = self.f.measure(label) + 28, 30
        tk.Canvas.configure(self, width=w + 2 * gm, height=h + 2 * gm)
        self.delete("all")
        fill, edge = mix(self.col, "#000000", 0.22), mix(self.col, "#ffffff", 0.18)
        img = soft_img(w, h, 15, fill, None, edge, None, gm, 0.10)
        if img is not None:
            self._img = img
            self.create_image(0, 0, anchor="nw", image=img)
        else:
            round_rect(self, gm, gm, gm + w, gm + h, 15, fill=fill, outline=edge)
        self.create_text(gm + w / 2, gm + h / 2, text=label, fill="#ffffff", font=FONT_B)


def ram_color(pct):
    # green < 50, amber 50-75, orange 75-90, red > 90; colors blend smoothly between the zones
    stops = ((0, GREEN), (45, GREEN), (55, AMBER), (72, AMBER), (80, ORANGE), (88, ORANGE), (94, BAD_RED),
             (100, BAD_RED))
    pct = max(0.0, min(100.0, pct))
    for (p1, c1), (p2, c2) in zip(stops, stops[1:]):
        if pct <= p2:
            return mix(c1, c2, (pct - p1) / float(p2 - p1)) if p2 > p1 else c2
    return stops[-1][1]


class MeterBar(tk.Canvas):
    # Slim progress bar; width and color glide to the new value. Roblox share is drawn as a darker part of the bar
    def __init__(self, parent):
        tk.Canvas.__init__(self, parent, height=12, bg=parent.cget("bg"), highlightthickness=0, bd=0)
        self.frac = self.part = self.tfrac = self.tpart = 0.0
        self.color = self.tcolor = ram_color(0)
        self._job = None
        self.bind("<Configure>", lambda _e: self.draw())
        self.bind("<Destroy>", self._gone, "+")

    def _gone(self, _e):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def set(self, frac, part, color=None):
        self.tfrac, self.tpart = max(0.0, min(1.0, frac)), max(0.0, min(1.0, part))
        self.tcolor = color or ram_color(self.tfrac * 100)
        if self._job is None:
            self._step()

    def _step(self):
        self._job = None
        k = 0.3
        self.frac += (self.tfrac - self.frac) * k
        self.part += (self.tpart - self.part) * k
        self.color = mix(self.color, self.tcolor, k)
        gap = sum(abs(a - b) for a, b in zip(_rgb(self.color), _rgb(self.tcolor)))
        done = abs(self.tfrac - self.frac) < 0.002 and abs(self.tpart - self.part) < 0.002 and gap < 6
        if done:
            self.frac, self.part, self.color = self.tfrac, self.tpart, self.tcolor
        self.draw()
        if not done:
            try:
                self._job = self.after(30, self._step)
            except tk.TclError:
                pass

    def draw(self):
        w = self.winfo_width()
        if w < 30:
            return
        self.delete("all")
        round_rect(self, 0, 1, w - 1, 11, 5, fill=inset_color(), outline=BORDER)
        if self.frac > 0:
            used = max(10, int((w - 4) * self.frac))
            round_rect(self, 2, 3, 2 + used, 9, 3, fill=self.color, outline="")
            if self.part > 0:
                round_rect(self, 2, 3, 2 + max(8, int((w - 4) * min(self.part, self.frac))), 9, 3,
                           fill=mix(self.color, "#000000", 0.38), outline="")


def empty_state(parent, title, sub, height=150):
    cv = tk.Canvas(parent, height=height, bg=parent.cget("bg"), highlightthickness=0, bd=0)

    def draw(_e=None):
        w = cv.winfo_width()
        if w < 80:
            return
        cv.delete("all")
        round_rect(cv, 2, 2, w - 2, height - 2, 14, fill=mix(BG2, BG3, 0.5), outline=mix(BORDER, ACCENT, 0.25),
                   dash=(4, 4))
        cx, cy = w / 2, height / 2 - 22
        cv.create_oval(cx - 20, cy - 20, cx + 20, cy + 20, fill=mix(BG3, ACCENT, 0.12), outline=mix(BG3, ACCENT, 0.4))
        cv.create_text(cx, cy, text="+", fill=ACCENT_TXT, font=("Segoe UI", 16))
        cv.create_text(cx, cy + 38, text=title, fill=FG, font=("Segoe UI Semibold", 11))
        cv.create_text(cx, cy + 58, text=sub, fill=FG_DIM, font=FONT_S, width=max(80, w - 40), justify="center")

    cv.bind("<Configure>", draw)
    return cv


def accent_line(parent, w=36):
    cv = tk.Canvas(parent, width=w, height=3, bg=parent.cget("bg"), highlightthickness=0, bd=0)
    round_rect(cv, 0, 0, w, 3, 1, fill=ACCENT, outline="")
    return cv


class FlowFrame(tk.Frame):
    # Lays children out left to right and wraps them onto new rows when the width is not enough
    def __init__(self, parent, hgap=6, vgap=6, **kw):
        tk.Frame.__init__(self, parent, height=1, **kw)
        self.hgap, self.vgap = hgap, vgap
        self.items = []
        self._h = 1
        self._fw = 0
        tk.Frame.bind(self, "<Configure>", lambda e: self.reflow(e.width))

    def add(self, widget):
        self.items.append(widget)
        self.after_idle(self.reflow)
        return widget

    def reflow(self, width=None):
        try:
            w = width or self.winfo_width()
        except tk.TclError:
            return
        if w < 30 or not self.items:
            return
        self._fw = w
        rows, cur, x = [], [], 0
        for it in self.items:
            iw = it.winfo_reqwidth()
            if cur and x + iw > w:
                rows.append(cur)
                cur, x = [], 0
            cur.append(it)
            x += iw + self.hgap
        if cur:
            rows.append(cur)
        y = 0
        for row in rows:
            rh = max(it.winfo_reqheight() for it in row)
            x = 0
            for it in row:
                it.place(x=x, y=y + (rh - it.winfo_reqheight()) // 2)
                x += it.winfo_reqwidth() + self.hgap
            y += rh + self.vgap
        need = max(1, y - self.vgap)
        if need != self._h:
            self._h = need
            self.configure(height=need)


def draw_icon(cv, kind, color):
    # Small geometric icons for the 34x34 stat chips
    if kind == "run":
        cv.create_polygon(13, 10, 13, 24, 25, 17, fill=color, outline="")
    elif kind == "cpu":
        cv.create_rectangle(11, 11, 23, 23, outline=color, width=2)
        cv.create_rectangle(15, 15, 19, 19, fill=color, outline="")
        for p in (14, 20):
            cv.create_line(p, 7, p, 11, fill=color, width=2)
            cv.create_line(p, 23, p, 27, fill=color, width=2)
            cv.create_line(7, p, 11, p, fill=color, width=2)
            cv.create_line(23, p, 27, p, fill=color, width=2)
    else:
        for x, top in ((10, 19), (15, 14), (20, 9)):
            round_rect(cv, x, top, x + 4, 25, 1, fill=color, outline="")


def mkbtn(parent, text, cmd, kind="normal", padx=12, pady=5, width=None):
    return RButton(parent, text, cmd, kind, padx=padx, pady=pady)


def mkentry(parent, var, width=None):
    return REntry(parent, var, width)


def mklabel(parent, text="", dim=False, bg=None, font=FONT, fg=None, **kw):
    return tk.Label(parent, text=text, bg=bg or parent.cget("bg"), fg=fg or (FG_DIM if dim else FG), font=font, **kw)


def mkradio(parent, text, var, value):
    return RToggle(parent, text, var, None, value, True, FONT_B)


def mkcheck(parent, text, var, cmd):
    return RToggle(parent, text, var, cmd, None, False, FONT)


def mkscale(parent, var, lo, hi, cmd):
    return RSlider(parent, var, lo, hi, cmd)


def tree_box(parent, **kw):
    rf = RFrame(parent)
    rf.pack(fill="both", expand=True)
    tree = ttk.Treeview(rf.inner, **kw)
    tree.pack(fill="both", expand=True)
    return tree


class InfoIcon(tk.Canvas):
    # Small round "i" with a hover tooltip
    def __init__(self, parent, text):
        tk.Canvas.__init__(self, parent, width=22, height=22, bg=parent.cget("bg"), highlightthickness=0, bd=0, cursor="hand2")
        self.create_oval(3, 3, 19, 19, outline=FG_DIM, width=1.5)
        self.create_text(11, 11, text="i", fill=FG_DIM, font=("Segoe UI", 8, "bold"))
        self.text, self.tip = text, None
        self.bind("<Enter>", self.show)
        self.bind("<Leave>", self.hide)

    def show(self, _e=None):
        if self.tip is not None:
            return
        self.tip = tw = tk.Toplevel(self)
        tw.overrideredirect(True)
        try:
            tw.attributes("-topmost", True)
        except tk.TclError:
            pass
        tw.geometry("+%d+%d" % (self.winfo_rootx() + 26, self.winfo_rooty() + 22))
        tk.Label(tw, text=self.text, bg=BG3, fg=FG, font=FONT_S, justify="left", wraplength=340, padx=9, pady=6,
                 highlightthickness=1, highlightbackground=BORDER).pack()

    def hide(self, _e=None):
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None


def mkspin(parent, var, lo, hi, cmd, width=5):
    sp = tk.Spinbox(parent, from_=lo, to=hi, textvariable=var, width=width, command=cmd, bg=BG3, fg=FG,
                    insertbackground=FG, buttonbackground=BG3, relief="flat", bd=0, highlightthickness=1,
                    highlightbackground=BORDER, highlightcolor=ACCENT, font=FONT, justify="left",
                    disabledbackground=BG3, disabledforeground=FG_DIM, readonlybackground=BG3)
    sp.bind("<KeyRelease>", lambda _e: cmd())
    sp.bind("<FocusOut>", lambda _e: cmd())
    return sp


def mkcombo(parent, var, values, width, cmd):
    cb = ttk.Combobox(parent, textvariable=var, state="readonly", width=width, values=values)
    cb.bind("<<ComboboxSelected>>", lambda _e: (cb.selection_clear(), cmd()))
    return cb


def setup_style(root):
    root.configure(bg=BG)
    root.option_add("*TCombobox*Listbox.background", BG3)
    root.option_add("*TCombobox*Listbox.foreground", FG)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
    style = ttk.Style(root)
    if style.theme_use() != "clam":
        style.theme_use("clam")
    thumb = mix(BG3, "#ffffff", 0.14)
    style.configure(".", background=BG2, foreground=FG, fieldbackground=BG3, bordercolor=BORDER,
                    lightcolor=BG3, darkcolor=BG3)
    style.configure("TCombobox", fieldbackground=BG3, foreground=FG, background=BG3, arrowcolor=FG_DIM,
                    bordercolor=BORDER, lightcolor=BG3, darkcolor=BG3, selectbackground=BG3,
                    selectforeground=FG, padding=4)
    style.map("TCombobox", fieldbackground=[("readonly", BG3)], foreground=[("readonly", FG)],
              selectbackground=[("readonly", BG3)], selectforeground=[("readonly", FG)],
              background=[("active", BG3), ("readonly", BG3)])
    style.configure("Treeview", background=BG3, fieldbackground=BG3, foreground=FG, borderwidth=0, rowheight=28,
                    bordercolor=BG3, lightcolor=BG3, darkcolor=BG3)
    style.map("Treeview", background=[("selected", CARD_SEL)], foreground=[("selected", "#ffffff")])
    style.configure("Treeview.Heading", background=BG3, foreground=FG_DIM, borderwidth=0, padding=5,
                    lightcolor=BG3, darkcolor=BG3, bordercolor=BG3)
    style.map("Treeview.Heading", background=[("active", BG3)])
    style.layout("Slim.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {
        "sticky": "ns", "children": [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    style.configure("Slim.Vertical.TScrollbar", background=thumb, troughcolor=BG2, bordercolor=BG2,
                    lightcolor=thumb, darkcolor=thumb, width=8, gripcount=0)
    style.map("Slim.Vertical.TScrollbar", background=[("active", mix(thumb, "#ffffff", 0.15))])
    style.layout("Hide.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {
        "sticky": "ns", "children": [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    style.configure("Hide.Vertical.TScrollbar", background=BG2, troughcolor=BG2, bordercolor=BG2,
                    lightcolor=BG2, darkcolor=BG2, width=8, gripcount=0)
    style.map("Hide.Vertical.TScrollbar", background=[("active", BG2)])
    return style


def used_text(ts):
    if not ts:
        return "never used"
    d = time.time() - ts
    if d < 60:
        return "used just now"
    if d < 3600:
        return "used %d min ago" % (d // 60)
    if d < 86400:
        return "used %d h ago" % (d // 3600)
    return "used %d d ago" % (d // 86400)


# ---------------------------------------------------------------- macro recorder (TinyTask-like window)
class _MI(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _KI(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _IU(ctypes.Union):
    _fields_ = [("mi", _MI), ("ki", _KI)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _IU)]


class _KBDLL(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _MSLL(ctypes.Structure):
    _fields_ = [("pt", wintypes.POINT), ("mouseData", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


_HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
_WU.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC, ctypes.c_void_p, wintypes.DWORD]
_WU.SetWindowsHookExW.restype = ctypes.c_void_p
_WU.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
_WU.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
_WU.CallNextHookEx.restype = ctypes.c_ssize_t
_WU.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
_WU.SendInput.restype = wintypes.UINT
_WU.GetSystemMetrics.argtypes = [ctypes.c_int]
_WU.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
_WU.MapVirtualKeyW.restype = wintypes.UINT
K32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
K32.GetModuleHandleW.restype = ctypes.c_void_p
_WU.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
_WU.GetWindowThreadProcessId.restype = wintypes.DWORD
_KT.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR,
                                           ctypes.POINTER(wintypes.DWORD)]
_KT.QueryFullProcessImageNameW.restype = wintypes.BOOL


def foreground_roblox_hwnd():
    # handle of the window in front when it belongs to a Roblox client, else None (fast: used inside a key hook)
    hwnd = _WU.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD(0)
    _WU.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = _KT.OpenProcess(0x1000, False, pid.value) if pid.value else None
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = wintypes.DWORD(520)
        if _KT.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            if os.path.basename(buf.value).lower() == ROBLOX_EXE.lower():
                return hwnd
    finally:
        _KT.CloseHandle(h)
    return None


class RobloxKeyHook(threading.Thread):
    # Keyboard hook that only reacts while a Roblox window is in front (other programs keep their keys):
    #   F11 -> on_f11(hwnd), swallowed so Roblox does not toggle its own fullscreen
    #   F12 -> swallowed, so Roblox never gets it
    def __init__(self, on_f11, log):
        threading.Thread.__init__(self, daemon=True)
        self.on_f11, self.log, self.tid = on_f11, log, None
        self.ready = threading.Event()
        self.eaten = set()

    def run(self):
        msg = wintypes.MSG()
        _WU.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self.tid = K32.GetCurrentThreadId()
        self.proc = _HOOKPROC(self.on_key)
        hook = _WU.SetWindowsHookExW(13, self.proc, K32.GetModuleHandleW(None), 0)
        self.ready.set()
        if not hook:
            self.log("Could not install the F11 / F12 keyboard hook.")
            return
        while _WU.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        _WU.UnhookWindowsHookEx(hook)

    def on_key(self, n, w, l):
        try:
            if n >= 0:
                k = ctypes.cast(l, ctypes.POINTER(_KBDLL)).contents
                vk = k.vkCode
                if vk in (0x7A, 0x7B) and not k.flags & 0x10:      # F11 / F12, not injected
                    if w in (0x100, 0x104):
                        hwnd = foreground_roblox_hwnd()
                        if hwnd:
                            first = vk not in self.eaten            # ignore auto-repeat
                            self.eaten.add(vk)
                            if vk == 0x7A and first:
                                threading.Thread(target=self.on_f11, args=(hwnd,), daemon=True).start()
                            return 1
                    elif w in (0x101, 0x105) and vk in self.eaten:
                        self.eaten.discard(vk)
                        return 1
        except Exception:
            pass
        return _WU.CallNextHookEx(None, n, w, l)

    def stop(self):
        if self.ready.wait(1) and self.tid:
            _WU.PostThreadMessageW(self.tid, 0x0012, 0, 0)

MACRO_DIR = os.path.join(APP_DIR, "macros")
MACRO_MOD_VKS = {0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C}
MACRO_BTN_MSG = {0x201: ("d", "l"), 0x202: ("u", "l"), 0x204: ("d", "r"), 0x205: ("u", "r"),
                 0x207: ("d", "m"), 0x208: ("u", "m")}
MACRO_BTN_FLAG = {("d", "l"): 0x0002, ("u", "l"): 0x0004, ("d", "r"): 0x0008, ("u", "r"): 0x0010,
                  ("d", "m"): 0x0020, ("u", "m"): 0x0040}
MACRO_HOTKEYS = ["Ctrl+Shift+Alt+R", "Ctrl+Shift+Alt+P", "Ctrl+Shift+Alt+S", "F6", "F7", "F8", "F9", "F10",
                 "F11", "F12", "Ctrl+F9", "Ctrl+F10", "Ctrl+F11", "Ctrl+F12"]
MACRO_LEN = {"m": 4, "d": 5, "u": 5, "w": 4, "k": 6}


def parse_hotkey(text):
    mods, vk = 0, 0
    for part in text.split("+"):
        p = part.strip().lower()
        if p == "ctrl":
            mods |= 2
        elif p == "shift":
            mods |= 4
        elif p == "alt":
            mods |= 1
        elif len(p) == 1:
            vk = ord(p.upper())
        elif p.startswith("f") and p[1:].isdigit():
            vk = 0x70 + int(p[1:]) - 1
    return mods, vk


def load_macro_file(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    raw = data.get("events") if isinstance(data, dict) else data
    if not isinstance(raw, list):
        raise ValueError("Not a macro file")
    out = []
    for e in raw:
        if not isinstance(e, list) or len(e) < 3 or e[1] not in MACRO_LEN or len(e) != MACRO_LEN[e[1]]:
            raise ValueError("Broken macro file")
        out.append(e)
    return out


class MacroEngine:
    # Records global mouse/keyboard input with low-level hooks and replays it with SendInput.
    # Event formats: [t_ms,"m",x,y] [t_ms,"d"|"u",btn,x,y] [t_ms,"w",delta,horizontal] [t_ms,"k",vk,scan,ext,up]
    def __init__(self):
        self.events = []
        self.recording = False
        self.playing = False
        self.stop_evt = threading.Event()
        self.hook_tid = None
        self.hook_ok = False
        self.hook_ready = threading.Event()
        self.moves = True
        self.hires = True
        self.t0 = 0.0
        self.last_move = 0

    def now(self):
        return int((time.perf_counter() - self.t0) * 1000)

    def start_record(self, moves, hires):
        if self.recording or self.playing:
            return False
        self.events = []
        self.moves, self.hires = moves, hires
        self.t0 = time.perf_counter()
        self.last_move = 0
        self.hook_ok = False
        self.hook_ready.clear()
        self.recording = True
        threading.Thread(target=self.hook_loop, daemon=True).start()
        self.hook_ready.wait(2)
        if not self.hook_ok:
            self.recording = False
        return self.hook_ok

    def hook_loop(self):
        msg = wintypes.MSG()
        _WU.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self.hook_tid = K32.GetCurrentThreadId()
        self.kb_proc = _HOOKPROC(self.on_key)
        self.ms_proc = _HOOKPROC(self.on_mouse)
        mod = K32.GetModuleHandleW(None)
        kb = _WU.SetWindowsHookExW(13, self.kb_proc, mod, 0)
        ms = _WU.SetWindowsHookExW(14, self.ms_proc, mod, 0)
        self.hook_ok = bool(kb and ms)
        self.hook_ready.set()
        if self.hook_ok:
            while _WU.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        for h in (kb, ms):
            if h:
                _WU.UnhookWindowsHookEx(h)

    def on_key(self, n, w, l):
        try:
            if n >= 0 and self.recording:
                k = ctypes.cast(l, ctypes.POINTER(_KBDLL)).contents
                if not k.flags & 0x10:
                    self.events.append([self.now(), "k", k.vkCode, k.scanCode, 1 if k.flags & 1 else 0,
                                        1 if k.flags & 0x80 else 0])
        except Exception:
            pass
        return _WU.CallNextHookEx(None, n, w, l)

    def on_mouse(self, n, w, l):
        try:
            if n >= 0 and self.recording:
                m = ctypes.cast(l, ctypes.POINTER(_MSLL)).contents
                if not m.flags & 1:
                    t = self.now()
                    x, y = m.pt.x, m.pt.y
                    if w == 0x200:
                        if self.moves and (self.hires or t - self.last_move >= 25):
                            self.last_move = t
                            self.events.append([t, "m", x, y])
                    elif w in MACRO_BTN_MSG:
                        kind, btn = MACRO_BTN_MSG[w]
                        self.events.append([t, kind, btn, x, y])
                    elif w in (0x20A, 0x20E):
                        self.events.append([t, "w", ctypes.c_short(m.mouseData >> 16).value, 1 if w == 0x20E else 0])
        except Exception:
            pass
        return _WU.CallNextHookEx(None, n, w, l)

    def stop_record(self, hotkey_vks, drop_click=False):
        stop_t = self.now()
        self.recording = False
        if self.hook_tid:
            _WU.PostThreadMessageW(self.hook_tid, 0x0012, 0, 0)
            self.hook_tid = None
        ev = self.events
        skip = MACRO_MOD_VKS | set(hotkey_vks)
        if drop_click:
            # remove the click on the Stop button of our own window
            while ev and ev[-1][1] == "m":
                ev.pop()
            if ev and ev[-1][1] == "u":
                ev.pop()
            if ev and ev[-1][1] == "d":
                ev.pop()
        while ev and ev[-1][1] == "k" and ev[-1][2] in skip and stop_t - ev[-1][0] < 2000:
            ev.pop()
        while ev and ev[0][1] == "k" and ev[0][2] in skip and ev[0][0] < 1500:
            ev.pop(0)
        if ev:
            base = ev[0][0]
            for e in ev:
                e[0] -= base

    def play(self, speed, times, forever, pause_ms, done):
        if self.playing or self.recording or not self.events:
            return False
        self.stop_evt.clear()
        self.playing = True
        threading.Thread(target=self.play_loop, args=(speed, times, forever, pause_ms, done), daemon=True).start()
        return True

    def play_loop(self, speed, times, forever, pause_ms, done):
        held = set()
        try:
            n = 0
            while not self.stop_evt.is_set():
                self.play_once(speed, held)
                n += 1
                if not forever and n >= times:
                    break
                if self.stop_evt.wait(pause_ms / 1000.0):
                    break
        finally:
            self.release(held)
            self.playing = False
            done()

    def play_once(self, speed, held):
        start = time.perf_counter()
        for ev in list(self.events):
            target = ev[0] / 1000.0 / speed
            while True:
                left = target - (time.perf_counter() - start)
                if left <= 0:
                    break
                if self.stop_evt.wait(min(left, 0.05)):
                    return
            if self.stop_evt.is_set():
                return
            self.send(ev, held)

    def send(self, ev, held):
        kind = ev[1]
        if kind == "m":
            self.move(ev[2], ev[3])
        elif kind in ("d", "u"):
            self.move(ev[3], ev[4])
            self.mouse(MACRO_BTN_FLAG[(kind, ev[2])], 0)
            if kind == "d":
                held.add(("b", ev[2]))
            else:
                held.discard(("b", ev[2]))
        elif kind == "w":
            self.mouse(0x1000 if ev[3] else 0x0800, ev[2] & 0xFFFFFFFF)
        elif kind == "k":
            self.key(ev[2], ev[3], ev[4], ev[5])
            if ev[5]:
                held.discard(("k", ev[2], ev[3], ev[4]))
            else:
                held.add(("k", ev[2], ev[3], ev[4]))

    def release(self, held):
        for h in list(held):
            if h[0] == "b":
                self.mouse(MACRO_BTN_FLAG[("u", h[1])], 0)
            else:
                self.key(h[1], h[2], h[3], 1)
        held.clear()

    def move(self, x, y):
        vx, vy = _WU.GetSystemMetrics(76), _WU.GetSystemMetrics(77)
        vw, vh = max(2, _WU.GetSystemMetrics(78)), max(2, _WU.GetSystemMetrics(79))
        nx = int((x - vx) * 65535 / (vw - 1))
        ny = int((y - vy) * 65535 / (vh - 1))
        self.mouse(0x0001 | 0x8000 | 0x4000, 0, nx, ny)

    def mouse(self, flags, data, dx=0, dy=0):
        inp = _INPUT()
        inp.type = 0
        inp.u.mi = _MI(dx, dy, data, flags, 0, 0)
        _WU.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))

    def key(self, vk, scan, ext, up):
        # scan codes are used so games that ignore virtual keys still react
        if not scan:
            scan = _WU.MapVirtualKeyW(vk, 0)
        flags = 0x0008 | (1 if ext else 0) | (2 if up else 0)
        inp = _INPUT()
        inp.type = 1
        inp.u.ki = _KI(0, scan, flags, 0, 0)
        _WU.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))


class MacroWindow:
    def __init__(self, app):
        self.app = app
        self.engine = MacroEngine()
        self.alive = True
        self.hk = None
        self.small = False
        cfg = app.settings.get("macro") or {}
        w = self.win = tk.Toplevel(app.root)
        w.configure(bg=BG2)
        w.resizable(False, False)
        w.geometry("+%d+%d" % (app.root.winfo_rootx() + 60, app.root.winfo_rooty() + 60))
        self.speed = tk.StringVar(master=w, value=str(cfg.get("speed", "1.00")))
        self.times = tk.StringVar(master=w, value=str(cfg.get("times", "1")))
        self.forever = tk.BooleanVar(master=w, value=bool(cfg.get("forever", False)))
        self.pause = tk.StringVar(master=w, value=str(cfg.get("pause", "0")))
        self.moves = tk.BooleanVar(master=w, value=bool(cfg.get("moves", True)))
        self.hires = tk.BooleanVar(master=w, value=bool(cfg.get("hires", True)))
        self.rec_key = tk.StringVar(master=w, value=cfg.get("rec_key", MACRO_HOTKEYS[0]))
        self.play_key = tk.StringVar(master=w, value=cfg.get("play_key", MACRO_HOTKEYS[1]))
        self.top = tk.BooleanVar(master=w, value=bool(cfg.get("top", False)))
        self.hide = tk.BooleanVar(master=w, value=bool(cfg.get("hide", False)))
        self.build()
        for v in (self.speed, self.times, self.pause):
            v.trace_add("write", lambda *_a: self.save_cfg())
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Destroy>", lambda e: self.close() if e.widget is self.win else None)
        self.on_top()
        self.rebind()
        self.set_status("Ready")

    def build(self):
        pad = tk.Frame(self.win, bg=BG2)
        pad.pack(fill="both", expand=True, padx=14, pady=12)
        mklabel(pad, "Macro recorder", font=FONT_BIG).pack(anchor="w")
        mklabel(pad, "Record your mouse and keyboard and play it back, like TinyTask. The hotkeys also work "
                     "while a game has the focus.", dim=True, wraplength=340, justify="left").pack(anchor="w", pady=(2, 8))
        bar = tk.Frame(pad, bg=BG2)
        bar.pack(anchor="w")
        mkbtn(bar, "Open...", self.open_file, padx=10).pack(side="left", padx=(0, 4))
        mkbtn(bar, "Save...", self.save_file, padx=10).pack(side="left", padx=4)
        self.rec_btn = mkbtn(bar, "Record", lambda: self.toggle_record(True), "danger", padx=10)
        self.rec_btn.pack(side="left", padx=4)
        self.play_btn = mkbtn(bar, "Play", self.toggle_play, padx=10)
        self.play_btn.pack(side="left", padx=4)
        self.small_btn = mkbtn(bar, "Small", self.toggle_small, padx=10)
        self.small_btn.pack(side="left", padx=4)
        self.hint = mklabel(pad, "", dim=True, font=FONT_S, wraplength=340, justify="left")
        self.hint.pack(anchor="w", pady=(8, 0))
        self.body = tk.Frame(pad, bg=BG2)
        self.body.pack(fill="x")

        self.section("Playback")
        self.field("Playback speed (x)", self.speed, "1 = real speed, 2 = twice as fast, 0.5 = half speed.",
                   "1 = real speed, 2 = twice as fast, 0.5 = half speed.")
        mklabel(self.body, "Play (times)").pack(anchor="w", pady=(6, 0))
        r = tk.Frame(self.body, bg=BG2)
        r.pack(anchor="w", pady=(2, 0))
        mkentry(r, self.times, 8).pack(side="left")
        InfoIcon(r, "How many times the recording is played.").pack(side="left", padx=6)
        mkcheck(r, "Repeat until stopped", self.forever, self.save_cfg).pack(side="left", padx=6)
        mklabel(self.body, "How many times the recording is played.", dim=True, font=FONT_S).pack(anchor="w")
        self.field("Pause between (ms)", self.pause, "Wait between two repeats (milliseconds).",
                   "Wait between two repeats (milliseconds).", pady=6)

        self.section("Recording")
        self.check("Record mouse movement", self.moves, "Off = only clicks, scrolling and keys are recorded.")
        self.check("High-resolution mouse movement", self.hires, "Records every single mouse movement (smoother, bigger files).")

        self.section("Hotkeys (work in other windows)")
        mklabel(self.body, "Record hotkey").pack(anchor="w")
        mkcombo(self.body, self.rec_key, MACRO_HOTKEYS, 20, self.rebind).pack(anchor="w", pady=(2, 6))
        mklabel(self.body, "Play hotkey").pack(anchor="w")
        mkcombo(self.body, self.play_key, MACRO_HOTKEYS, 20, self.rebind).pack(anchor="w", pady=(2, 6))
        self.check("Stay on top", self.top, "Keeps this small window above other windows.", self.on_top)
        self.check("Hide this window while recording or playing", self.hide,
                   "Out of the way while it runs - stop with the hotkey.")

        self.section("Anti-AFK (Roblox clients)")
        mkcheck(self.body, "Anti-AFK: send input to every Roblox window", self.app.afk_var,
                self.app.on_afk_change).pack(anchor="w")
        r2 = tk.Frame(self.body, bg=BG2)
        r2.pack(anchor="w", pady=(4, 0))
        mklabel(r2, "Every (minutes)").pack(side="left")
        mkentry(r2, self.app.afk_min_var, 6).pack(side="left", padx=8)

    def section(self, title):
        tk.Frame(self.body, bg=BORDER, height=1).pack(fill="x", pady=(12, 0))
        mklabel(self.body, title, font=FONT_B, fg=ACCENT_TXT).pack(anchor="w", pady=(6, 4))

    def field(self, label, var, tip, hint=None, pady=0):
        mklabel(self.body, label).pack(anchor="w", pady=(pady, 0))
        r = tk.Frame(self.body, bg=BG2)
        r.pack(anchor="w", pady=(2, 0))
        mkentry(r, var, 8).pack(side="left")
        InfoIcon(r, tip).pack(side="left", padx=6)
        if hint:
            mklabel(self.body, hint, dim=True, font=FONT_S).pack(anchor="w")

    def check(self, text, var, tip, cmd=None):
        r = tk.Frame(self.body, bg=BG2)
        r.pack(anchor="w", pady=1)
        mkcheck(r, text, var, cmd or self.save_cfg).pack(side="left")
        InfoIcon(r, tip).pack(side="left", padx=6)

    def save_cfg(self):
        self.app.settings["macro"] = {
            "speed": self.speed.get(), "times": self.times.get(), "forever": bool(self.forever.get()),
            "pause": self.pause.get(), "moves": bool(self.moves.get()), "hires": bool(self.hires.get()),
            "rec_key": self.rec_key.get(), "play_key": self.play_key.get(), "top": bool(self.top.get()),
            "hide": bool(self.hide.get()),
        }
        save_settings(self.app.settings)

    def on_top(self):
        self.win.attributes("-topmost", bool(self.top.get()))
        self.save_cfg()

    def rebind(self):
        if self.hk:
            self.hk.stop()
            self.hk.join(1.5)
        rm, rv = parse_hotkey(self.rec_key.get())
        pm, pv = parse_hotkey(self.play_key.get())
        self.hk = HotkeyThread({
            1: (rm, rv, lambda: self.app.q.put(self.toggle_record), "Record: " + self.rec_key.get()),
            2: (pm, pv, lambda: self.app.q.put(self.toggle_play), "Play: " + self.play_key.get()),
        }, self.app.log)
        self.hk.start()
        self.hint.config(text="Press Record or %s to start recording, or open a saved macro." % self.rec_key.get())
        self.save_cfg()

    def set_status(self, text):
        self.win.title("Macro recorder - " + text)

    def refresh_buttons(self):
        self.rec_btn.text = "Stop" if self.engine.recording else "Record"
        self.rec_btn.draw()
        self.play_btn.text = "Stop" if self.engine.playing else "Play"
        self.play_btn.draw()

    def hotkey_vks(self):
        return [parse_hotkey(self.rec_key.get())[1], parse_hotkey(self.play_key.get())[1]]

    def toggle_record(self, from_button=False):
        if not self.alive or self.engine.playing:
            return
        if self.engine.recording:
            self.engine.stop_record(self.hotkey_vks(), from_button)
            self.win.deiconify()
            self.set_status("Ready (%d events)" % len(self.engine.events))
            self.refresh_buttons()
            return
        if not self.engine.start_record(bool(self.moves.get()), bool(self.hires.get())):
            self.set_status("Could not start recording")
            return
        self.set_status("Recording...")
        self.refresh_buttons()
        if self.hide.get():
            self.win.withdraw()

    def toggle_play(self):
        if not self.alive or self.engine.recording:
            return
        if self.engine.playing:
            self.engine.stop_evt.set()
            return
        if not self.engine.events:
            self.set_status("Nothing recorded yet")
            return
        try:
            speed = max(0.05, min(100.0, float(self.speed.get().replace(",", "."))))
        except ValueError:
            speed = 1.0
        times = _int(self.times.get(), 1, 1, 1000000)
        pause = _int(self.pause.get(), 0, 0, 3600000)
        if self.engine.play(speed, times, bool(self.forever.get()), pause, lambda: self.app.q.put(self.on_play_done)):
            self.set_status("Playing...")
            self.refresh_buttons()
            if self.hide.get():
                self.win.withdraw()

    def on_play_done(self):
        if not self.alive:
            return
        self.win.deiconify()
        self.set_status("Ready (%d events)" % len(self.engine.events))
        self.refresh_buttons()

    def toggle_small(self):
        self.small = not self.small
        if self.small:
            self.body.pack_forget()
            self.hint.pack_forget()
        else:
            self.hint.pack(anchor="w", pady=(8, 0))
            self.body.pack(fill="x")
        self.small_btn.text = "Full" if self.small else "Small"
        self.small_btn.draw()
        self.win.geometry("")

    def open_file(self):
        if self.engine.recording or self.engine.playing:
            return
        os.makedirs(MACRO_DIR, exist_ok=True)
        path = filedialog.askopenfilename(parent=self.win, initialdir=MACRO_DIR, title="Open macro",
                                          filetypes=[("Macro", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.engine.events = load_macro_file(path)
        except (OSError, ValueError) as e:
            messagebox.showerror("Macro recorder", "Cannot open macro: %s" % e, parent=self.win)
            return
        self.set_status("Ready (%d events)" % len(self.engine.events))

    def save_file(self):
        if not self.engine.events:
            messagebox.showinfo("Macro recorder", "Nothing to save yet. Record something first.", parent=self.win)
            return
        os.makedirs(MACRO_DIR, exist_ok=True)
        path = filedialog.asksaveasfilename(parent=self.win, initialdir=MACRO_DIR, title="Save macro",
                                            defaultextension=".json", filetypes=[("Macro", "*.json")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "events": self.engine.events}, f)
        except OSError as e:
            messagebox.showerror("Macro recorder", "Cannot save macro: %s" % e, parent=self.win)

    def close(self):
        if not self.alive:
            return
        self.alive = False
        self.engine.stop_evt.set()
        if self.engine.recording:
            self.engine.stop_record([])
        if self.hk:
            self.hk.stop()
        if self.app.macro_win is self:
            self.app.macro_win = None
        try:
            if self.win.winfo_exists():
                self.win.destroy()
        except tk.TclError:
            pass


# ---------------------------------------------------------------- discord webhook + remote control
WEBHOOK_DEFAULTS = {
    "enabled": False, "url_enc": "", "username": "Account Manager", "mention": "",
    "ev_launch": True, "ev_stop": True, "ev_relaunch": True, "ev_error": True, "ev_signout": True, "ev_startup": False,
    "rep_on": False, "rep_min": 30, "rep_shot": False, "shot_max": 4,
    "rep_summary": True, "rep_multi": True, "rep_system": True, "rep_accounts": True,
    "rep_game": True, "rep_uptime": True, "rep_res": True, "rep_stopped": False,
    "cmd_on": False, "token_enc": "", "channel": "", "allowed": "", "prefix": "!", "poll": 3,
    "cmd_status": True, "cmd_shot": True, "cmd_launch": False, "cmd_stop": False,
}
WH_INTS = {"rep_min": (1, 1440), "shot_max": (1, 10), "poll": (2, 60)}
WEBHOOK_RE = re.compile(r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+/?(?:\?.*)?$")
DISCORD_API = "https://discord.com/api/v10"
BOT_UA = "DiscordBot (https://example.invalid, 1.0)"
KIND_ORDER = ("stop", "startup", "launch", "relaunch", "signout", "error")
KIND_STYLE = {
    "launch": ("\U0001F7E2", 0x45D98A), "stop": ("\u26AB", 0x8B90A4), "relaunch": ("\U0001F7E0", 0xF0B84A),
    "error": ("\U0001F534", 0xFF6B6B), "signout": ("\U0001F534", 0xFF6B6B), "startup": ("\U0001F680", 0x7C6AF7),
}
WH_HELP = (
    "Commands (type them in the channel):\n"
    "`{p}status` - who is running, in which game, for how long\n"
    "`{p}accounts` - the same, but with the stopped accounts too\n"
    "`{p}shot [accounts]` - screenshots of the game windows (no names = all running)\n"
    "`{p}launch <accounts> [placeID]` - start accounts; without a place ID the Launch tab is used\n"
    "`{p}stop <accounts|all>` - close accounts\n"
    "Accounts: usernames separated by spaces or commas, `all`, or `group:Name`."
)


def webhook_classify(text):
    # one line of the activity log -> (event kind, account name) or (None, None)
    if text.startswith("Webhook"):
        return None, None
    m = re.match(r"\[(.+?)\] (.*)$", text)
    if m:
        name, rest = m.group(1), m.group(2)
        if rest.startswith("started (PID"):
            return "launch", name
        if rest == "stopped":
            return "stop", name
        if "relaunching (try" in rest or rest.startswith("crash breaker"):
            return "relaunch", name
        if rest.startswith("ERROR") or rest.startswith("NOT launched"):
            return "error", name
    if text.startswith("ERROR"):
        return "error", None
    if text.startswith("Roblox signed out"):
        return "signout", None
    if text.startswith("All Roblox clients stopped"):
        return "stop", None
    if text.startswith("Account Manager started"):
        return "startup", None
    return None, None


class DiscordHub:
    # Sends events / reports to a Discord webhook and (optionally) reads commands from a channel with a bot token.
    # A webhook can only SEND; reading commands needs a bot, that is why both are here.
    def __init__(self, app):
        self.app = app
        app.settings["webhook"] = dict(WEBHOOK_DEFAULTS, **(app.settings.get("webhook") or {}))
        self.events = queue.Queue()
        self.url = self.token = ""
        self.last_report = time.time()
        self.warned = set()
        self.refresh()

    def cfg(self):
        return self.app.settings["webhook"]

    def refresh(self):
        c = self.cfg()
        self.url = dec_text(c.get("url_enc", ""))
        self.token = dec_text(c.get("token_enc", ""))
        self.warned.clear()

    def start(self):
        for target in (self.worker, self.poll_loop):
            threading.Thread(target=target, daemon=True).start()

    def say(self, text):
        self.app.log("Webhook: " + text)

    def warn_once(self, key, text):
        if key not in self.warned:
            self.warned.add(key)
            self.say(text)

    # ----- sending -----
    def post(self, content=None, embeds=None, files=None):
        if not WEBHOOK_RE.match(self.url or ""):
            raise RuntimeError("the webhook link is empty or is not a Discord webhook link")
        c = self.cfg()
        payload = {"username": (str(c.get("username") or "Account Manager"))[:80],
                   "allowed_mentions": {"parse": ["users"]}}
        if content:
            payload["content"] = content[:1900]
        if embeds:
            payload["embeds"] = embeds
        r = None
        for attempt in range(2):
            if files:
                r = requests.post(self.url, data={"payload_json": json.dumps(payload)},
                                  files={"files[%d]" % i: fl for i, fl in enumerate(files)}, timeout=60)
            else:
                r = requests.post(self.url, json=payload, timeout=20)
            if r.status_code == 429 and attempt == 0:
                try:
                    wait = float(r.json().get("retry_after", 2))
                except Exception:
                    wait = 2.0
                time.sleep(min(wait, 10))
                continue
            break
        if r.status_code >= 300:
            raise RuntimeError("Discord answered HTTP %d: %s" % (r.status_code, r.text[:120]))

    def safe_post(self, content=None, embeds=None, files=None):
        try:
            self.post(content, embeds, files)
            return True
        except Exception as e:
            self.say("send failed (%s)" % e)
            return False

    def reply(self, text):
        self.safe_post(content=text)

    # ----- events from the activity log -----
    def on_log(self, text):
        c = self.cfg()
        if not c["enabled"] or not self.url:
            return
        kind, _name = webhook_classify(text)
        if kind and c.get("ev_" + kind) and self.events.qsize() < 200:
            self.events.put((kind, time.strftime("%H:%M:%S"), text))

    def worker(self):
        while not self.app.stopping:
            try:
                first = self.events.get(timeout=1)
            except queue.Empty:
                try:
                    self.maybe_report()
                except Exception as e:
                    self.say("report error (%s)" % e)
                continue
            batch = [first]
            end = time.time() + 1.5            # events that come together go into one message
            while time.time() < end and len(batch) < 20:
                try:
                    batch.append(self.events.get(timeout=0.3))
                except queue.Empty:
                    pass
            self.flush(batch)
            time.sleep(1)

    def flush(self, batch):
        worst = max((b[0] for b in batch), key=KIND_ORDER.index)
        color = KIND_STYLE[worst][1]
        lines = ["%s `%s` %s" % (KIND_STYLE[k][0], t, txt) for k, t, txt in batch]
        mention = str(self.cfg().get("mention") or "").strip()
        content = "<@%s>" % mention if worst in ("error", "signout") and mention.isdigit() else None
        embed = {"description": "\n".join(lines)[:4000], "color": color, "footer": {"text": socket.gethostname()}}
        self.safe_post(content, [embed])

    def maybe_report(self):
        c = self.cfg()
        if not (c["enabled"] and c["rep_on"] and self.url):
            self.last_report = time.time()
            return
        if time.time() - self.last_report >= max(1, int(c.get("rep_min") or 30)) * 60:
            self.last_report = time.time()
            self.send_report(shots=bool(c["rep_shot"]))

    # ----- status / screenshots -----
    def running(self):
        out = []
        for uid, p in list(self.app.procs.items()):
            try:
                alive = p.poll() is None
            except Exception:
                alive = False
            a = self.app.find(uid)
            if alive and a:
                out.append((uid, a, p))
        return out

    def status_embed(self, with_stopped=False):
        app, c = self.app, self.cfg()
        now = time.time()
        run = self.running()
        run_ids = {u for u, _a, _p in run}
        head = []
        if c["rep_summary"]:
            head.append("**%d / %d** accounts running" % (len(run), len(app.accounts)))
        if c["rep_multi"]:
            head.append("Multi-instance: **%s**" % ("active" if app.multi.active else "not active"))
        if c["rep_system"] and psutil is not None:
            try:
                vm = psutil.virtual_memory()
                head.append("PC: CPU **%d%%**, RAM **%d%%** (%.1f / %.1f GB)" % (
                    psutil.cpu_percent(interval=0.3), vm.percent, vm.used / 2.0 ** 30, vm.total / 2.0 ** 30))
            except Exception:
                pass
        lines = []
        if c["rep_accounts"] or with_stopped:
            for uid, a, p in run:
                bits = []
                if c["rep_game"]:
                    game = (app.sess_open.get(uid) or {}).get("g")
                    typ = app.own_pres.get(uid, app.presence.get(uid, 0))
                    bits.append(game or PRESENCE_LABELS.get(typ, ("-", None))[0])
                if c["rep_uptime"] and app.started.get(uid):
                    bits.append(fmt_dur(now - app.started[uid]))
                if c["rep_res"]:
                    cpu, mem = app.stats.get(p.pid, (None, 0))
                    bits.append("%s CPU" % (("%.1f%%" % cpu) if cpu is not None else "-"))
                    bits.append("%d MB" % mem)
                lines.append("\U0001F7E2 **%s**%s" % (a["name"], (" - " + " \u00b7 ".join(bits)) if bits else ""))
            if c["rep_stopped"] or with_stopped:
                for a in list(app.accounts):
                    if a["id"] not in run_ids:
                        lines.append(("\U0001F534 %s - invalid cookie" if a["id"] in app.invalid
                                      else "\u26AB %s - not running") % a["name"])
        text, shown = "\n".join(head), 0
        for ln in lines:
            if len(text) + len(ln) > 3700:
                break
            text += ("\n\n" if shown == 0 and text else "\n") + ln
            shown += 1
        if shown < len(lines):
            text += "\n... and %d more" % (len(lines) - shown)
        return {"title": "Account Manager status", "description": text or "Nothing to show (see the Webhook tab).",
                "color": int(ACCENT[1:], 16), "timestamp": _dt.datetime.now(_dt.timezone.utc).isoformat(),
                "footer": {"text": socket.gethostname()}}

    def shots(self, uids, limit):
        # -> ([(file name, jpeg bytes, mime)], [names that could not be captured])
        run = {u: (a, p) for u, a, p in self.running()}
        want = [u for u in uids if u in run][:limit]
        hw = find_window_map({run[u][1].pid for u in want}) if want else {}
        files, failed = [], []
        for u in want:
            a, p = run[u]
            hwnd = hw.get(p.pid)
            img = capture_window(hwnd, 1280, 720) if hwnd else None
            if img is None:
                failed.append(a["name"])
                continue
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=82)
            files.append((re.sub(r"[^\w.-]", "_", a["name"]) + ".jpg", buf.getvalue(), "image/jpeg"))
        return files, failed

    def send_files(self, content, embed, files):
        # Discord takes 10 files per message
        chunks = [files[i:i + 10] for i in range(0, len(files), 10)] or [[]]
        for n, chunk in enumerate(chunks):
            self.safe_post(content if n == 0 else None, [embed] if (embed and n == 0) else None, chunk or None)

    def send_report(self, shots=False):
        c = self.cfg()
        embed = self.status_embed()
        files, failed = [], []
        if shots:
            files, failed = self.shots([u for u, _a, _p in self.running()], int(c.get("shot_max") or 4))
        if failed:
            embed["description"] += "\n\nNo picture (minimized?): " + ", ".join(failed)
        self.send_files(None, embed, files)

    def test(self):
        ok = self.safe_post(embeds=[{"title": "Webhook works", "description": "Account Manager on **%s** can write here."
                                     % socket.gethostname(), "color": 0x45D98A}])
        if ok:
            self.say("test message sent.")

    # ----- commands -----
    def pick_accounts(self, rest):
        accs = list(self.app.accounts)
        ids, extra = [], []
        for t in [t for t in re.split(r"[,\s]+", rest) if t]:
            tl = t.lower()
            if tl == "all":
                ids.extend(a["id"] for a in accs)
            elif tl.startswith("group:"):
                hit = [a for a in accs if (a.get("group") or "").lower() == tl[6:]]
                ids.extend(a["id"] for a in hit)
                if not hit:
                    extra.append(t)
            else:
                hit = [a for a in accs if a["name"].lower() == tl or (a.get("display") or "").lower() == tl]
                ids.extend(a["id"] for a in hit)
                if not hit:
                    extra.append(t)
        return list(dict.fromkeys(ids)), extra

    def handle(self, body, author):
        c = self.cfg()
        cmd, _, rest = body.partition(" ")
        cmd, rest = cmd.lower(), rest.strip()
        if not cmd:
            return
        self.say("command '%s' from user %s" % (cmd, author))
        names = lambda ids: ", ".join(self.app.find(u)["name"] for u in ids if self.app.find(u))
        try:
            if cmd == "help":
                self.reply(WH_HELP.format(p=c.get("prefix") or "!"))
            elif cmd in ("status", "accounts"):
                if not c["cmd_status"]:
                    return self.reply("`%s` is switched off in the Webhook tab." % cmd)
                self.safe_post(embeds=[self.status_embed(with_stopped=(cmd == "accounts"))])
            elif cmd in ("shot", "screenshot", "screen"):
                if not c["cmd_shot"]:
                    return self.reply("Screenshots are switched off in the Webhook tab.")
                ids, extra = self.pick_accounts(rest)
                if extra:
                    return self.reply("Unknown account(s): " + ", ".join(extra))
                if not ids:
                    ids = [u for u, _a, _p in self.running()]
                files, failed = self.shots(ids, 10)
                if not files:
                    return self.reply("No screenshot: " + ("could not capture %s (minimized?)." % ", ".join(failed)
                                                          if failed else "no running account matches."))
                note = "Screenshots: %d" % len(files) + ("  |  no picture: " + ", ".join(failed) if failed else "")
                self.send_files(note, None, files)
            elif cmd == "launch":
                if not c["cmd_launch"]:
                    return self.reply("Launching from Discord is switched off in the Webhook tab.")
                ids, extra = self.pick_accounts(rest)
                place = None
                unknown = []
                for t in extra:
                    if t.isdigit() and len(t) >= 5:
                        place = t
                    else:
                        unknown.append(t)
                if unknown:
                    return self.reply("Unknown account(s): " + ", ".join(unknown))
                if not ids:
                    return self.reply("Which accounts? Example: `%slaunch name1 name2 920587237`" % (c.get("prefix") or "!"))
                self.reply(self.app.remote_launch(ids, place))
            elif cmd == "stop":
                if not c["cmd_stop"]:
                    return self.reply("Stopping from Discord is switched off in the Webhook tab.")
                ids, extra = self.pick_accounts(rest)
                if extra:
                    return self.reply("Unknown account(s): " + ", ".join(extra))
                live = {u for u, _a, _p in self.running()}
                todo = [u for u in ids if u in live]
                if not todo:
                    return self.reply("None of these accounts is running.")
                for u in todo:
                    self.app.q.put(lambda u=u: self.app.stop_uid(u))
                self.reply("Stopping: " + names(todo))
            else:
                self.reply("Unknown command. Type `%shelp`." % (c.get("prefix") or "!"))
        except Exception as e:
            self.say("command failed (%s)" % e)
            self.reply("Error: %s" % e)

    def process(self, m):
        c = self.cfg()
        au = m.get("author") or {}
        if au.get("bot"):
            return
        text = (m.get("content") or "").strip()
        if not text:
            if not m.get("attachments") and not m.get("embeds"):
                self.warn_once("intent", "the bot sees empty messages: turn on 'Message Content Intent' for it in the "
                                         "Discord developer portal (Bot page).")
            return
        prefix = c.get("prefix") or "!"
        if not text.startswith(prefix):
            return
        allowed = set(re.findall(r"\d{5,}", str(c.get("allowed", ""))))
        if au.get("id") not in allowed:
            self.say("ignored a command from user %s (not in the allowed list)." % au.get("id"))
            return
        self.handle(text[len(prefix):].strip(), au.get("id"))

    def poll_loop(self):
        last_id, key = None, None
        while not self.app.stopping:
            c = self.cfg()
            token, chan = self.token, str(c.get("channel", "")).strip()
            if not (c["enabled"] and c["cmd_on"] and token and chan.isdigit()):
                last_id = None
                time.sleep(2)
                continue
            if key != (token, chan):
                key, last_id = (token, chan), None
            wait = max(2, int(c.get("poll") or 3))
            try:
                hdr = {"Authorization": "Bot " + token, "User-Agent": BOT_UA}
                r = requests.get("%s/channels/%s/messages" % (DISCORD_API, chan), headers=hdr, timeout=15,
                                 params={"limit": 1} if last_id is None else {"after": last_id, "limit": 50})
                if r.status_code == 429:
                    try:
                        wait = float(r.json().get("retry_after", 5)) + 0.5
                    except Exception:
                        wait = 5.0
                elif r.status_code != 200:
                    hints = {401: "the bot token is wrong", 403: "the bot cannot read that channel (needs View Channel "
                             "and Read Message History)", 404: "channel not found (is the bot on that server?)"}
                    self.warn_once("http%d" % r.status_code, "commands are off: %s (HTTP %d)."
                                   % (hints.get(r.status_code, "Discord refused the request"), r.status_code))
                    wait = 30
                else:
                    msgs = r.json()
                    if last_id is None:         # old messages are never executed
                        last_id = msgs[0]["id"] if msgs else "0"
                        self.say("listening for commands in the channel.")
                    else:
                        for m in sorted(msgs, key=lambda x: int(x["id"])):
                            last_id = m["id"]
                            self.process(m)
            except requests.RequestException:
                wait = 10
            except Exception as e:
                self.say("command loop error (%s)" % e)
                wait = 10
            time.sleep(wait)

    def check_bot(self):
        c = self.cfg()
        if not self.token:
            raise RuntimeError("paste the bot token first")
        hdr = {"Authorization": "Bot " + self.token, "User-Agent": BOT_UA}
        r = requests.get(DISCORD_API + "/users/@me", headers=hdr, timeout=15)
        if r.status_code == 401:
            raise RuntimeError("the bot token is wrong")
        if r.status_code != 200:
            raise RuntimeError("Discord answered HTTP %d" % r.status_code)
        bot = r.json().get("username", "bot")
        chan = str(c.get("channel", "")).strip()
        if not chan.isdigit():
            raise RuntimeError("bot '%s' is fine, but the channel ID is empty or not a number" % bot)
        r = requests.get("%s/channels/%s/messages" % (DISCORD_API, chan), headers=hdr, params={"limit": 1}, timeout=15)
        if r.status_code == 403:
            raise RuntimeError("bot '%s' cannot read that channel: give it View Channel and Read Message History" % bot)
        if r.status_code == 404:
            raise RuntimeError("channel not found (or bot '%s' is not on that server)" % bot)
        if r.status_code != 200:
            raise RuntimeError("Discord answered HTTP %d" % r.status_code)
        if not re.findall(r"\d{5,}", str(c.get("allowed", ""))):
            return "bot '%s' can read the channel, but 'Allowed user IDs' is empty, so every command will be ignored." % bot
        return "bot '%s' can read the channel. Try %shelp there." % (bot, c.get("prefix") or "!")


# ---------------------------------------------------------------- app
class App:
    TABS = (
        ("home", "Home"), ("launch", "Launch"), ("layout", "Layout"),
        ("monitor", "Monitor"), ("presets", "Presets"), ("perf", "Performance"), ("webhook", "Webhook"), ("settings", "Settings"),
        ("help", "Help"), ("macro", "Macro"),
    )

    def __init__(self, root, quit_evt):
        self.root = root
        self.quit_evt = quit_evt
        self.q = queue.Queue()
        self.login_proc = None
        self.stopping = False
        self.launching = False
        self.launch_gen = 0
        self.pre_av_cache, self.pre_img_cache = {}, {}
        self.settings = load_settings()
        self.hub = DiscordHub(self)
        self.accounts = load_accounts()
        for a in self.accounts:
            a.setdefault("profile", "https://www.roblox.com/users/%s/profile" % a["id"])
            a.setdefault("password", "")
            a.setdefault("note", "")
            a.setdefault("group", "")
            a.setdefault("display", a["name"])
            a.setdefault("last_used", None)
        self.multi = Multi()
        self.multi.start()
        self.procs = {}
        self.started = {}
        self.stats = {}
        self.mon_hist = {}
        self.mon_photo = {}
        self.mon_frame, self.mon_frame_ver = {}, {}
        self.mon_hwnd = {}
        self.mon_start = {}
        self.mon_cards = {}
        self.mon_last_layout = None
        self.scroll_areas = []
        self.cleaning = False
        self.helper = None
        self.helper_denied = False
        self.last_clean = None
        self.mem_cfg = {}
        self._gfx_job = None
        self.opts = dict(OPT_DEFAULTS, **(self.settings.get("opts") or {}))
        self.wanted = {}
        self.relaunch_count = {}
        self.notgame = {}
        self.avatars = {}
        self.avatar_tried = set()
        self.presence = {}
        self.own_pres = {}          # uid -> presence type asked with the account's OWN cookie (running clients only)
        self.ingame_since = {}      # uid -> (pid, time) since this client is in a game
        self.stats_db = load_sessions()     # play history for the Home charts
        self.sess_open, self.sess_pid = {}, {}
        self.stats_dirty, self.stats_saved = False, time.time()
        self.home_force, self.home_last, self.home_cols = True, 0.0, 0
        self.home_range = str(self.settings.get("home_range", "7"))
        self.avatar_pil = {}        # uid -> original avatar image (for the layout preview, scaled to the cell)
        self.lay_av_cache = {}
        self.lay_pos, self.lay_tgt, self.lay_num = {}, {}, {}
        self.lay_acts, self.lay_slots, self.lay_geo, self.lay_anim_job, self.lay_drag = [], [], (0, 0, 0, 0), None, None
        self.invalid = set()
        self.sel = set()
        self.anchor = None
        self.visible_ids = []
        self.rows = {}
        self.current_tab = "launch"
        self.afk_enabled = bool(self.settings.get("antiafk"))
        self.afk_minutes = float(self.settings.get("afk_minutes", 10))
        self.afk_last = time.time()
        self.macro_win = None
        self.throttle = Throttle()
        self.thr_lock = threading.Lock()

        self.lay_wins, self.lay_excl, self.lay_orig = [], set(), {}
        self.lay_lock = threading.RLock()
        self.lay_mons, self.lay_min, self.lay_hk, self.lay_orph = [], None, None, 0
        self.lay_kh, self.lay_big = None, {}
        self.lay_home = {}          # hwnd -> layout rect of a window this app minimized (its cell stays reserved)
        root.title("%s %s" % (APP_TITLE, APP_VERSION))
        self.version = APP_VERSION
        self.upd_result, self.upd_info, self.upd_busy, self.upd_restart = None, None, False, False
        self.my_hash, self.upd_told = None, None
        self.banner_closed = False    # the X hides the bar until the app is started again
        root.geometry("1240x780")
        root.minsize(720, 700)
        self.blank = tk.PhotoImage(width=40, height=40)
        self.init_vars()
        self.apply_theme()
        self.build_ui()
        self.set_app_icon()
        root.after(300, self.set_app_icon)
        root.after(30, lambda: dark_titlebar(root))
        root.after(400, lambda: dark_titlebar(root))
        root.bind_all("<Map>", lambda e: dark_titlebar(e.widget) if isinstance(e.widget, (tk.Tk, tk.Toplevel)) else None,
                      "+")
        root.protocol("WM_DELETE_WINDOW", self.on_window_close)
        self.setup_tray()
        root.bind_all("<MouseWheel>", self.on_wheel)
        root.bind_class("TCombobox", "<MouseWheel>", lambda e: (self.on_wheel(e), "break")[1])

        self.show_tab("launch")
        self.refresh_list()
        self.update_multi_label()
        self.log("Account Manager started. %d account(s) loaded." % len(self.accounts))
        self.pump()
        self.hub.start()
        self.lay_hotkeys_apply()
        root.after(3000, self.run_startup_preset)
        remove_old_exes()
        root.after(10000, remove_old_exes)    # the previous process may still have been closing
        if getattr(sys, "frozen", False):
            root.after(1500, lambda: self.check_updates(startup=True))
            root.after(UPDATE_CHECK_EVERY * 1000, self.update_tick)
        if self.opts.get("check_logins"):
            threading.Thread(target=self.startup_check, daemon=True).start()
        for target in (self.live_loop, self.stats_loop, self.afk_loop, self.mem_loop, self.watch_loop, self.lay_loop, self.throttle_loop,
                       self.lay_watch_loop, self.lay_guard_loop, self.lay_hide_loop, self.multi_watch_loop):
            threading.Thread(target=target, daemon=True).start()

    def init_vars(self):
        s = self.settings
        ld = s.get("launch") or {}
        mode = ld.get("mode", "game")
        self.mode = tk.StringVar(value=mode if mode in ("game", "server", "private", "player") else "game")
        self.place = tk.StringVar(value=str(ld.get("place", "")))
        self.job = tk.StringVar(value=str(ld.get("job", "")))
        self.private = tk.StringVar(value=str(ld.get("private", "")))
        self.player = tk.StringVar(value=str(ld.get("player", "")))
        for _v in (self.mode, self.place, self.job, self.private, self.player):
            _v.trace_add("write", self.save_launch_fields)
        self.search = tk.StringVar()
        self.group = tk.StringVar(value="All groups")
        self.delay = tk.StringVar(value=str(s.get("delay", 8)))
        self.delay.trace_add("write", self.on_delay_change)
        self.columns = tk.StringVar(value=str(s.get("columns", 3)))
        self.preset_name = tk.StringVar()
        self.priority = tk.StringVar(value=s.get("priority", "Normal"))
        self.auto_prio = tk.BooleanVar(value=bool(s.get("auto_priority")))
        self.afk_var = tk.BooleanVar(value=self.afk_enabled)
        self.afk_min_var = tk.StringVar(value=str(self.afk_minutes))
        self.afk_min_var.trace_add("write", lambda *_a: self.on_afk_change())
        self.hex_var = tk.StringVar(value=s.get("accent", ACCENTS[0]))

    def save_launch_fields(self, *_a):
        if getattr(self, "_launch_save", None):
            self.root.after_cancel(self._launch_save)
        self._launch_save = self.root.after(500, self._write_launch_fields)

    def _write_launch_fields(self):
        self._launch_save = None
        self.settings["launch"] = {
            "mode": self.mode.get(), "place": self.place.get(), "job": self.job.get(),
            "private": self.private.get(), "player": self.player.get(),
        }
        save_settings(self.settings)

    # ---------- theme ----------
    def apply_theme(self):
        if not self.settings.get("ui_v3"):
            self.settings["ui_v3"] = True
            self.settings["accent"] = ACCENTS[0]
            save_settings(self.settings)
        apply_palette(self.settings.get("accent", ACCENTS[0]))
        setup_style(self.root)

    def recolor_live(self):
        # color wheel being dragged: the cheap path
        if getattr(self, "_live", None) is None:
            self._live = LiveRecolor(self.root, accent_colors())    # built while the palette is still the old one
        apply_palette(self.settings.get("accent", ACCENTS[0]))
        self._live.apply(accent_colors())
        self.mark_swatch()

    def prep_live(self):
        if getattr(self, "_live", None) is None:
            self._live = LiveRecolor(self.root, accent_colors())

    def recolor_ui(self, live=False):
        lv = getattr(self, "_live", None)
        if lv is not None:
            lv.apply(accent_colors(), full=True)    # what was off screen catches up with the last preview
        self._live = None    # the next drag starts from what is on screen
        old = accent_colors()
        self.apply_theme()
        table = {a.lower(): b for a, b in reversed(list(zip(old, accent_colors())))}
        recolor_widgets(self.root, table, live)
        self.mark_swatch()
        if not live:
            self.relayout()    # the panels and the outline of the update bar (the walk above already did the colors)

    def preview_accent(self, color):
        # shows a color in the whole app without saving it
        self.settings["accent"] = color
        self.recolor_live()

    def mark_swatch(self):
        cur = self.settings.get("accent", ACCENTS[0]).lower()
        for col, cv in self.swatches:
            cv.itemconfigure("dot", fill=col, outline="#ffffff" if col.lower() == cur else col)

    def set_accent(self, color):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color or ""):
            self.log("Color must look like #7c6af7")
            return
        self.settings["accent"] = color.lower()
        self.hex_var.set(color.lower())
        save_settings(self.settings)
        self.recolor_ui()

    def pick_color(self):
        if Image is None or ImageTk is None:
            col = colorchooser.askcolor(self.settings.get("accent", ACCENTS[0]), parent=self.root)[1]
            if col:
                self.set_accent(col)
            return
        start = self.settings.get("accent", ACCENTS[0])
        h, s, v = colorsys.rgb_to_hsv(*(c / 255.0 for c in _rgb(start)))
        size, pad = 220, 8
        s = max(s, 0.15)
        hs = [h, s]
        pending = [None]    # the planned repaint of the app
        cost = [0.0]        # how long the last repaint took, ms
        win = tk.Toplevel(self.root, bg=BG2)
        win.title("Pick a color")
        win.resizable(False, False)
        win.transient(self.root)
        win.geometry("+%d+%d" % (self.root.winfo_rootx() + 220, self.root.winfo_rooty() + 120))
        cv = tk.Canvas(win, width=size + 2 * pad, height=size + 2 * pad, bg=BG2, highlightthickness=0, cursor="crosshair")
        cv.pack(padx=14, pady=(10, 4))
        cv.wheel = ImageTk.PhotoImage(color_wheel(size, BG2))
        cv.create_image(pad, pad, image=cv.wheel, anchor="nw")
        bright = tk.IntVar(value=int(round(v * 100)))
        mklabel(win, "Brightness", dim=True, font=FONT_S).pack()
        RSlider(win, bright, 30, 100, lambda: None).pack()
        preview = tk.Label(win, font=FONT_B, width=18, pady=6)
        preview.pack(pady=8)

        def current():
            rgb = colorsys.hsv_to_rgb(hs[0], hs[1], bright.get() / 100.0)
            return "#%02x%02x%02x" % tuple(int(round(c * 255)) for c in rgb)

        cv.ring = ImageTk.PhotoImage(ring_image())
        mark = cv.create_image(0, 0, image=cv.ring)    # one item that is only moved

        def live():
            pending[0] = None
            t0 = time.perf_counter()
            self.preview_accent(current())
            cost[0] = (time.perf_counter() - t0) * 1000.0

        def show(*_a):
            col = current()
            preview.config(text=col, bg=col, fg="#000000" if bright.get() > 60 and hs[1] < 0.6 else "#ffffff")
            angle, d = hs[0] * 2 * math.pi, hs[1] * size / 2.0
            cv.coords(mark, pad + size / 2.0 + d * math.cos(angle), pad + size / 2.0 - d * math.sin(angle))
            if pending[0] is None:    # one repaint at a time, always with the newest color; the window keeps breathing
                pending[0] = self.root.after(max(15, int(cost[0])), live)

        def stop_live():
            if pending[0] is not None:
                self.root.after_cancel(pending[0])
                pending[0] = None

        def move(e):
            dx, dy = e.x - pad - size / 2.0, pad + size / 2.0 - e.y
            hs[0] = (math.atan2(dy, dx) / (2 * math.pi)) % 1.0
            hs[1] = max(0.15, min(1.0, math.hypot(dx, dy) / (size / 2.0)))    # not pure gray or white
            show()

        def apply():
            col = current()
            stop_live()
            win.destroy()
            self.set_accent(col)

        def cancel():
            stop_live()
            win.destroy()
            self.set_accent(start)    # back to the color from before

        win.protocol("WM_DELETE_WINDOW", cancel)

        cv.bind("<Button-1>", move)
        cv.bind("<B1-Motion>", move)
        bright.trace_add("write", show)
        row = tk.Frame(win, bg=BG2)
        row.pack(pady=(0, 12))
        mkbtn(row, "Apply", apply, "accent").pack(side="left")
        mkbtn(row, "Cancel", cancel).pack(side="left", padx=8)
        show()
        win.grab_set()
        self.root.after(30, self.prep_live)    # remember the accent colors before the first drag

    def reset_look(self):
        self.settings["accent"] = ACCENTS[0]
        save_settings(self.settings)
        self.hex_var.set(ACCENTS[0])
        self.recolor_ui()

    # ---------- skeleton ----------
    def build_ui(self):
        self.bgc = tk.Canvas(self.root, bg=BG, highlightthickness=0, bd=0)
        self.bgc.pack(fill="both", expand=True)
        self.frames = {}
        self.wins = {}
        for key in ("top", "left", "right"):
            fr = tk.Frame(self.bgc, bg=BG2)
            self.frames[key] = fr
            self.wins[key] = self.bgc.create_window(0, 0, window=fr, anchor="nw")
        self.build_banner()
        self.build_top_bar(self.frames["top"])
        self.build_left(self.frames["left"])
        self.build_right(self.frames["right"])
        self.bgc.bind("<Configure>", lambda _e: self.relayout())
        self.root.after(40, self.relayout)

    TOP_HINT = "Launch Roblox only from this app."
    # (rows, show sub-labels, show hint, badge label variant) - the first one that fits is used
    TOP_SPECS = (
        dict(rows=1, sub=True, hint=True, badge=0),
        dict(rows=1, sub=False, hint=False, badge=0),
        dict(rows=1, sub=False, hint=False, badge=1),
        dict(rows=2, sub=False, hint=True, badge=0),
    )

    def relayout(self):
        c = self.bgc
        W, H = c.winfo_width(), c.winfo_height()
        if W < 100 or H < 100:
            return
        m, gap = 12, 10
        top_h = self.apply_top_layout(W - 2 * m - 28)
        ty = m
        c.delete("banner")
        if getattr(self, "banner_on", False):
            round_rect(c, m, m, W - m, m + 48, 14, fill=BG2, outline=ACCENT, tags=("panel", "banner"))
            c.coords(self.wins["banner"], m + 14, m + 7)
            c.itemconfigure(self.wins["banner"], width=max(10, W - 2 * m - 28), height=34, state="normal")
            ty += 48 + gap
        else:
            c.itemconfigure(self.wins["banner"], state="hidden")
        y0 = ty + top_h + gap
        if W < 1000:
            # narrow window: the account list goes above the tabs instead of beside them
            free = H - y0 - m - gap
            lh = int(max(190, min(free * 0.38, free - 260)))
            rects = {
                "top": (m, ty, W - m, ty + top_h),
                "left": (m, y0, W - m, y0 + lh),
                "right": (m, y0 + lh + gap, W - m, H - m),
            }
        else:
            lw = int(max(340, min(440, W * 0.33)))
            rects = {
                "top": (m, ty, W - m, ty + top_h),
                "left": (m, y0, m + lw, H - m),
                "right": (m + lw + gap, y0, W - m, H - m),
            }
        c.delete("panel&&!banner")
        for key, (x1, y1, x2, y2) in rects.items():
            round_rect(c, x1, y1 + 2, x2, y2 + 2, 16, fill=mix(BG, "#000000", 0.5), outline="", tags="panel")
            round_rect(c, x1, y1, x2, y2, 16, fill=BG2, outline=BORDER, tags="panel")
            c.coords(self.wins[key], x1 + 14, y1 + 12)
            c.itemconfigure(self.wins[key], width=max(10, x2 - x1 - 28), height=max(10, y2 - y1 - 24))
        c.tag_lower("panel")
        rb = rects["right"]
        if hasattr(self, "log_box"):
            self.log_box.configure(height=int(max(56, min(150, (rb[3] - rb[1]) * 0.22))))

    def top_need(self, spec):
        fs, fb, fn = self.f_s, self.f_big, self.f_name
        brand = 44 + 10 + max(fn.measure("Account Manager"), fs.measure("by fi6ka")) + 8
        card = 16 + 34 + 10 + 6 + max(fs.measure("Roblox memory"), fb.measure("99999 MB")
                                      + ((8 + fs.measure("avg 99999 MB")) if spec["sub"] else 0))
        right = self.multi_label.static_widths()[spec["badge"]]
        if spec["hint"]:
            right = max(right, fs.measure(self.TOP_HINT))
        return brand, card, right

    def apply_top_layout(self, avail):
        chosen = self.TOP_SPECS[-1]
        for spec in self.TOP_SPECS[:-1]:
            brand, card, right = self.top_need(spec)
            if brand + right + 3 * card + 60 <= avail:
                chosen = spec
                break
        spec = dict(chosen)
        if spec["rows"] == 2:
            share = (avail - 24) / 3.0
            spec["sub"] = share >= self.top_need(dict(spec, sub=True))[1]
            brand, _card, right = self.top_need(spec)
            half = (avail - 20) / 2.0
            spec["badge"] = 0 if (brand <= half and right <= half) else 1
        key = (spec["rows"], spec["sub"], spec["hint"], spec["badge"])
        if key != self._top_key:
            self._top_key = key
            self.place_top(spec)
        return 82 if spec["rows"] == 1 else 142

    def place_top(self, spec):
        bar = self.frames["top"]
        parts = [self.top_brand] + self.stat_frames + [self.top_right]
        for w in parts:
            w.grid_forget()
        for i in range(6):
            bar.columnconfigure(i, weight=0, minsize=0, uniform="")
        if spec["rows"] == 1:
            for i in (1, 2, 3):
                bar.columnconfigure(i, weight=1, uniform="stat")
            bar.rowconfigure(0, weight=1)
            bar.rowconfigure(1, weight=0)
            self.top_brand.grid(row=0, column=0, sticky="w", padx=(6, 10))
            for i, f in enumerate(self.stat_frames):
                f.grid(row=0, column=i + 1, sticky="ew", padx=4)
            self.top_right.grid(row=0, column=4, sticky="e", padx=(10, 8))
        else:
            for i in range(6):
                bar.columnconfigure(i, weight=1, uniform="stat2")
            bar.rowconfigure(0, weight=0)
            bar.rowconfigure(1, weight=0)
            self.top_brand.grid(row=0, column=0, columnspan=3, sticky="w", padx=(6, 10), pady=(0, 8))
            self.top_right.grid(row=0, column=3, columnspan=3, sticky="e", padx=(10, 8), pady=(0, 8))
            for i, f in enumerate(self.stat_frames):
                f.grid(row=1, column=2 * i, columnspan=2, sticky="ew", padx=4)
        for sub, opts in self.stat_subs:
            if spec["sub"]:
                sub.pack(**opts)
            else:
                sub.pack_forget()
        if spec["hint"]:
            self.top_hint.pack(anchor="e", pady=(3, 0))
        else:
            self.top_hint.pack_forget()
        self.multi_label.set_variant(spec["badge"])

    # ---------- top bar ----------
    def build_top_bar(self, bar):
        self.stat_frames, self.stat_subs, self._top_key = [], [], None
        self.f_s = tkfont.Font(font=FONT_S)
        self.f_big = tkfont.Font(font=FONT_BIG)
        self.f_name = tkfont.Font(font=("Segoe UI Semibold", 14))
        left = tk.Frame(bar, bg=BG2)
        self.top_brand = left
        logo = tk.Canvas(left, width=44, height=44, bg=BG2, highlightthickness=0, bd=0)
        logo.pack(side="left", padx=(0, 10))
        round_rect(logo, 4, 4, 40, 40, 12, fill=GRAD_A, outline=mix(ACCENT, "#ffffff", 0.25))
        logo.create_text(22, 22, text="A", fill="#ffffff", font=("Segoe UI", 14, "bold"))
        names = tk.Frame(left, bg=BG2)
        names.pack(side="left")
        mklabel(names, "Account Manager", font=("Segoe UI Semibold", 14)).pack(anchor="w")
        mklabel(names, "by fi6ka", font=FONT_S, fg=ACCENT_TXT).pack(anchor="w")
        self.st_running = self.make_stat(bar, "Running", "run")
        self.st_cpu = self.make_stat(bar, "Roblox CPU", "cpu")
        self.st_mem = self.make_stat(bar, "Roblox memory", "mem")
        right = tk.Frame(bar, bg=BG2)
        self.top_right = right
        self.multi_label = GlowBadge(right)
        self.multi_label.pack(anchor="e")
        self.top_hint = mklabel(right, self.TOP_HINT, dim=True, font=FONT_S)
        self.top_hint.pack(anchor="e", pady=(3, 0))

    def make_stat(self, parent, title, icon="run"):
        f = RFrame(parent, fill=BG3, radius=14, inset=8, width=10, height=58)
        self.stat_frames.append(f)
        inn = f.inner
        chip = tk.Canvas(inn, width=34, height=34, bg=BG3, highlightthickness=0, bd=0)
        chip.pack(side="left")
        round_rect(chip, 1, 1, 33, 33, 10, fill=mix(BG3, ACCENT, 0.14), outline=mix(BG3, ACCENT, 0.30))
        draw_icon(chip, icon, ACCENT_TXT)
        col = tk.Frame(inn, bg=BG3)
        col.pack(side="left", padx=(10, 0), fill="y")
        mklabel(col, title, dim=True, font=FONT_S).pack(anchor="w")
        row = tk.Frame(col, bg=BG3)
        row.pack(anchor="w")
        val = mklabel(row, "-", font=FONT_BIG)
        val.pack(side="left")
        sub = mklabel(row, "", dim=True, font=FONT_S)
        sub_opts = dict(side="left", padx=(8, 0), pady=(4, 0))
        sub.pack(**sub_opts)
        self.stat_subs.append((sub, sub_opts))
        return val, sub

    # ---------- left panel ----------
    def build_left(self, left):
        row1 = FlowFrame(left, hgap=2, bg=BG2)
        row1.pack(fill="x", pady=(0, 6))
        row1.add(mkbtn(row1, "Add", self.add_account, "accent", padx=12))
        row1.add(mkbtn(row1, "Edit", self.edit_selected, padx=10))
        row1.add(mkbtn(row1, "Remove", self.remove_selected, "danger", padx=10))
        row1.add(mkbtn(row1, "Check", self.check_selected, padx=10))
        self.more_btn = row1.add(mkbtn(row1, "More", self.show_more, padx=10))

        row2 = FlowFrame(left, hgap=4, vgap=4, bg=BG2)
        row2.pack(fill="x", pady=(0, 6))
        row2.add(mklabel(row2, "Search", dim=True, font=FONT_S))
        se = mkentry(row2, self.search, 8)
        row2.add(se)
        se.bind("<Return>", lambda _e: self.refresh_list(True))
        row2.add(mklabel(row2, "Group", dim=True, font=FONT_S))
        self.group_box = ttk.Combobox(row2, textvariable=self.group, state="readonly", width=9, values=["All groups"])
        row2.add(self.group_box)
        self.group_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh_list(True))
        row2.add(mkbtn(row2, "List", lambda: self.refresh_list(True), "accent", padx=14, pady=4))

        bottom = FlowFrame(left, bg=BG2)
        bottom.pack(side="bottom", fill="x", pady=(6, 0))
        bottom.add(mkbtn(bottom, "Launch selected", self.launch_selected, "accent", padx=14))
        bottom.add(mkbtn(bottom, "Launch all", self.launch_all, padx=12))
        bottom.add(mkbtn(bottom, "Stop all", self.stop_all, "danger", padx=12))
        bottom.add(mkbtn(bottom, "Up", lambda: self.move_selected(-1), padx=12))
        bottom.add(mkbtn(bottom, "Down", lambda: self.move_selected(1), padx=12))

        self.list_frame = tk.Frame(left, bg=BG2)
        self.list_frame.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(self.list_frame, bg=BG2, highlightthickness=0, bd=0, yscrollincrement=36)
        sb = ttk.Scrollbar(self.list_frame, orient="vertical", command=self.canvas.yview,
                           style="Slim.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=sb.set)
        self.list_sb = sb
        sb.configure(style="Hide.Vertical.TScrollbar")
        sb.pack(side="right", fill="y", padx=(4, 0))
        self.canvas.pack(side="left", fill="both", expand=True)
        self.list_inner = tk.Frame(self.canvas, bg=BG2)
        self.list_win = self.canvas.create_window((0, 0), window=self.list_inner, anchor="nw")
        self.list_inner.bind("<Configure>", lambda _e: self.fix_scroll())
        self.canvas.bind("<Configure>", self.on_list_cfg)

        self.build_account_menu()

    def _mk_menu(self, parent):
        return tk.Menu(parent, tearoff=0, bg=BG3, fg=FG, activebackground=ACCENT, activeforeground="#fff",
                       bd=0, relief="flat")

    def build_account_menu(self):
        m = self.menu = self._mk_menu(self.root)
        m.add_command(label="Launch selected", command=self.launch_selected)
        m.add_separator()
        cp = self._mk_menu(m)
        for label, kind in (("Username", "name"), ("Password", "pass"), ("Username:password", "both"),
                            ("Profile link", "profile")):
            cp.add_command(label=label, command=lambda k=kind: self.copy_info(k))
        m.add_cascade(label="Copy", menu=cp)
        m.add_command(label="Show account details (age, Robux, Premium)", command=self.show_details)
        m.add_command(label="Copy a fresh login ticket", command=self.copy_ticket)
        m.add_command(label="Open profile in browser", command=self.open_profile)
        m.add_command(label="Refresh cookie (rotates it, signs out other sessions)", command=self.refresh_cookie_selected)
        m.add_separator()
        sm = self._mk_menu(m)
        for label, key in (("Name (A-Z)", "name"), ("Display name (A-Z)", "display"), ("Group", "group"),
                           ("Last used (newest first)", "used"), ("Running first", "running")):
            sm.add_command(label=label, command=lambda k=key: self.sort_accounts(k))
        m.add_cascade(label="Sort accounts by", menu=sm)
        self.menu_group = self._mk_menu(m)
        m.add_cascade(label="Move to group", menu=self.menu_group)
        m.add_command(label="Edit...", command=self.edit_selected)
        m.add_command(label="Remove", command=self.remove_selected)
        m.add_separator()
        m.add_command(label="Re-login (update cookie, keep account)", command=self.relogin_selected)
        m.add_command(label="Add by cookie...", command=self.add_by_cookie)
        m.add_command(label="Refresh status", command=lambda: threading.Thread(
            target=self.refresh_live_data, daemon=True).start())
        m.add_command(label="Select all", command=self.select_all)
        m.add_command(label="Stop selected", command=self.stop_selected)

    def fill_group_menu(self):
        gm = self.menu_group
        gm.delete(0, "end")
        gm.add_command(label="(no group)", command=lambda: self.set_group(""))
        groups = sorted({a.get("group", "") for a in self.accounts if a.get("group")})
        if groups:
            gm.add_separator()
        for g in groups:
            gm.add_command(label=g, command=lambda x=g: self.set_group(x))
        gm.add_separator()
        gm.add_command(label="New group...", command=self.new_group)

    def set_group(self, group):
        accs = self.selected_accounts()
        for a in accs:
            a["group"] = group
        save_accounts(self.accounts)
        self.refresh_list()
        self.log("Moved %d account(s) to %s." % (len(accs), "'%s'" % group if group else "no group"))

    def new_group(self):
        g = simpledialog.askstring("New group", "Group name:", parent=self.root)
        if g and g.strip():
            self.set_group(g.strip())

    def sort_accounts(self, key):
        run = set(self.alive_procs())
        keys = {
            "name": lambda a: a["name"].lower(),
            "display": lambda a: (a.get("display") or a["name"]).lower(),
            "group": lambda a: (not a.get("group"), (a.get("group") or "").lower(), a["name"].lower()),
            "used": lambda a: -(a.get("last_used") or 0),
            "running": lambda a: (a["id"] not in run, a["name"].lower()),
        }
        self.accounts.sort(key=keys[key])
        save_accounts(self.accounts)
        self.refresh_list()
        self.log("Accounts sorted (%s). This is also the launch order." % key)

    def _selected_with_cookie(self):
        accs = self.selected_accounts()
        if not accs:
            self.log("Select an account first.")
        return accs

    def show_details(self):
        accs = self._selected_with_cookie()
        if not accs:
            return
        self.log("Loading details for %d account(s)..." % len(accs))

        def work():
            import datetime
            out = []
            for a in accs:
                lines = ["%s (id %s)" % (a["name"], a["id"])]
                try:
                    s_ = make_session(load_cookie(a["id"]))
                    r = s_.get("https://users.roblox.com/v1/users/%s" % a["id"], timeout=15)
                    created = (r.json().get("created") or "")[:10]
                    if created:
                        d = datetime.datetime.strptime(created, "%Y-%m-%d").date()
                        days = (datetime.date.today() - d).days
                        lines.append("  Age: %d years, %d days (created %s)" % (days // 365, days % 365, created))
                    else:
                        lines.append("  Age: unknown")
                except Exception as e:
                    lines.append("  Age: failed (%s)" % e)
                try:
                    r = s_.get("https://economy.roblox.com/v1/user/currency", timeout=15)
                    lines.append("  Robux: %s" % (r.json().get("robux") if r.status_code == 200 else "HTTP %d" % r.status_code))
                except Exception as e:
                    lines.append("  Robux: failed (%s)" % e)
                try:
                    r = s_.get("https://premiumfeatures.roblox.com/v1/users/%s/validate-membership" % a["id"], timeout=15)
                    lines.append("  Premium: %s" % (("yes" if r.text.strip().lower() == "true" else "no")
                                                      if r.status_code == 200 else "HTTP %d" % r.status_code))
                except Exception as e:
                    lines.append("  Premium: failed (%s)" % e)
                out.append("\n".join(lines))
            return "\n\n".join(out)

        self.bg(work, lambda text: messagebox.showinfo("Account details", text))

    def copy_ticket(self):
        accs = self._selected_with_cookie()
        if not accs:
            return

        def work():
            res = []
            for a in accs:
                try:
                    res.append(get_ticket(load_cookie(a["id"])))
                except Exception as e:
                    self.log("[%s] ticket failed: %s" % (a["name"], e))
            return res

        def done(tickets):
            if tickets:
                self.root.clipboard_clear()
                self.root.clipboard_append("\n".join(tickets))
                self.log("Copied %d fresh login ticket(s). Treat them like a password." % len(tickets))

        self.bg(work, done)

    def refresh_cookie_selected(self):
        accs = self._selected_with_cookie()
        if not accs:
            return
        if not messagebox.askyesno("Refresh cookie", "Rotate the cookie of %d account(s)?\nThis signs them out on "
                                                     "all other devices and sessions." % len(accs)):
            return

        def work():
            for a in accs:
                try:
                    save_cookie(a["id"], refresh_cookie(load_cookie(a["id"])))
                    self.log("[%s] cookie refreshed" % a["name"])
                except Exception as e:
                    self.log("[%s] cookie refresh failed: %s" % (a["name"], e))

        self.bg(work)

    def on_list_cfg(self, e):
        self.canvas.itemconfigure(self.list_win, width=e.width)
        self.fix_scroll()

    def fix_scroll(self):
        # Scroll only when the list is really taller than the view; otherwise pin it to the top
        ch = self.canvas.winfo_height()
        ih = self.list_inner.winfo_reqheight()
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), max(ch, ih)))
        if ih <= ch:
            self.canvas.yview_moveto(0)
            self.list_sb.configure(style="Hide.Vertical.TScrollbar")
        else:
            self.list_sb.configure(style="Slim.Vertical.TScrollbar")

    def _wheel_try(self, cv, inn, dirn):
        # scrolls cv one step; False when it cannot move that way (no overflow, or already at the edge)
        try:
            if inn.winfo_reqheight() <= cv.winfo_height():
                return False
            lo, hi = cv.yview()
            if (dirn < 0 and lo <= 0.001) or (dirn > 0 and hi >= 0.999):
                return False
            cv.yview_scroll(dirn, "units")
            return True
        except tk.TclError:
            return False

    def on_wheel(self, e):
        try:
            w = self.root.winfo_containing(e.x_root, e.y_root)
        except Exception:
            return
        dirn = -1 if e.delta > 0 else 1
        pairs = {}
        for cname, iname in (("pre_canvas", "pre_inner"), ("lay_canvas", "lay_inner"), ("mon_canvas", "mon_inner"),
                             ("canvas", "list_inner")):
            cv, inn = getattr(self, cname, None), getattr(self, iname, None)
            if cv is not None and inn is not None:
                pairs[str(cv)] = (cv, inn)
        for cv, inn in self.scroll_areas:
            pairs[str(cv)] = (cv, inn)
        while w is not None:
            p = pairs.get(str(w))
            if p is not None and self._wheel_try(p[0], p[1], dirn):
                return
            if w is getattr(self, "list_frame", None):
                self._wheel_try(self.canvas, self.list_inner, dirn)
                return
            w = getattr(w, "master", None)

    def refresh_list(self, reset=False, pos=None):
        if pos is None:
            try:
                pos = 0.0 if reset else self.canvas.yview()[0]
            except tk.TclError:
                pos = 0.0
        for child in self.list_inner.winfo_children():
            child.destroy()
        self.drag_cleanup()
        self.drag = None
        self.rows = {}
        groups = sorted({a.get("group", "") for a in self.accounts if a.get("group")})
        self.group_box.configure(values=["All groups"] + groups)
        if self.group.get() not in ["All groups"] + groups:
            self.group.set("All groups")
        text = self.search.get().strip().lower()
        grp = self.group.get()
        self.visible_ids = []
        for a in self.accounts:
            hay = " ".join((a["name"], a.get("display", ""), a.get("note", ""))).lower()
            if text and text not in hay:
                continue
            if grp != "All groups" and a.get("group", "") != grp:
                continue
            self.visible_ids.append(a["id"])
            card = RowCard(self.list_inner, a["id"], self.on_row_click, self.on_row_right,
                           self.avatars.get(a["id"]) or self.blank, self.on_row_drag)
            card.pack(fill="x", pady=2)
            self.rows[a["id"]] = card
            self.update_row(a["id"])
        self.sel &= {a["id"] for a in self.accounts}
        self.after_select()
        self.update_totals()
        self.list_inner.update_idletasks()
        self.fix_scroll()
        self.canvas.yview_moveto(pos)
        self.root.after(50, lambda: self.restore_list_scroll(pos))

    def restore_list_scroll(self, pos):
        try:
            self.fix_scroll()
            self.canvas.yview_moveto(pos)
        except tk.TclError:
            pass

    # ---------- drag and drop reordering ----------
    def drag_cleanup(self):
        g = getattr(self, "drag_ghost", None)
        self.drag_ghost = None
        if g is not None:
            try:
                g.destroy()
            except tk.TclError:
                pass

    def on_row_drag(self, phase, e, uid):
        if phase == "start":
            self.drag = {"uid": uid, "y0": e.y_root, "on": False, "slot": None, "x": 0, "off": 0}
            return
        d = getattr(self, "drag", None)
        card = self.rows.get(uid)
        if not d or d["uid"] != uid or card is None or not card.winfo_exists():
            return
        if phase == "move":
            if not d["on"]:
                if abs(e.y_root - d["y0"]) < 8 or uid not in self.sel:
                    return
                d["on"] = True
                d["slot"] = self.visible_ids.index(uid)
                d["off"] = e.y_root - card.winfo_rooty()
                d["x"] = card.winfo_rootx() - 6
                key = "#010203"
                g = tk.Toplevel(self.root, bg=key)
                g.overrideredirect(True)
                g.attributes("-topmost", True)
                g.attributes("-transparentcolor", key)
                g.attributes("-alpha", 0.82)
                g.geometry("%dx%d+%d+%d" % (card.winfo_width() + 12, RowCard.H, d["x"], card.winfo_rooty()))
                gc = RowCard(g, uid, lambda *_: None, lambda *_: None, card.avatar)
                gc.pack(fill="both", expand=True)
                gc.configure(cursor="fleur")
                gc.update_state(title=card.title, sub=card.sub, st=card.st, st_color=card.st_color,
                                stat=card.stat, sel=True, drag=True)
                self.drag_ghost = g
                card.update_state(dim=True)
                self.root.after(30, self.drag_tick)
            self.drag_step(e.y_root)
        elif phase == "end":
            self.drag = None
            if not d["on"]:
                return
            self.drag_cleanup()
            card.update_state(dim=False)
            others = [rid for rid in self.visible_ids if rid != uid]
            slot = d["slot"]
            anchor = others[slot] if slot is not None and slot < len(others) else None
            self.root.after(0, lambda: self.drop_rows(uid, anchor))

    def drag_tick(self):
        d = getattr(self, "drag", None)
        if not d or not d["on"]:
            return
        self.drag_step(self.root.winfo_pointery())
        self.root.after(30, self.drag_tick)

    def drag_step(self, y_root):
        d = getattr(self, "drag", None)
        g = getattr(self, "drag_ghost", None)
        card = self.rows.get(d["uid"]) if d else None
        if not d or g is None or card is None or not card.winfo_exists():
            return
        g.geometry("+%d+%d" % (d["x"], y_root - d["off"]))
        top = self.canvas.winfo_rooty()
        if self.list_inner.winfo_reqheight() > self.canvas.winfo_height():
            if y_root < top + 30:
                self.canvas.yview_scroll(-1, "units")
            elif y_root > top + self.canvas.winfo_height() - 30:
                self.canvas.yview_scroll(1, "units")
        others = [rid for rid in self.visible_ids if rid != d["uid"] and rid in self.rows]
        slot = sum(1 for rid in others
                   if self.rows[rid].winfo_rooty() + self.rows[rid].winfo_height() // 2 < y_root)
        if slot == d["slot"]:
            return
        d["slot"] = slot
        if slot < len(others):
            card.pack_configure(before=self.rows[others[slot]])
        elif others:
            card.pack_configure(after=self.rows[others[-1]])
        self.list_inner.update_idletasks()

    def drop_rows(self, uid, anchor):
        accs = self.accounts
        ids = self.visible_ids
        if uid in self.sel and len(self.sel) > 1:
            moving = {i for i in ids if i in self.sel}
        else:
            moving = {uid}
        if anchor in moving:
            after = ids[ids.index(anchor) + 1:] if anchor in ids else []
            anchor = next((i for i in after if i not in moving), None)
        block = [a for a in accs if a["id"] in moving]
        rest = [a for a in accs if a["id"] not in moving]
        if anchor is not None:
            pos = next(k for k, a in enumerate(rest) if a["id"] == anchor)
        else:
            last = next((i for i in reversed(ids) if i not in moving), None)
            pos = next(k for k, a in enumerate(rest) if a["id"] == last) + 1 if last else len(rest)
        new = rest[:pos] + block + rest[pos:]
        if [a["id"] for a in new] != [a["id"] for a in accs]:
            accs[:] = new
            save_accounts(accs)
        self.refresh_list()

    def update_row(self, uid):
        card = self.rows.get(uid)
        a = self.find(uid)
        if not card or not a:
            return
        proc = self.procs.get(uid)
        running = proc is not None and proc.poll() is None
        typ = self.own_pres.get(uid, self.presence.get(uid, 0)) if running else self.presence.get(uid, 0)
        if running and typ == 0:
            typ = 1
        pres_label, pres_color = PRESENCE_LABELS.get(typ, ("Offline", FG_DIM))
        show = self.opts.get("show_status", True)
        if uid in self.invalid:
            st, color = "Invalid cookie", RED
        elif running:
            st, color = ("Running - %s" % pres_label) if show else "Running", (GREEN if typ in (2, 3) else BLUE)
        else:
            st, color = (pres_label, pres_color) if show else ("", FG_DIM)
        stat = ""
        if running:
            cpu, mem = self.stats.get(proc.pid, (None, 0))
            stat = "%s | %d MB" % (("%.1f%%" % cpu) if cpu is not None else "-", mem)
        card.update_state(
            title=a.get("display") or a["name"],
            sub="@%s   %s" % (a["name"], used_text(a.get("last_used"))),
            st=st, st_color=color, stat=stat, sel=uid in self.sel,
        )

    def on_row_click(self, e, uid):
        ctrl, shift = e.state & 0x4, e.state & 0x1
        ids = self.visible_ids
        if shift and self.anchor in ids and uid in ids:
            a, b = sorted((ids.index(self.anchor), ids.index(uid)))
            rng = set(ids[a:b + 1])
            self.sel = (self.sel | rng) if ctrl else rng
        elif ctrl:
            self.sel ^= {uid}
            self.anchor = uid
        else:
            self.sel = {uid}
            self.anchor = uid
        self.after_select()

    def on_row_right(self, e, uid):
        if uid not in self.sel:
            self.sel = {uid}
            self.anchor = uid
            self.after_select()
        self.fill_group_menu()
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

    def after_select(self):
        for uid in self.rows:
            self.update_row(uid)
        names = [a["name"] for a in self.selected_accounts()]
        shown = ", ".join(names[:3]) + (" ..." if len(names) > 3 else "")
        self.sel_label.config(text="Selected accounts (%d): %s" % (len(names), shown) if names else "No accounts selected")

    def select_all(self):
        self.sel = set(self.visible_ids)
        self.after_select()

    def selected_accounts(self):
        return [a for a in self.accounts if a["id"] in self.sel]

    def find(self, uid):
        return next((a for a in self.accounts if a["id"] == uid), None)

    def show_more(self):
        b = self.more_btn
        self.fill_group_menu()
        try:
            self.menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())
        finally:
            self.menu.grab_release()

    def move_selected(self, direction):
        accs = self.accounts
        idx = [i for i, a in enumerate(accs) if a["id"] in self.sel]
        if not idx:
            return
        if direction < 0:
            for i in idx:
                if i > 0 and accs[i - 1]["id"] not in self.sel:
                    accs[i - 1], accs[i] = accs[i], accs[i - 1]
        else:
            for i in reversed(idx):
                if i < len(accs) - 1 and accs[i + 1]["id"] not in self.sel:
                    accs[i + 1], accs[i] = accs[i], accs[i + 1]
        save_accounts(accs)
        self.refresh_list()

    # ---------- right panel ----------
    def build_right(self, right):
        tab_bar = FlowFrame(right, hgap=3, vgap=4, bg=BG2)
        tab_bar.pack(fill="x", pady=(0, 10))
        self.tab_btns = {}
        for key, label in self.TABS:
            b = RButton(tab_bar, label, lambda k=key: self.show_tab(k), "tab", padx=10, pady=6, radius=12)
            tab_bar.add(b)
            self.tab_btns[key] = b

        log_box = self.log_box = RFrame(right, fill=mix(BG, "#000000", 0.35), height=150)
        log_box.pack(side="bottom", fill="x", pady=(8, 0))
        log_box.pack_propagate(False)
        lf = log_box.inner
        self.log_text = tk.Text(lf, bg=log_box.fill, fg="#c3c8d8", font=MONO, relief="flat", wrap="word",
                                state="disabled", highlightthickness=0, bd=0, selectbackground=ACCENT, spacing1=1)
        self.log_text.tag_configure("alt", background=mix(log_box.fill, "#ffffff", 0.035))
        self.log_text.tag_configure("errbg", background=mix(log_box.fill, BAD_RED, 0.10))
        self.log_text.tag_configure("ln", foreground=mix(FG_DIM, log_box.fill, 0.45))
        self.log_text.tag_configure("ts", foreground=FG_DIM)
        self.log_text.tag_configure("msg", foreground="#dde1ee")
        self.log_text.tag_configure("err", foreground="#ff8a96")
        lsb = ttk.Scrollbar(lf, orient="vertical", command=self.log_text.yview, style="Slim.Vertical.TScrollbar")
        self.log_text.configure(yscrollcommand=lsb.set)
        lsb.pack(side="right", fill="y")
        self.log_text.pack(side="left", fill="both", expand=True)
        mklabel(right, "Activity log (everything the app does is written here)", dim=True, font=FONT_S).pack(
            side="bottom", anchor="w", pady=(8, 0))

        self.page_area = tk.Frame(right, bg=BG2)
        self.page_area.pack(fill="both", expand=True)
        self.pages = {}
        self.build_home_page()
        self.build_launch_page()
        self.build_layout_page()
        self.build_monitor_page()
        self.build_presets_page()
        self.build_perf_page()
        self.build_webhook_page()
        self.build_settings_page()
        self.build_help_page()

    def new_page(self, key, title, subtitle=""):
        page = tk.Frame(self.page_area, bg=BG2)
        self.pages[key] = page
        inner = tk.Frame(page, bg=BG2)
        inner.pack(fill="both", expand=True, padx=8, pady=4)
        mklabel(inner, title, font=FONT_H).pack(anchor="w")
        accent_line(inner).pack(anchor="w", pady=(3, 4))
        if subtitle:
            mklabel(inner, subtitle, dim=True).pack(anchor="w", pady=(2, 8))
        return inner

    def show_tab(self, key):
        if key == "macro":
            self.open_macro()
            return
        self.current_tab = key
        for k, page in self.pages.items():
            page.pack_forget()
            self.tab_btns[k].set_kind("tab")
        self.pages[key].pack(fill="both", expand=True)
        self.tab_btns[key].set_kind("tab_on")
        if key == "presets":
            self.refresh_presets()
        elif key == "monitor":
            self.mon_last_layout = None
            self.update_monitor()
        elif key == "layout":
            self.lay_refresh()
        elif key == "home":
            self.home_force = True
            self.update_home()

    # ----- home -----
    def build_home_page(self):
        f = self.new_page("home", "Home", "Your accounts and how long they have been farming.")
        self.home_info = mklabel(f, "", dim=True)
        self.home_info.pack(anchor="w", pady=(0, 6))
        row = tk.Frame(f, bg=BG2)
        row.pack(fill="x", pady=(0, 8))
        mkbtn(row, "Add account", self.add_account, "accent").pack(side="left")
        mkbtn(row, "Check cookies", self.check_selected).pack(side="left", padx=6)
        rng = tk.Frame(row, bg=BG2)
        rng.pack(side="right")
        mklabel(rng, "Show", dim=True).pack(side="left", padx=(0, 8))
        if self.home_range not in ("7", "30", "all"):
            self.home_range = "7"
        self.home_range_btns = {}
        for key, text in (("7", "7 days"), ("30", "30 days"), ("all", "All time")):
            b = mkbtn(rng, text, lambda k=key: self.set_home_range(k),
                      "tab_on" if key == self.home_range else "tab", padx=10, pady=4)
            b.pack(side="left", padx=2)
            self.home_range_btns[key] = b

        body = tk.Frame(f, bg=BG2)
        body.pack(fill="both", expand=True)
        sb = ttk.Scrollbar(body, orient="vertical", style="Slim.Vertical.TScrollbar")
        sb.pack(side="right", fill="y", padx=(4, 0))
        cv = tk.Canvas(body, bg=BG2, highlightthickness=0, bd=0, yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.config(command=cv.yview)
        inner = tk.Frame(cv, bg=BG2)
        win = cv.create_window((0, 0), window=inner, anchor="nw")

        def fix(_e=None):
            ch, ih = cv.winfo_height(), inner.winfo_reqheight()
            cv.configure(scrollregion=(0, 0, cv.winfo_width(), max(ch, ih)))
            if ih <= ch:
                cv.yview_moveto(0)

        def cfg(e):
            cv.itemconfigure(win, width=e.width)
            self.home_relayout(2 if e.width >= 760 else 1)
            fix()

        inner.bind("<Configure>", fix)
        cv.bind("<Configure>", cfg)
        self.scroll_areas.append((cv, inner))

        tiles = tk.Frame(inner, bg=BG2)
        tiles.pack(fill="x", pady=(0, 6))
        self.home_tiles = {}
        for i, (k, cap) in enumerate((("total", "Time in game"), ("count", "Sessions"), ("avg", "Average session"),
                                      ("longest", "Longest session"), ("afk", "Anti-AFK inputs"))):
            t = StatTile(tiles, cap)
            t.grid(row=0, column=i, sticky="ew", padx=3)
            tiles.grid_columnconfigure(i, weight=1, uniform="hometile")
            self.home_tiles[k] = t
        self.home_grid = tk.Frame(inner, bg=BG2)
        self.home_grid.pack(fill="x")
        g = self.home_grid
        self.home_cards = [
            ChartCard(g, "Time in game per day", "Hours your accounts spent in a game - hover a bar for the exact time.",
                      draw_vbars),
            ChartCard(g, "Time of day", "When your clients are most often in a game (your local time).",
                      lambda c, *a: draw_vbars(c, *a, label_every=3)),
            ChartCard(g, "Day of week", "Which days of the week you farm the most.", draw_vbars),
            ChartCard(g, "By account", "Which accounts spent the most time in a game.", draw_hbars),
            ChartCard(g, "By game", "Which games (places) they were in.", draw_hbars),
        ]

    def home_relayout(self, cols):
        if cols == self.home_cols or not hasattr(self, "home_cards"):
            return
        self.home_cols = cols
        g = self.home_grid
        for c in range(2):
            g.grid_columnconfigure(c, weight=1 if c < cols else 0, uniform="homecol" if c < cols else "")
        for i, card in enumerate(self.home_cards):
            if cols == 2:
                row, col, span = (0, 0, 2) if i == 0 else ((i + 1) // 2, (i + 1) % 2, 1)
            else:
                row, col, span = i, 0, 1
            card.grid(row=row, column=col, columnspan=span, sticky="nsew", padx=4, pady=5)

    def set_home_range(self, key):
        self.home_range = key
        self.settings["home_range"] = key
        save_settings(self.settings)
        for k, b in self.home_range_btns.items():
            b.set_kind("tab_on" if k == key else "tab")
        self.home_force = True
        self.update_home()

    def refresh_home_charts(self):
        if not hasattr(self, "home_cards"):
            return
        now = time.time()
        days = {"7": 7, "30": 30}.get(self.home_range)
        d = stats_aggregate(self.stats_db["sessions"], now, days)
        ws_day = time.strftime("%Y-%m-%d", time.localtime(d["ws"])) if d["ws"] else ""
        afk = sum(n for k, n in self.stats_db["afk"].items() if k >= ws_day)
        t = self.home_tiles
        t["total"].set(fmt_dur(d["total"]) if d["total"] else "0m")
        t["count"].set(str(d["count"]))
        t["avg"].set(fmt_dur(d["avg"]) if d["count"] else "-")
        t["longest"].set(fmt_dur(d["longest"]) if d["count"] else "-")
        t["afk"].set(str(afk))
        lt = time.localtime(now)
        c = self.home_cards
        c[0].set_data(d["day_labels"], d["day_vals"], ACCENT, len(d["day_vals"]) - 1)
        c[1].set_data(["%02d" % i for i in range(24)], d["per_hour"], "#3b82f6", lt.tm_hour)
        c[2].set_data(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], d["per_wd"], "#8b5cf6", lt.tm_wday)
        c[3].set_data(d["by_acc"], GREEN)
        c[4].set_data(d["by_place"], "#f59e0b")

    def update_home(self):
        alive = self.alive_procs()
        self.home_info.config(text=(
            "Accounts: %d     Running clients: %d     In a game now: %d     Roblox windows: %d     Multi-instance: %s"
            % (len(self.accounts), len(alive), len(self.sess_open), len(self.stats),
               "ACTIVE" if self.multi.active else "NOT ACTIVE")
        ))
        if self.current_tab == "home" and (self.home_force or time.time() - self.home_last >= 15):
            self.home_force = False
            self.home_last = time.time()
            self.refresh_home_charts()

    # ----- play statistics -----
    def sess_track(self, uid, info):
        now = time.time()
        place = str(info.get("place") or "")
        rec = self.sess_open.get(uid)
        pid = self.ingame_since.get(uid, (None,))[0]
        if rec and ((place and rec["p"] and rec["p"] != place) or self.sess_pid.get(uid) != pid):
            self.sess_close(uid)
            rec = None
        if rec is None:
            a = self.find(uid)
            rec = {"u": uid, "n": a["name"] if a else str(uid), "p": place, "g": info.get("game") or "",
                   "s": now, "e": now}
            self.stats_db["sessions"].append(rec)
            self.sess_open[uid] = rec
            self.sess_pid[uid] = pid
        else:
            if place and not rec["p"]:
                rec["p"] = place
            if info.get("game") and not rec["g"]:
                rec["g"] = info["game"]
        self.stats_dirty = True

    def sess_close(self, uid):
        rec = self.sess_open.pop(uid, None)
        self.sess_pid.pop(uid, None)
        if rec is None:
            return
        rec["e"] = time.time()
        if rec["e"] - rec["s"] < 15:        # a flicker, not a real session
            try:
                self.stats_db["sessions"].remove(rec)
            except ValueError:
                pass
        self.stats_dirty = True

    def sess_beat(self, now):
        for rec in self.sess_open.values():
            rec["e"] = now
        if self.sess_open:
            self.stats_dirty = True
        if self.stats_dirty and now - self.stats_saved >= 60:
            self.stats_dirty = False
            self.stats_saved = now
            db = {"sessions": list(self.stats_db["sessions"]), "afk": dict(self.stats_db["afk"])}
            threading.Thread(target=save_sessions, args=(db,), daemon=True).start()

    def stats_afk(self, n):
        k = time.strftime("%Y-%m-%d")
        self.stats_db["afk"][k] = self.stats_db["afk"].get(k, 0) + n
        self.stats_dirty = True

    # ----- launch -----
    def build_launch_page(self):
        f = self.new_scroll_page("launch", "Launch / Join", "Choose where the selected accounts go, then press Launch.")
        self.sel_label = mklabel(f, "No accounts selected", fg=GREEN)
        self.sel_label.pack(anchor="w")
        head = tk.Frame(f, bg=BG2)
        head.pack(anchor="w", fill="x", pady=(12, 6))
        tk.Frame(head, bg=ACCENT, width=3).pack(side="left", fill="y", padx=(0, 8))
        mklabel(head, "Where should they go?", font=FONT_B, fg=ACCENT_TXT).pack(side="left")

        g = tk.Frame(f, bg=BG2)
        g.pack(fill="x")
        g.columnconfigure(1, weight=1)

        def radio(row, text, value, hint):
            mkradio(g, text, self.mode, value).grid(row=row, column=0, columnspan=3, sticky="w", pady=(6, 0))
            mklabel(g, hint, dim=True, font=FONT_S).grid(row=row + 1, column=0, columnspan=3, sticky="w", padx=22)

        radio(0, "Join a game", "game", "Roblox picks any public server, like the normal Play button.")
        mklabel(g, "Place ID or link").grid(row=2, column=0, sticky="w", padx=22, pady=4)
        self.place_box = ttk.Combobox(g, textvariable=self.place, values=self.settings["recent_places"])
        self.place_box.grid(row=2, column=1, sticky="ew", padx=6, ipady=3)
        self.place_box.bind("<FocusIn>", lambda _e: self.mode.get() not in ("game", "server") and self.mode.set("game"))
        mkbtn(g, "Search game...", self.search_game_dialog).grid(row=2, column=2, padx=6)

        radio(3, "Join a specific server", "server", "Put accounts into one exact server (Job ID). Leave empty to pick a random one.")
        mklabel(g, "Job ID").grid(row=5, column=0, sticky="w", padx=22, pady=4)
        je = mkentry(g, self.job)
        je.grid(row=5, column=1, sticky="ew", padx=6)
        je.bind("<FocusIn>", lambda _e: self.mode.set("server"))
        bf = tk.Frame(g, bg=BG2)
        bf.grid(row=5, column=2)
        mkbtn(bf, "Random", self.pick_random).pack(side="left", padx=(6, 0))
        mkbtn(bf, "Pick server...", self.server_picker_dialog).pack(side="left", padx=6)

        radio(6, "Join a private server", "private", "Join a VIP / private server.")
        mklabel(g, "Private server link").grid(row=8, column=0, sticky="w", padx=22, pady=4)
        pe = mkentry(g, self.private)
        pe.grid(row=8, column=1, columnspan=2, sticky="ew", padx=6)
        pe.bind("<FocusIn>", lambda _e: self.mode.set("private"))

        radio(9, "Follow a player", "player", "Join the server a friend or any player is currently in.")
        mklabel(g, "Username").grid(row=11, column=0, sticky="w", padx=22, pady=4)
        fe = mkentry(g, self.player)
        fe.grid(row=11, column=1, columnspan=2, sticky="ew", padx=6)
        fe.bind("<FocusIn>", lambda _e: self.mode.set("player"))

    def search_game_dialog(self):
        dlg = tk.Toplevel(self.root, bg=BG2)
        dlg.title("Search game")
        dlg.geometry("780x620")
        dlg.minsize(440, 380)
        dlg.transient(self.root)
        state = {"token": 0, "tiles": [], "by_place": {}, "sel": None, "cols": 0}
        var = tk.StringVar(value="")
        top = tk.Frame(dlg, bg=BG2)
        top.pack(fill="x", padx=14, pady=(12, 4))
        e = mkentry(top, var)
        e.pack(side="left", fill="x", expand=True)
        e.entry.focus_set()
        status = mklabel(dlg, "Type a game name and press Enter.", dim=True, font=FONT_S)
        status.pack(anchor="w", padx=16, pady=(0, 6))
        mkbtn(dlg, "Select", lambda: choose(), "accent", padx=22, pady=6).pack(side="bottom", pady=12)
        body = tk.Frame(dlg, bg=BG2)
        body.pack(fill="both", expand=True, padx=(14, 8))
        sb = ttk.Scrollbar(body, orient="vertical", style="Slim.Vertical.TScrollbar")
        sb.pack(side="right", fill="y", padx=(4, 0))
        cv = tk.Canvas(body, bg=BG2, highlightthickness=0, bd=0, yscrollcommand=sb.set, yscrollincrement=40)
        cv.pack(side="left", fill="both", expand=True)
        sb.config(command=cv.yview)
        inner = tk.Frame(cv, bg=BG2)
        win = cv.create_window((0, 0), window=inner, anchor="nw")

        def fix_scroll():
            ch, ih = cv.winfo_height(), inner.winfo_reqheight()
            cv.configure(scrollregion=(0, 0, cv.winfo_width(), max(ch, ih)))
            if ih <= ch:
                cv.yview_moveto(0)

        def regrid(force=False):
            cols = max(1, cv.winfo_width() // (GameTile.W + 10))
            if not force and cols == state["cols"]:
                return
            state["cols"] = cols
            for c in range(40):
                inner.grid_columnconfigure(c, weight=1 if c < cols else 0)
            for i, t in enumerate(state["tiles"]):
                t.grid(row=i // cols, column=i % cols, padx=5, pady=5)

        def on_cfg(ev):
            cv.itemconfigure(win, width=ev.width)
            regrid()
            fix_scroll()

        inner.bind("<Configure>", lambda _e: fix_scroll())
        cv.bind("<Configure>", on_cfg)
        dlg.bind("<MouseWheel>", lambda ev: cv.yview_scroll(-1 if ev.delta > 0 else 1, "units")
                 if inner.winfo_reqheight() > cv.winfo_height() else None)

        def select(tile):
            old = state["sel"]
            if old is not None and old is not tile and old.winfo_exists():
                old.set_sel(False)
            state["sel"] = tile
            tile.set_sel(True)

        def choose(tile=None):
            tile = tile or state["sel"]
            if tile is None:
                return
            g = tile.game
            self.place.set(g["place"])
            self.mode.set("game")
            self.log("Game selected: %s (%s)" % (g["name"], g["place"]))
            dlg.destroy()

        def double(tile):
            select(tile)
            choose(tile)

        def fill(tok, res):
            if tok != state["token"] or not dlg.winfo_exists():
                return
            if not res:
                status.config(text="No games found.")
                self.log("No games found.")
                return
            status.config(text="%d games - click to select, double-click to pick." % len(res))
            for g in res:
                t = GameTile(inner, g, select, double)
                state["tiles"].append(t)
                state["by_place"][g["place"]] = t
            regrid(True)
            cv.yview_moveto(0)

        def fail(tok, err):
            if tok == state["token"] and dlg.winfo_exists():
                status.config(text="Search failed: %s" % err)
            self.log("ERROR: %s" % err)

        def make_icon(data):
            if Image is None:
                return ("raw", data)
            im = Image.open(io.BytesIO(data)).convert("RGBA").resize((GameTile.ICON, GameTile.ICON), Image.LANCZOS)
            try:
                from PIL import ImageDraw
                mask = Image.new("L", im.size, 0)
                ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.size[0] - 1, im.size[1] - 1), radius=16, fill=255)
                out = Image.new("RGBA", im.size, (0, 0, 0, 0))
                out.paste(im, (0, 0), mask)
                im = out
            except Exception:
                pass
            return ("pil", im)

        def set_icon(tok, place, icon):
            tile = state["by_place"].get(place)
            if tok != state["token"] or tile is None or not tile.winfo_exists():
                return
            try:
                if icon[0] == "pil":
                    photo = ImageTk.PhotoImage(icon[1])
                else:
                    photo = tk.PhotoImage(data=base64.b64encode(icon[1]))
            except Exception:
                return
            tile.set_icon(photo)

        def do_search(_e=None):
            q = var.get().strip()
            if not q:
                return
            state["token"] += 1
            tok = state["token"]
            for t in state["tiles"]:
                t.destroy()
            state["tiles"], state["by_place"], state["sel"], state["cols"] = [], {}, None, 0
            status.config(text="Searching...")
            self.log("Searching games: %s" % q)

            def load_one(g, url):
                if tok != state["token"]:
                    return
                try:
                    icon = make_icon(requests.get(url, headers=UA, timeout=15).content)
                except Exception:
                    return
                self.q.put(lambda: set_icon(tok, g["place"], icon))

            def run():
                try:
                    res = search_games(q)
                except Exception as ex:
                    self.q.put(lambda ex=ex: fail(tok, ex))
                    return
                self.q.put(lambda: fill(tok, res))
                try:
                    urls = fetch_game_icons([g.get("universe") for g in res])
                except Exception:
                    return
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(6) as ex:
                    for g in res:
                        url = urls.get(str(g.get("universe")))
                        if url:
                            ex.submit(load_one, g, url)

            threading.Thread(target=run, daemon=True).start()

        e.bind("<Return>", do_search)
        mkbtn(top, "Search", do_search, "accent").pack(side="left", padx=6)

    def pick_random(self):
        try:
            place = parse_place(self.place.get())
        except RuntimeError as e:
            self.log("ERROR: %s" % e)
            return
        self.log("Looking for a random server...")

        def done(s):
            self.job.set(s["id"])
            self.mode.set("server")
            self.log("Server selected: %s (%s/%s players)" % (s["id"], s.get("playing"), s.get("maxPlayers")))

        self.bg(lambda: random_server(place), done)

    # ----- server picker -----
    def server_picker_dialog(self):
        old = getattr(self, "server_dlg", None)
        if old is not None and old.winfo_exists():
            old.deiconify()
            old.lift()
            return
        dlg = tk.Toplevel(self.root, bg=BG2)
        self.server_dlg = dlg
        dlg.title("Pick server")
        dlg.geometry("900x620")
        dlg.minsize(480, 380)
        dlg.transient(self.root)
        state = {"token": 0, "tiles": [], "sel": None, "sel_id": None, "cols": 0, "servers": [],
                 "icon": None, "name": "", "letter": "?"}
        sort_var = tk.StringVar(value="Most players")
        top = tk.Frame(dlg, bg=BG2)
        top.pack(fill="x", padx=14, pady=(12, 4))
        mklabel(top, "Place ID or link").pack(side="left")
        e = mkentry(top, self.place, 22)
        e.pack(side="left", padx=8)
        mkbtn(top, "Refresh", lambda: load(), "accent").pack(side="left")
        sort_box = ttk.Combobox(top, textvariable=sort_var, state="readonly", width=15,
                                values=("Most players", "Fewest players", "Best ping"))
        sort_box.pack(side="right")
        mklabel(top, "Sort").pack(side="right", padx=(0, 6))
        status = mklabel(dlg, "Enter a Place ID or a game link and press Enter.", dim=True, font=FONT_S)
        status.pack(anchor="w", padx=16, pady=(0, 6))
        mkbtn(dlg, "Select", lambda: choose(), "accent", padx=22, pady=6).pack(side="bottom", pady=12)
        body = tk.Frame(dlg, bg=BG2)
        body.pack(fill="both", expand=True, padx=(14, 8))
        sb = ttk.Scrollbar(body, orient="vertical", style="Slim.Vertical.TScrollbar")
        sb.pack(side="right", fill="y", padx=(4, 0))
        cv = tk.Canvas(body, bg=BG2, highlightthickness=0, bd=0, yscrollcommand=sb.set, yscrollincrement=40)
        cv.pack(side="left", fill="both", expand=True)
        sb.config(command=cv.yview)
        inner = tk.Frame(cv, bg=BG2)
        win = cv.create_window((0, 0), window=inner, anchor="nw")

        def fix_scroll():
            ch, ih = cv.winfo_height(), inner.winfo_reqheight()
            cv.configure(scrollregion=(0, 0, cv.winfo_width(), max(ch, ih)))
            if ih <= ch:
                cv.yview_moveto(0)

        def regrid(force=False):
            cols = max(1, cv.winfo_width() // (ServerTile.W + 10))
            if not force and cols == state["cols"]:
                return
            state["cols"] = cols
            for c in range(40):
                inner.grid_columnconfigure(c, weight=1 if c < cols else 0)
            for i, t in enumerate(state["tiles"]):
                t.grid(row=i // cols, column=i % cols, padx=5, pady=5)

        def on_cfg(ev):
            cv.itemconfigure(win, width=ev.width)
            regrid()
            fix_scroll()

        inner.bind("<Configure>", lambda _e: fix_scroll())
        cv.bind("<Configure>", on_cfg)
        dlg.bind("<MouseWheel>", lambda ev: cv.yview_scroll(-1 if ev.delta > 0 else 1, "units")
                 if inner.winfo_reqheight() > cv.winfo_height() else None)

        def select(tile):
            old_t = state["sel"]
            if old_t is not None and old_t is not tile and old_t.winfo_exists():
                old_t.set_sel(False)
            state["sel"] = tile
            state["sel_id"] = tile.server.get("id")
            tile.set_sel(True)

        def choose(tile=None):
            tile = tile or state["sel"]
            if tile is None:
                status.config(text="Click a server first.")
                return
            sv = tile.server
            self.job.set(sv["id"])
            self.mode.set("server")
            self.log("Server selected: %s (%s/%s players)" % (sv["id"], sv.get("playing"), sv.get("maxPlayers")))
            dlg.destroy()

        def double(tile):
            select(tile)
            choose(tile)

        def ordered(servers, how):
            sv = list(servers)
            if how == "Fewest players":
                sv.sort(key=lambda x: x.get("playing", 0))
            elif how == "Best ping":
                sv.sort(key=lambda x: x["ping"] if isinstance(x.get("ping"), (int, float)) else 10 ** 6)
            else:
                sv.sort(key=lambda x: -x.get("playing", 0))
            return sv

        def build_tiles():
            for t in state["tiles"]:
                t.destroy()
            state["tiles"], state["sel"], state["cols"] = [], None, 0
            for sv in state["servers"]:
                t = ServerTile(inner, sv, state["letter"], select, double)
                if state["icon"] is not None:
                    t.icon = state["icon"]
                    t.draw()
                if sv.get("id") == state["sel_id"]:
                    state["sel"] = t
                    t.set_sel(True)
                state["tiles"].append(t)
            regrid(True)
            cv.yview_moveto(0)

        def update_status(how):
            head = (state["name"] + " - ") if state["name"] else ""
            status.config(text="%s%d servers, sorted by: %s. Click to select, double-click to pick."
                               % (head, len(state["servers"]), how.lower()))

        def fill(tok, servers, how):
            if tok != state["token"] or not dlg.winfo_exists():
                return
            state["servers"] = servers
            if not servers:
                status.config(text="No public servers found for this place.")
                self.log("No public servers found.")
                return
            update_status(how)
            build_tiles()
            self.log("Loaded %d server(s)." % len(servers))

        def fail(tok, err):
            if tok == state["token"] and dlg.winfo_exists():
                status.config(text="Loading failed: %s" % err)
            self.log("ERROR: %s" % err)

        def set_name(tok, name):
            if tok != state["token"] or not dlg.winfo_exists():
                return
            state["name"], state["letter"] = name, name[:1]
            for t in state["tiles"]:
                t.letter = (name[:1] or "?").upper()
                t.draw()
            if state["servers"]:
                update_status(sort_var.get())

        def set_icon(tok, pil):
            if tok != state["token"] or not dlg.winfo_exists():
                return
            try:
                photo = ImageTk.PhotoImage(pil)
            except Exception:
                return
            state["icon"] = photo
            for t in state["tiles"]:
                t.set_icon(photo)

        def load(_e=None):
            try:
                place = parse_place(self.place.get())
            except RuntimeError as ex:
                status.config(text=str(ex))
                return
            state["token"] += 1
            tok = state["token"]
            how = sort_var.get()
            if state.get("place") != place:       # another game: icon and name must be fetched again
                state["place"], state["icon"], state["name"], state["letter"] = place, None, "", "?"
            for t in state["tiles"]:
                t.destroy()
            state["tiles"], state["servers"], state["sel"], state["cols"] = [], [], None, 0
            status.config(text="Loading servers...")
            self.log("Loading servers for place %s (%s)..." % (place, how.lower()))

            def run():
                try:
                    if how == "Best ping":
                        # ping has no server-side order: take both ends of the list and sort them here
                        merged = {}
                        for order in ("Desc", "Asc"):
                            for sv in fetch_servers(place, 100, order):
                                merged[sv["id"]] = sv
                        servers = list(merged.values())
                    else:
                        # Roblox sorts: Asc = emptiest first, Desc = fullest first
                        servers = fetch_servers(place, 100, "Asc" if how == "Fewest players" else "Desc")
                except Exception as ex:
                    self.q.put(lambda ex=ex: fail(tok, ex))
                    return
                servers = ordered(servers, how)
                self.q.put(lambda: fill(tok, servers, how))
                if not servers or state["icon"] is not None or state["name"]:
                    return
                name, url = fetch_place_info(place)
                if name:
                    self.q.put(lambda: set_name(tok, name))
                if url and Image is not None:
                    try:
                        icon = make_round_icon(requests.get(url, headers=UA, timeout=15).content, ServerTile.ICON, 12)
                    except Exception:
                        icon = None
                    if icon is not None:
                        self.q.put(lambda: set_icon(tok, icon))

            threading.Thread(target=run, daemon=True).start()

        e.bind("<Return>", load)
        sort_var.trace_add("write", lambda *_a: load())
        try:
            parse_place(self.place.get())
        except RuntimeError:
            e.entry.focus_set()
        else:
            load()

    # ----- layout -----
    LAY_INT = {"cols": (0, 60), "gap": (0, 200), "margin": (0, 1000), "w": (100, 7680), "h": (100, 4320),
               "wait_ms": (0, 30000)}

    def build_layout_page(self):
        f = self.new_scroll_page("layout", "Windows & Layout", "Spread your Roblox windows over the screen.")
        cfg = dict(LAYOUT_DEFAULTS, **(self.settings.get("layout") or {}))
        self.settings["layout"] = cfg
        self.lay_cfg_ready = False
        V = self.lay_v = {}
        for k in ("cols", "gap", "margin", "w", "h", "wait_ms"):
            V[k] = tk.StringVar(value=str(cfg[k]))
        V["size_mode"] = tk.StringVar(value=cfg["size_mode"])
        V["monitor"] = tk.StringVar()
        for k in ("stretch_last", "borderless", "bypass_min", "full_monitor", "auto_capture", "hotkeys", "live_apply", "keep_layout", "hide_covered"):
            V[k] = tk.BooleanVar(value=bool(cfg[k]))
        V["size_mode"].trace_add("write", lambda *_a: self.lay_changed())
        ch = self.lay_changed

        # --- preview
        self.section(f, "Preview", first=True)
        self.lay_cv = tk.Canvas(f, height=250, bg=mix(BG, "#000000", 0.25), highlightthickness=1, highlightbackground=BORDER, bd=0)
        self.lay_cv.pack(fill="x")
        self.lay_cv.bind("<Configure>", lambda _e: self.lay_draw())
        self.lay_cv.bind("<ButtonPress-1>", self.lay_drag_start)
        self.lay_cv.bind("<B1-Motion>", self.lay_drag_move)
        self.lay_cv.bind("<ButtonRelease-1>", self.lay_drag_end)
        self.lay_font = tkfont.Font(font=("Segoe UI", 8, "bold"))
        self.lay_caption = mklabel(f, "", dim=True, font=FONT_S)
        self.lay_caption.pack(anchor="w", pady=(4, 0))
        mklabel(f, "Drag a cell onto another one to swap those two accounts.", dim=True, font=FONT_S).pack(anchor="w")
        row = tk.Frame(f, bg=BG2)
        row.pack(fill="x", pady=(6, 0))
        self.lay_note = mklabel(row, "", dim=True, font=FONT_S, justify="left", wraplength=480)
        self.lay_note.pack(side="left", anchor="w")
        InfoIcon(row, "Windows can be moved by this app to ANY size. Roblox itself refuses to get smaller than a "
                      "minimum size when you drag it by hand; with 'Bypass minimum size' on, this app skips that "
                      "limit. 'Re-measure' shows the minimum size Roblox enforces on a normal resize.").pack(side="right")
        mkbtn(row, "Re-measure", self.lay_measure).pack(side="right", padx=8)

        # --- screen
        self.section(f, "Screen")
        def mon_combo(r):
            self.lay_mon_cb = mkcombo(r, V["monitor"], [], 44, ch)
            self.lay_mon_cb.pack(side="left")

        self.line(f, "Monitor", mon_combo,
                  "The screen the windows are spread over. The main (primary) screen is always Monitor 1.")
        self.lay_refresh_monitors()
        self.check_line(f, "Cover the taskbar (use the whole monitor)", V["full_monitor"], ch,
                        "Off: windows stay inside the work area and never go under the taskbar.\n"
                        "On: the whole monitor is used.", "Off by default - the taskbar stays visible.")

        # --- grid
        self.section(f, "Grid")
        self.check_line(f, "Apply changes immediately", V["live_apply"], ch,
                        "When on, every change below re-arranges the windows right away (after a short pause). "
                        "When off, press 'Arrange now'.", "Windows follow the settings as you change them.")
        self.line(f, "Columns", lambda r: mkspin(r, V["cols"], 0, 60, ch, 5).pack(side="left"),
                  "How many windows per row. 0 = automatic: the app picks the number that gives the nicest window shape.")
        self.hint(f, "0 = automatic.")
        self.line(f, "Gap between windows (px)", lambda r: mkspin(r, V["gap"], 0, 200, ch, 5).pack(side="left"),
                  "Empty space between neighbouring windows.")
        self.line(f, "Margin around the grid (px)", lambda r: mkspin(r, V["margin"], 0, 1000, ch, 5).pack(side="left"),
                  "Empty space between the grid and the screen edge.")
        self.hint(f, "")
        mklabel(f, "Window size").pack(anchor="w")
        mkradio(f, "Fit to the grid (windows fill the screen)", V["size_mode"], "fit").pack(anchor="w")
        crow = tk.Frame(f, bg=BG2)
        crow.pack(anchor="w")
        mkradio(crow, "Custom size", V["size_mode"], "custom").pack(side="left")
        self.lay_size_spins = [mkspin(crow, V["w"], 100, 7680, ch, 6), mkspin(crow, V["h"], 100, 4320, ch, 6)]
        self.lay_size_spins[0].pack(side="left", padx=(12, 4))
        mklabel(crow, "\u00d7").pack(side="left")
        self.lay_size_spins[1].pack(side="left", padx=4)
        mklabel(crow, "px").pack(side="left", padx=(2, 0))
        InfoIcon(crow, "Every window gets exactly this size. If they do not all fit on the screen, they overlap "
                       "evenly instead of leaving it.").pack(side="left", padx=8)
        self.hint(f, "Tip: with a custom size and columns = 0 the app fits as many windows per row as possible. "
                     "Width and height unlock only with 'Custom size'.")
        self.lay_stretch_cb = self.check_line(f, "Stretch the last row to the full width", V["stretch_last"], ch,
                        "When the last row is not full, its windows grow to fill the row (only in 'Fit to the grid').",
                        "Avoids an empty gap at the end.")
        self.check_line(f, "Remove window borders", V["borderless"], ch,
                        "Removes the title bar and frame so the windows touch each other with no wasted pixels. "
                        "'Restore borders' brings them back.", "Cleaner grid, no title bars.")
        self.check_line(f, "Bypass Roblox's minimum window size", V["bypass_min"], ch,
                        "Lets windows be smaller than Roblox normally allows.", "Needed for very small windows.")

        # --- automation
        self.section(f, "Automation")
        self.check_line(f, "Auto-capture new Roblox windows", V["auto_capture"], ch,
                        "Watches for Roblox windows that open or close and arranges the grid again by itself.",
                        "Re-arranges when a window opens or closes (OFF by default).")
        self.line(f, "Wait (milliseconds)", lambda r: self._lay_wait_spin(r, ch),
                  "How long to wait after a window appears before arranging, so it can finish opening.")
        self.hint(f, "Short wait so the new window can finish opening.")
        self.check_line(f, "Keep windows at their layout size", V["keep_layout"], ch,
                        "Every few seconds checks the Roblox windows and puts back any window whose size changed "
                        "(Roblox resets it on rejoin, teleport or when a game loads). Windows made big with F11 and "
                        "minimized windows are left alone. Manually resized windows are put back too.",
                        "Fixes windows that grow back to big after a rejoin (ON by default).")
        self.check_line(f, "Minimize Roblox windows covered by other windows", V["hide_covered"], ch,
                        "Every few seconds checks which Roblox windows are fully hidden behind other windows and "
                        "minimizes them (they keep running). A window you bring back yourself is not minimized again.",
                        "Hidden windows are minimized, windows you open stay open (OFF by default).")
        self.check_line(f, "Enable hotkeys (F11 window size, F12 blocked)", V["hotkeys"], ch,
                        "F11 on a Roblox window in front: full screen, press again for a bit smaller window, "
                        "again to go back into its layout cell. F12 does nothing in Roblox, so it cannot start "
                        "a recording. Both keys work only while a Roblox window is in front, other programs "
                        "keep them. Ctrl+Alt+F9 arranges all windows from any program.",
                        "F11 full screen / smaller / layout, F12 blocked in Roblox, Ctrl+Alt+F9 arrange.")

        # --- windows
        self.section(f, "Your Roblox windows")
        self.lay_summary = mklabel(f, "Looking for windows...", dim=True, font=FONT_S)
        self.lay_summary.pack(anchor="w", pady=(0, 6))
        rf = RFrame(f, height=290)
        rf.pack(fill="x")
        rf.pack_propagate(False)
        self.lay_rows, self.lay_row_order = {}, []
        tsb = ttk.Scrollbar(rf.inner, orient="vertical", style="Slim.Vertical.TScrollbar")
        tsb.pack(side="right", fill="y", padx=(4, 0))
        self.lay_canvas = self.lay_tree = tk.Canvas(rf.inner, bg=rf.fill, highlightthickness=0, bd=0,
                                                    yscrollcommand=tsb.set)
        self.lay_canvas.pack(side="left", fill="both", expand=True)
        tsb.config(command=self.lay_canvas.yview)
        self.lay_inner = tk.Frame(self.lay_canvas, bg=rf.fill)
        self.lay_win = self.lay_canvas.create_window((0, 0), window=self.lay_inner, anchor="nw")
        self.lay_inner.bind("<Configure>", lambda _e: self.lay_list_fix())
        self.lay_canvas.bind("<Configure>", lambda e: (self.lay_canvas.itemconfigure(self.lay_win, width=e.width),
                                                       self.lay_list_fix()))
        self.hint(f, "Double-click a row to take that window out of the grid (or put it back). Hover an avatar to see the account.")
        brow = tk.Frame(f, bg=BG2)
        brow.pack(anchor="w", pady=(2, 10))
        mkbtn(brow, "Arrange now", self.arrange, "accent").pack(side="left")
        mkbtn(brow, "Refresh list", self.lay_refresh).pack(side="left", padx=8)
        mkbtn(brow, "Restore borders", self.lay_restore_borders).pack(side="left")
        InfoIcon(brow, "Arrange now: puts every window in the grid.\nRefresh list: looks for windows again.\n"
                       "Restore borders: gives the windows back their title bar and frame.").pack(side="left", padx=8)
        self.lay_snap = tuple(cfg[k] for k in ("monitor", "cols", "gap", "margin", "size_mode", "w", "h",
                                              "stretch_last", "borderless", "bypass_min", "full_monitor"))
        self.lay_cfg_ready = True
        self.lay_update_state()
        self.lay_update_note()

    def lay_update_state(self):
        # width / height only matter for a custom size; "stretch last row" only for fit-to-grid
        try:
            custom = self.lay_v["size_mode"].get() == "custom"
            for sp in self.lay_size_spins:
                sp.configure(state="normal" if custom else "disabled")
            self.lay_stretch_cb.configure(state="disabled" if custom else "normal")
        except (AttributeError, tk.TclError):
            return

    def _lay_wait_spin(self, row, cmd):
        sp = mkspin(row, self.lay_v["wait_ms"], 0, 30000, cmd, 7)
        sp.configure(increment=100)
        sp.pack(side="left")

    def lay_apply_cfg(self, new):
        # load a whole layout config (from a preset) into the Layout tab
        cfg = dict(LAYOUT_DEFAULTS, **new)
        self.settings["layout"] = cfg
        V = self.lay_v
        self.lay_cfg_ready = False
        for k in ("cols", "gap", "margin", "w", "h", "wait_ms"):
            V[k].set(str(cfg[k]))
        V["size_mode"].set(cfg["size_mode"])
        for k in ("stretch_last", "borderless", "bypass_min", "full_monitor", "auto_capture", "hotkeys", "live_apply", "keep_layout", "hide_covered"):
            V[k].set(bool(cfg[k]))
        self.lay_snap = tuple(cfg[k] for k in ("monitor", "cols", "gap", "margin", "size_mode", "w", "h",
                                              "stretch_last", "borderless", "bypass_min", "full_monitor"))
        self.lay_refresh_monitors()
        self.lay_cfg_ready = True
        self.lay_update_state()
        self.lay_changed()

    # --- settings -> config
    def lay_changed(self):
        if not getattr(self, "lay_cfg_ready", False):
            return
        cfg, V = self.settings["layout"], self.lay_v
        labels = self.lay_mon_labels()
        if V["monitor"].get() in labels:
            cfg["monitor"] = labels.index(V["monitor"].get())
        for k, (lo, hi) in self.LAY_INT.items():
            cfg[k] = _int(V[k].get(), LAYOUT_DEFAULTS[k], lo, hi)
        cfg["size_mode"] = V["size_mode"].get()
        for k in ("stretch_last", "borderless", "bypass_min", "full_monitor", "auto_capture", "hotkeys", "live_apply", "keep_layout", "hide_covered"):
            cfg[k] = bool(V[k].get())
        save_settings(self.settings)
        keys = ("monitor", "cols", "gap", "margin", "size_mode", "w", "h", "stretch_last", "borderless",
                "bypass_min", "full_monitor")
        snap = tuple(cfg[k] for k in keys)
        if snap != getattr(self, "lay_snap", None):
            first = getattr(self, "lay_snap", None) is None
            self.lay_snap = snap
            if cfg["live_apply"] and not first:
                if getattr(self, "lay_job", None):
                    self.root.after_cancel(self.lay_job)
                self.lay_job = self.root.after(500, lambda: self.arrange(keep_min=True))
        if cfg["hotkeys"] != bool(self.lay_hk):
            self.lay_hotkeys_apply()
        self.lay_update_state()
        self.lay_update_note()
        self.lay_draw()

    # --- monitors
    def lay_mon_labels(self):
        return ["Monitor %d - %d \u00d7 %d%s" % (i + 1, m["w"], m["h"], " (primary)" if m["primary"] else "")
                for i, m in enumerate(self.lay_mons)]

    def lay_refresh_monitors(self):
        self.lay_mons = list_monitors()
        labels = self.lay_mon_labels()
        idx = min(self.settings["layout"]["monitor"], len(labels) - 1)
        self.lay_mon_cb.configure(values=labels)
        self.lay_v["monitor"].set(labels[idx])

    def lay_cur_mon(self):
        if not self.lay_mons:
            self.lay_mons = list_monitors()
        return self.lay_mons[min(self.settings["layout"]["monitor"], len(self.lay_mons) - 1)]

    # --- window list
    def lay_gather(self):
        # (windows ordered like the account list, number of Roblox processes without a window)
        pids = list_roblox_pids()
        hm = find_window_map(pids)
        try:
            by_pid = {p.pid: uid for uid, p in dict(self.procs).items()}
        except RuntimeError:
            by_pid = {}
        order = {a["id"]: i for i, a in enumerate(self.accounts)}
        names = {a["id"]: a["name"] for a in self.accounts}
        rank = {k: i for i, k in enumerate(self.settings.get("layout_order") or [])}
        wins = []
        for pid, hwnd in hm.items():
            uid = by_pid.get(pid)
            key = str(uid) if uid is not None else "pid:%d" % pid
            rc = wintypes.RECT()
            _WU.GetWindowRect(hwnd, ctypes.byref(rc))
            wins.append(dict(hwnd=hwnd, pid=pid, uid=uid, key=key, name=names.get(uid) or "Roblox",
                             order=rank.get(key, 10 ** 6 + order.get(uid, 10 ** 6)),
                             iconic=bool(_WU.IsIconic(hwnd)), rect=(rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)))
        wins.sort(key=lambda w: (w["order"], w["pid"]))
        return wins, len(set(pids) - set(hm))

    def lay_refresh(self):
        try:
            self.lay_refresh_monitors()
        except tk.TclError:
            return
        self.bg(self.lay_gather, self.lay_got_windows)

    def lay_list_fix(self):
        try:
            ch, ih = self.lay_canvas.winfo_height(), self.lay_inner.winfo_reqheight()
            self.lay_canvas.configure(scrollregion=(0, 0, self.lay_canvas.winfo_width(), max(ch, ih)))
            if ih <= ch:
                self.lay_canvas.yview_moveto(0)
        except (AttributeError, tk.TclError):
            pass

    def lay_got_windows(self, res):
        self.lay_wins, orphans = res
        self.lay_orph = orphans
        try:
            rows = self.lay_rows
            pids = [w["pid"] for w in self.lay_wins]
            for pid in [p for p in rows if p not in pids]:
                rows.pop(pid).destroy()
            for i, w in enumerate(self.lay_wins, 1):
                row = rows.get(w["pid"])
                if row is None:
                    row = rows[w["pid"]] = WinRow(self.lay_inner, self, w["pid"], self.lay_toggle_pid)
                x, y, cw, ch = w["rect"]
                pos = "minimized" if w["iconic"] else "%d, %d  -  %d \u00d7 %d" % (x, y, cw, ch)
                row.update_state(n=i, uid=w["uid"], name=w["name"], pid=w["pid"], pos=pos,
                                 in_grid=w["pid"] not in self.lay_excl)
            if self.lay_row_order != pids:
                for pid in pids:
                    rows[pid].pack_forget()
                    rows[pid].pack(fill="x", pady=2)
                self.lay_row_order = pids
            self.lay_summary.config(text="%d window(s) found, %d process(es) without a window." % (len(self.lay_wins), orphans))
            self.lay_list_fix()
        except tk.TclError:
            return
        self.lay_draw()

    def lay_reorder(self, newkeys):
        # the grid cells now hold these windows in this order: the saved order changes only for these windows
        if len(set(newkeys)) != len(newkeys):
            return
        old = [w["key"] for w in self.lay_acts]
        moved = {k for i, k in enumerate(newkeys) if i >= len(old) or old[i] != k}
        live = {w["key"] for w in self.lay_wins}
        lst = [str(k) for k in (self.settings.get("layout_order") or [])]
        lst = [k for k in lst if not k.startswith("pid:") or k in live]
        for w in self.lay_wins:
            if w["key"] not in lst:
                lst.append(w["key"])
        idxs = sorted(lst.index(k) for k in newkeys)
        for i, k in zip(idxs, newkeys):
            lst[i] = k
        self.settings["layout_order"] = lst
        save_settings(self.settings)
        rank = {k: n for n, k in enumerate(lst)}
        self.lay_wins.sort(key=lambda w: (rank.get(w["key"], 10 ** 6), w["pid"]))
        self.lay_got_windows((self.lay_wins, self.lay_orph))
        if moved and self.settings["layout"].get("live_apply", True):
            self.bg(lambda: self.lay_arrange_work(subset=moved, keep_min=True), self.lay_arranged)

    def lay_drag_start(self, e):
        self.lay_drag = None
        for i, w in enumerate(self.lay_acts):
            r = self.lay_pos.get(w["key"])
            if r and r[0] <= e.x <= r[2] and r[1] <= e.y <= r[3]:
                self.lay_drag = {"key": w["key"], "src": i, "prov": list(range(len(self.lay_acts))),
                                 "dx": e.x - (r[0] + r[2]) / 2.0, "dy": e.y - (r[1] + r[3]) / 2.0, "moved": False}
                self.lay_cv.configure(cursor="fleur")
                self.lay_paint()          # the cell is drawn lifted (bigger, with a shadow)
                return

    def lay_drag_move(self, e):
        d = self.lay_drag
        if not d or d["key"] not in self.lay_pos:
            return
        d["moved"] = True
        x1, y1, x2, y2 = self.lay_pos[d["key"]]
        hw, hh = (x2 - x1) / 2.0, (y2 - y1) / 2.0
        cx, cy = e.x - d["dx"], e.y - d["dy"]
        self.lay_pos[d["key"]] = (cx - hw, cy - hh, cx + hw, cy + hh)
        if self.lay_slots:
            best = min(range(len(self.lay_slots)), key=lambda i: (
                (self.lay_slots[i][0] + self.lay_slots[i][2]) / 2.0 - e.x) ** 2 + (
                (self.lay_slots[i][1] + self.lay_slots[i][3]) / 2.0 - e.y) ** 2)
            if best != d["prov"].index(d["src"]):
                d["prov"].remove(d["src"])
                d["prov"].insert(best, d["src"])
                self._lay_targets(d["prov"])
                self.lay_animate()
        self.lay_paint()

    def lay_drag_end(self, e):
        d, self.lay_drag = self.lay_drag, None
        try:
            self.lay_cv.configure(cursor="")
        except tk.TclError:
            return
        if not d:
            return
        n = len(self.lay_acts)
        if d["moved"] and d["prov"] != list(range(n)) and len(d["prov"]) == n:
            self.lay_reorder([self.lay_acts[wi]["key"] for wi in d["prov"]])
        else:
            self._lay_targets(list(range(n)))
        self.lay_animate()

    def lay_watch_loop(self):
        # while the Layout tab is open, notice moved / resized / closed / new windows within half a second
        sig = None
        while not self.stopping:
            time.sleep(0.5)
            if self.current_tab != "layout" or not hasattr(self, "lay_tree") or getattr(self, "lay_drag", None):
                sig = None
                continue
            try:
                wins, orph = self.lay_gather()
                cur = (tuple((w["hwnd"], w["pid"], w["iconic"], w["rect"], w["key"]) for w in wins), orph)
                if cur != sig:
                    sig = cur
                    self.q.put(lambda r=(wins, orph): self.lay_got_windows(r))
            except Exception:
                pass

    def lay_toggle_pid(self, pid):
        self.lay_excl.symmetric_difference_update({pid})
        self.lay_got_windows((self.lay_wins, self.lay_orph))

    def lay_active(self):
        return [w for w in self.lay_wins if w["pid"] not in self.lay_excl]

    # --- preview
    def lay_update_note(self):
        cfg = self.settings["layout"]
        if cfg["bypass_min"]:
            txt = "Windows can be resized freely: Roblox's minimum size is bypassed (measured when you arrange)."
        elif self.lay_min:
            txt = "Roblox does not go below %d \u00d7 %d; smaller cells are made bigger (press Re-measure to check again)." % self.lay_min
        else:
            txt = "Roblox keeps a minimum window size. Turn on the bypass to go smaller (Re-measure shows the limit)."
        try:
            if cfg["size_mode"] == "custom":
                l, t, r, b = self.lay_cur_mon()["rect" if cfg["full_monitor"] else "work"]
                if cfg["w"] > r - l - 2 * cfg["margin"] or cfg["h"] > b - t - 2 * cfg["margin"]:
                    txt += "\nThe custom size is bigger than the free screen area: windows will stick out."
        except (AttributeError, IndexError, KeyError, tk.TclError):
            pass
        try:
            self.lay_note.config(text=txt)
        except tk.TclError:
            pass

    @staticmethod
    def _fit_text(font, text, maxw):
        if font.measure(text) <= maxw:
            return text
        while text and font.measure(text + "\u2026") > maxw:
            text = text[:-1]
        return text + "\u2026" if text else ""

    def _lay_targets(self, seq):
        # seq[k] = index (in lay_acts) of the window that sits in grid slot k
        self.lay_tgt, self.lay_num = {}, {}
        for k, wi in enumerate(seq):
            if k < len(self.lay_slots) and wi < len(self.lay_acts):
                key = self.lay_acts[wi]["key"]
                self.lay_tgt[key] = self.lay_slots[k]
                self.lay_num[key] = k + 1

    def lay_draw(self):
        # recomputes the grid slots; the cells then glide to their slots
        try:
            cv = self.lay_cv
            cw, chh = cv.winfo_width(), cv.winfo_height()
        except (AttributeError, tk.TclError):
            return
        if cw < 60:
            return
        cfg, mon = self.settings["layout"], self.lay_cur_mon()
        ml, mt, mr, mb = mon["rect"]
        mw, mh = mr - ml, mb - mt
        s = min((cw - 24) / float(mw), (chh - 24) / float(mh))
        ox, oy = (cw - mw * s) / 2.0, (chh - mh * s) / 2.0
        self.lay_geo = (ox, oy, ox + mw * s, oy + mh * s)
        wins = self.lay_active()
        self.lay_acts = wins
        slots = []
        for (x, y, w, h) in compute_layout(len(wins), mon["rect"] if cfg["full_monitor"] else mon["work"], cfg):
            x1, y1 = ox + (x - ml) * s, oy + (y - mt) * s
            slots.append((x1, y1, x1 + w * s, y1 + h * s))
        self.lay_slots = slots
        d = self.lay_drag
        if d and len(d["prov"]) != len(wins):
            d = self.lay_drag = None
        self._lay_targets(d["prov"] if d else list(range(len(wins))))
        for k in list(self.lay_pos):
            if k not in self.lay_tgt:
                del self.lay_pos[k]
        for k, r in self.lay_tgt.items():
            self.lay_pos.setdefault(k, r)          # a new window appears in place, the others glide
        lab = self.lay_mon_labels()
        self.lay_caption.config(text="%d window(s) in the grid  -  %s" % (
            len(wins), lab[min(cfg["monitor"], len(lab) - 1)]))
        self.lay_paint()
        self.lay_animate()

    def lay_animate(self):
        if self.lay_anim_job is None:
            self.lay_anim_job = self.root.after(16, self._lay_tick)

    def _lay_tick(self):
        self.lay_anim_job = None
        d = self.lay_drag
        busy = False
        for k, tgt in self.lay_tgt.items():
            if d and d["key"] == k:
                continue                      # the lifted cell follows the mouse
            cur = self.lay_pos.get(k, tgt)
            new = tuple(c + (t - c) * 0.34 for c, t in zip(cur, tgt))
            if max(abs(t - c) for c, t in zip(new, tgt)) < 0.6:
                new = tgt
            else:
                busy = True
            self.lay_pos[k] = new
        try:
            self.lay_paint()
        except tk.TclError:
            return
        if busy:
            self.lay_animate()

    def _lay_avatar(self, uid, size):
        # avatar of an account scaled to `size` px, or None when it is not loaded (yet)
        if uid is None:
            return None
        size = int(max(12, min(80, size)))
        raw = self.avatar_pil.get(uid)
        if raw is not None and ImageTk is not None:
            img = self.lay_av_cache.get((uid, size))
            if img is None:
                img = self.lay_av_cache[(uid, size)] = ImageTk.PhotoImage(raw.resize((size, size), Image.LANCZOS))
            return img
        img = self.avatars.get(uid)
        return img if img is not None and img.width() <= size else None

    def _lay_cell(self, cv, r, win, num, lifted):
        x1, y1, x2, y2 = r
        if lifted:
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            hw, hh = (x2 - x1) / 2.0 * 1.12, (y2 - y1) / 2.0 * 1.12
            x1, y1, x2, y2 = cx - hw, cy - hh, cx + hw, cy + hh
            round_rect(cv, x1 + 5, y1 + 7, x2 + 5, y2 + 7, 8, fill="#040508", outline="")   # shadow
        rad = max(1, min(7, (x2 - x1) / 3.0, (y2 - y1) / 3.0))
        round_rect(cv, x1 + 1, y1 + 1, x2 - 1, y2 - 1, rad,
                   fill=mix(BG3, ACCENT, 0.42 if lifted else 0.26), outline="#ffffff" if lifted else ACCENT,
                   width=2 if lifted else 1)
        cw, ch = x2 - x1, y2 - y1
        av = self._lay_avatar(win.get("uid"), min(cw, ch) - 8) if min(cw, ch) >= 20 else None
        if av is not None:
            cv.create_image((x1 + x2) / 2, (y1 + y2) / 2, image=av)
            if min(cw, ch) >= 46:
                cv.create_text(x1 + 5, y1 + 4, anchor="nw", text=str(num), fill="#ffffff", font=self.lay_font)
        elif cw > 22 and ch > 14:
            txt = self._fit_text(self.lay_font, "%d %s" % (num, win["name"]), cw - 8)
            cv.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=txt, fill="#ffffff", font=self.lay_font)

    def lay_grid_rects(self):
        # the real cell grid for the current size settings: bigger windows -> fewer, larger cells
        try:
            cfg, mon = self.settings["layout"], self.lay_cur_mon()
            gx1, gy1, gx2, gy2 = self.lay_geo
            ml, mt, mr, mb = mon["rect"]
            s = (gx2 - gx1) / float(max(1, mr - ml))
            l, t, r, b = mon["rect"] if cfg["full_monitor"] else mon["work"]
            m, gap = cfg["margin"], cfg["gap"]
            l, t, r, b = l + m, t + m, r - m, b - m
            aw, ah = max(1, r - l), max(1, b - t)
            n = len(self.lay_acts)
            if cfg["size_mode"] == "custom":
                w, h = max(1, cfg["w"]), max(1, cfg["h"])
                cols = cfg["cols"] or max(1, (aw + gap) // (w + gap))
                rows = max(1, (ah + gap) // (h + gap))
            else:
                cols = cfg["cols"] or (auto_cols(n, aw, ah, gap) if n else 2)
                cols = max(1, min(cols, n) if n else cols)
                rows = -(-n // cols) if n else 2
                w, h = (aw - gap * (cols - 1)) / float(cols), (ah - gap * (rows - 1)) / float(rows)
            out = []
            for rr in range(int(min(rows, 40))):
                for cc in range(int(min(cols, 40))):
                    x, y = l + cc * (w + gap), t + rr * (h + gap)
                    if x >= r or y >= b:
                        continue
                    out.append((gx1 + (x - ml) * s, gy1 + (y - mt) * s,
                                gx1 + (min(x + w, r) - ml) * s, gy1 + (min(y + h, b) - mt) * s))
            return out
        except (KeyError, IndexError, AttributeError, tk.TclError, ZeroDivisionError):
            return []

    def lay_paint(self):
        cv = self.lay_cv
        cv.delete("all")
        gx1, gy1, gx2, gy2 = self.lay_geo
        cv.create_rectangle(gx1, gy1, gx2, gy2, fill=mix(BG, "#000000", 0.25), outline=BORDER)
        for (x1, y1, x2, y2) in self.lay_grid_rects():
            rad = max(1, min(7, (x2 - x1) / 4.0, (y2 - y1) / 4.0))
            round_rect(cv, x1 + 1, y1 + 1, x2 - 1, y2 - 1, rad, fill="", outline=mix(BG, ACCENT, 0.3), dash=(3, 4))
        d = self.lay_drag
        if d:
            try:
                tx1, ty1, tx2, ty2 = self.lay_slots[d["prov"].index(d["src"])]
                round_rect(cv, tx1 + 1, ty1 + 1, tx2 - 1, ty2 - 1, 7, fill=mix(BG, ACCENT, 0.14), outline=ACCENT,
                           dash=(5, 3), width=2)
            except (ValueError, IndexError):
                pass
        lifted = None
        for w in self.lay_acts:
            r = self.lay_pos.get(w["key"])
            if not r:
                continue
            if d and d["key"] == w["key"]:
                lifted = (r, w)
                continue
            self._lay_cell(cv, r, w, self.lay_num.get(w["key"], 0), False)
        if lifted:
            self._lay_cell(cv, lifted[0], lifted[1], self.lay_num.get(lifted[1]["key"], 0), True)
        if not self.lay_acts:
            mx, my = cv.winfo_width() / 2, cv.winfo_height() / 2
            round_rect(cv, mx - 150, my - 30, mx + 150, my + 30, 16, fill=mix(BG, BG3, 0.8), outline=BORDER)
            cv.create_text(mx, my - 8, text="No Roblox windows found.", fill=FG, font=("Segoe UI Semilight", 12))
            cv.create_text(mx, my + 13, text="Launch an account and its window appears here.", fill=FG_DIM, font=FONT_S)

    # --- actions
    def arrange(self, keep_min=False):
        self.bg(lambda: self.lay_arrange_work(keep_min=keep_min), self.lay_arranged)

    def lay_arrange_work(self, only=None, subset=None, keep_min=False):
        # subset = keys of the windows that really change their cell: only those are touched
        # keep_min = minimized windows are moved in the background and stay minimized
        # only = set of new window handles: with a custom size they go into free grid cells and the other windows
        # are not touched; in fit-to-grid mode the grid depends on the window count, so every window is placed
        with self.lay_lock:
            cfg = dict(self.settings["layout"])
            wins = [w for w in self.lay_gather()[0] if w["pid"] not in self.lay_excl]
            if not wins:
                return 0, ([], set())
            mon = self.lay_cur_mon()
            area = mon["rect"] if cfg["full_monitor"] else mon["work"]
            rects = compute_layout(len(wins), area, cfg)
            targets = list(zip(wins, rects))
            if subset is not None:
                targets = [t for t in targets if t[0]["key"] in subset]
            elif only is not None and cfg["size_mode"] == "custom":
                new = [w for w in wins if w["hwnd"] in only]
                busy = [self.lay_home[w["hwnd"]] if w["iconic"] and w["hwnd"] in self.lay_home else w["rect"]
                        for w in wins if w["hwnd"] not in only and (not w["iconic"] or w["hwnd"] in self.lay_home)]
                targets = list(zip(new, pick_free_cells(area, cfg, busy, len(new))))
            bad, errs = [], set()
            placed = 0
            for w, r in targets:
                placed += 1
                st = self.lay_big.get(w["hwnd"])
                if st:
                    st["rect"] = r        # an F11 window keeps its size; F11 will bring it back to this cell
                    continue
                hidden = w["hwnd"] in self.lay_home and w["iconic"]
                if hidden:
                    self.lay_home[w["hwnd"]] = r      # it comes back into this cell when it is restored
                got, err = place_window(w["hwnd"], r, cfg, self.lay_orig, keep_min or hidden)
                if err:
                    errs.add(err)
                if got:
                    bad.append((r[2], r[3], got[0], got[1]))
            return placed, (bad, errs)

    def lay_arranged(self, res):
        n, (bad, errs) = res
        if not n:
            self.log("No Roblox windows to arrange.")
            return
        self.log("Arranged %d window(s)." % n)
        if 5 in errs:
            self.log("Windows refused to move the windows (access denied). Roblox is probably running as "
                     "administrator: start this app as administrator too.")
        elif errs:
            self.log("Windows reported error code(s) %s while moving windows." % sorted(errs))
        if bad:
            a, b, c, d = bad[0]
            self.log("%d window(s) did not take the requested size (asked %d \u00d7 %d, got %d \u00d7 %d) - "
                     "Roblox is resisting the resize." % (len(bad), a, b, c, d))
        self.lay_refresh()

    def lay_restore_borders(self):
        def work():
            n = 0
            with self.lay_lock:
                for hwnd, st in list(self.lay_orig.items()):
                    if _WU.IsWindow(hwnd):
                        cur = _WU.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
                        mask = WS_CAPTION | WS_THICKFRAME
                        _WU.SetWindowLongW(hwnd, -16, ctypes.c_long((cur & ~mask) | (st & mask)).value)
                        _WU.SetWindowPos(hwnd, None, 0, 0, 0, 0,
                                         SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)
                        n += 1
                self.lay_orig.clear()
            return n

        self.bg(work, lambda n: (self.log("Borders restored on %d window(s)." % n), self.lay_refresh()))

    def lay_measure(self):
        def work():
            wins = [w for w in self.lay_gather()[0] if not w["iconic"]]
            if not wins:
                return None
            hwnd = wins[0]["hwnd"]
            rc = wintypes.RECT()
            _WU.GetWindowRect(hwnd, ctypes.byref(rc))
            w0, h0 = rc.right - rc.left, rc.bottom - rc.top
            fl = SWP_NOZORDER | SWP_NOACTIVATE
            _WU.SetWindowPos(hwnd, None, rc.left, rc.top, 50, 50, fl)      # normal resize -> Roblox clamps it
            r2 = wintypes.RECT()
            _WU.GetWindowRect(hwnd, ctypes.byref(r2))
            res = (r2.right - r2.left, r2.bottom - r2.top)
            _WU.SetWindowPos(hwnd, None, rc.left, rc.top, w0, h0, fl)
            return res

        def done(res):
            self.lay_min = res
            self.log("Roblox minimum window size: %d \u00d7 %d." % res if res else "No visible Roblox window to measure.")
            self.lay_update_note()

        self.bg(work, done)

    # --- focus + hotkeys + auto-capture
    def lay_focus_step(self, d):
        def work():
            wins = self.lay_gather()[0]
            if not wins:
                return
            fg = _WU.GetForegroundWindow()
            idx = next((i for i, w in enumerate(wins) if w["hwnd"] == fg), None)
            nxt = (idx + d) % len(wins) if idx is not None else (0 if d > 0 else len(wins) - 1)
            focus_window(wins[nxt]["hwnd"])

        self.bg(work)

    def lay_hotkeys_apply(self):
        if self.lay_hk:
            self.lay_hk.stop()
            self.lay_hk = None
        if self.lay_kh:
            self.lay_kh.stop()
            self.lay_kh = None
        if not self.settings.get("layout", {}).get("hotkeys"):
            return
        self.lay_hk = HotkeyThread({1: (0x0003, 0x78, self.arrange, "Ctrl+Alt+F9")}, self.log)
        self.lay_hk.start()
        self.lay_kh = RobloxKeyHook(self.lay_f11, self.log)
        self.lay_kh.start()

    def lay_f11(self, hwnd):
        # F11 on a Roblox window cycles: full screen -> a bit smaller (80% of the screen) -> back to its layout cell
        with self.lay_lock:
            for h in [h for h in self.lay_big if not _WU.IsWindow(h)]:
                self.lay_big.pop(h, None)
            cfg = dict(self.settings.get("layout") or {})
            for k, v in LAYOUT_DEFAULTS.items():
                cfg.setdefault(k, v)
            mon = self.lay_cur_mon()
            st = self.lay_big.get(hwnd)
            if st is None:
                rc = wintypes.RECT()
                _WU.GetWindowRect(hwnd, ctypes.byref(rc))
                self.lay_big[hwnd] = {"stage": 1, "rect": (rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)}
                l, t, r, b = mon["rect"]
                place_window(hwnd, (l, t, r - l, b - t), dict(cfg, borderless=True), self.lay_orig)
                self.log("F11: full screen.")
            elif st["stage"] == 1:
                st["stage"] = 2
                l, t, r, b = mon["work"]
                w, h = int((r - l) * 0.8), int((b - t) * 0.8)
                rect = (l + (r - l - w) // 2, t + (b - t - h) // 2, w, h)
                place_window(hwnd, rect, dict(cfg, borderless=False), self.lay_orig)
                self.log("F11: a bit smaller (%d \u00d7 %d)." % (w, h))
            else:
                self.lay_big.pop(hwnd, None)
                place_window(hwnd, st["rect"], cfg, self.lay_orig)
                self.log("F11: back to the layout.")

    def lay_guard_loop(self):
        # puts back windows whose size drifted from their layout cell (Roblox resizes itself on rejoin / game load)
        pending, stuck = {}, {}
        while not self.stopping:
            time.sleep(1)
            try:
                cfg = dict(LAYOUT_DEFAULTS, **(self.settings.get("layout") or {}))
                if not cfg.get("keep_layout") or self.launching or _WU.GetAsyncKeyState(1) < 0:
                    pending.clear()
                    continue
                fixed = 0
                with self.lay_lock:
                    wins = [w for w in self.lay_gather()[0] if w["pid"] not in self.lay_excl]
                    if not wins:
                        continue
                    mon = self.lay_cur_mon()
                    area = mon["rect"] if cfg["full_monitor"] else mon["work"]
                    rects = compute_layout(len(wins), area, cfg)
                    live = {w["hwnd"] for w in wins}
                    for d in (pending, stuck):
                        for h in [h for h in d if h not in live]:
                            d.pop(h, None)
                    off, due = set(), []
                    for w, r in zip(wins, rects):
                        hwnd = w["hwnd"]
                        size = (w["rect"][2], w["rect"][3])
                        if w["iconic"] or hwnd in self.lay_big or (
                                abs(size[0] - r[2]) <= 2 and abs(size[1] - r[3]) <= 2):
                            pending.pop(hwnd, None)
                            stuck.pop(hwnd, None)
                            continue
                        off.add(hwnd)
                        if stuck.get(hwnd) == size:
                            continue
                        if pending.get(hwnd) != size:
                            pending[hwnd] = size      # must stay wrong for two checks in a row
                            continue
                        pending.pop(hwnd, None)
                        due.append((w, r))
                    if due and cfg["size_mode"] == "custom":
                        busy = [self.lay_home[w["hwnd"]] if w["iconic"] and w["hwnd"] in self.lay_home else w["rect"]
                                for w in wins if w["hwnd"] not in off and (not w["iconic"] or w["hwnd"] in self.lay_home)]
                        cells = pick_free_cells(area, cfg, busy, len(due))
                        due = [(w, c) for (w, _r), c in zip(due, cells)]
                    for w, r in due:
                        got, _err = place_window(w["hwnd"], r, cfg, self.lay_orig, False)
                        if got:
                            stuck[w["hwnd"]] = got    # Roblox refuses this size: do not fight it on every check
                        else:
                            stuck.pop(w["hwnd"], None)
                            fixed += 1
                if fixed:
                    self.log("Put %d window(s) back to the layout size." % fixed)
                    self.q.put(self.lay_refresh)
            except Exception:
                pass

    def lay_restore_size(self, hwnd, rect, cfg):
        # Roblox resizes itself some time after it is restored: put the layout size back until it sticks
        got = None
        for delay in (0.0, 0.3, 0.6, 1.0, 1.5, 2.5, 4.0):
            time.sleep(delay)
            if not _WU.IsWindow(hwnd) or _WU.IsIconic(hwnd) or hwnd in self.lay_big:
                return
            with self.lay_lock:
                got, _err = place_window(hwnd, rect, cfg, self.lay_orig, False)
        if got:
            self.log("Roblox keeps resizing a restored window (asked %d x %d, got %d x %d)." % (rect[2], rect[3], got[0], got[1]))

    def lay_hide_loop(self):
        # minimizes Roblox windows that other windows fully cover; a window the user brings back is left alone
        # until it has been visible once (exempt is cleared then), after that it can be minimized again.
        # The cell of a minimized window stays reserved (self.lay_home).
        covered_prev, iconic_prev, exempt = set(), set(), set()
        while not self.stopping:
            time.sleep(1)
            try:
                cfg = dict(LAYOUT_DEFAULTS, **(self.settings.get("layout") or {}))
                if not cfg.get("hide_covered"):
                    covered_prev, exempt = set(), set()
                    continue
                if self.launching or not _WU.GetForegroundWindow():
                    covered_prev = set()
                    continue
                wins = self.lay_gather()[0]
                live = {w["hwnd"] for w in wins}
                if AFK_STATE["busy"] or time.time() - AFK_STATE["done"] < 4:
                    # Anti-AFK brings every window to the front on its own: that is not the user opening them
                    iconic_prev = {w["hwnd"] for w in wins if w["iconic"]}
                    covered_prev = set()
                    continue
                covered_prev &= live
                exempt &= live
                for h in [h for h in self.lay_home if h not in live]:
                    self.lay_home.pop(h, None)
                now_covered, iconic = set(), set()
                for w in wins:
                    hwnd = w["hwnd"]
                    if w["iconic"]:
                        iconic.add(hwnd)
                        continue
                    if hwnd in iconic_prev:
                        exempt.add(hwnd)
                    home = self.lay_home.pop(hwnd, None)
                    if home and hwnd not in self.lay_big:
                        threading.Thread(target=self.lay_restore_size, args=(hwnd, home, cfg), daemon=True).start()
                        continue
                    if w["pid"] in self.lay_excl:
                        continue
                    covered = window_is_covered(hwnd, ignore=live)
                    if hwnd in exempt and not covered:
                        # the window was visible after the user restored it: auto-hide applies to it again
                        exempt.discard(hwnd)
                    if hwnd in exempt or hwnd in self.lay_big:
                        continue
                    if covered:
                        now_covered.add(hwnd)
                rects = {w["hwnd"]: w["rect"] for w in wins}
                for hwnd in now_covered & covered_prev:
                    self.lay_home[hwnd] = rects[hwnd]
                    _WU.ShowWindow(hwnd, 7)   # SW_SHOWMINNOACTIVE
                    if _WU.IsIconic(hwnd):
                        iconic.add(hwnd)
                        self.log("Minimized a covered Roblox window (hwnd %s)." % hwnd)
                    else:
                        self.lay_home.pop(hwnd, None)
                        self.log("Could not minimize a covered Roblox window - run this app as administrator.")
                iconic_prev = iconic
                covered_prev = now_covered - iconic
            except Exception as e:
                self.log("Hide-covered error: %s" % e)
                time.sleep(10)

    def lay_loop(self):
        seen = None
        while not self.stopping:
            time.sleep(1)
            cfg = self.settings.get("layout") or {}
            if not cfg.get("auto_capture"):
                seen = None
                continue
            try:
                cur = frozenset(find_window_map(list_roblox_pids()).values())
                if seen is None:
                    seen = cur
                    continue
                if cur != seen:
                    if cur - seen:
                        time.sleep(max(0, int(cfg.get("wait_ms", 1500))) / 1000.0)
                        fresh = frozenset(find_window_map(list_roblox_pids()).values()) - seen
                        n, _r = self.lay_arrange_work(only=set(fresh))
                        if n:
                            self.log("Auto-arranged %d window(s)." % n)
                    seen = frozenset(find_window_map(list_roblox_pids()).values())
                    self.q.put(self.lay_refresh)
            except Exception:
                pass

    # ----- monitor -----
    def build_monitor_page(self):
        f = self.new_page("monitor", "Monitor",
                          "Every Roblox window this app sees, live - CPU and memory over time, with a preview and quick controls.")
        crow = tk.Frame(f, bg=BG2)
        crow.pack(fill="x", pady=(0, 6))
        mklabel(crow, "Cards per row").pack(side="left")
        self.mon_cols_var = tk.StringVar(value=str(_int(self.settings.get("mon_cols"), 3, 1, 8)))
        mkspin(crow, self.mon_cols_var, 1, 8, self.mon_cols_changed, 4).pack(side="left", padx=8)
        mklabel(crow, "The cards get smaller with the window, so this many always fit.", dim=True,
                font=FONT_S).pack(side="left")
        wrap = tk.Frame(f, bg=BG2)
        wrap.pack(fill="both", expand=True)
        sb = ttk.Scrollbar(wrap, orient="vertical", style="Slim.Vertical.TScrollbar")
        sb.pack(side="right", fill="y", padx=(4, 0))
        self.mon_canvas = tk.Canvas(wrap, bg=BG2, highlightthickness=0, bd=0, yscrollcommand=sb.set, yscrollincrement=40)
        self.mon_canvas.pack(side="left", fill="both", expand=True)
        sb.config(command=self.mon_canvas.yview)
        self.mon_inner = tk.Frame(self.mon_canvas, bg=BG2)
        self.mon_win = self.mon_canvas.create_window((0, 0), window=self.mon_inner, anchor="nw")
        self.mon_inner.bind("<Configure>", lambda _e: self.mon_fix_scroll())
        self.mon_canvas.bind("<Configure>", self.mon_on_cfg)
        self.mon_empty = mklabel(self.mon_inner, "No Roblox windows running. Start some accounts from the Launch tab.", dim=True)
        self.mon_empty.grid(row=0, column=0, sticky="w", pady=8)

    def mon_cols_changed(self):
        self.settings["mon_cols"] = _int(self.mon_cols_var.get(), 3, 1, 8)
        save_settings(self.settings)
        self.mon_last_layout = None
        self.update_monitor()

    def mon_on_cfg(self, e):
        self.mon_canvas.itemconfigure(self.mon_win, width=e.width)
        self.mon_last_layout = None
        self.update_monitor()
        self.mon_fix_scroll()

    def mon_fix_scroll(self):
        ch, ih = self.mon_canvas.winfo_height(), self.mon_inner.winfo_reqheight()
        self.mon_canvas.configure(scrollregion=(0, 0, self.mon_canvas.winfo_width(), max(ch, ih)))
        if ih <= ch:
            self.mon_canvas.yview_moveto(0)

    def pid_uid(self, pid):
        for uid, p in self.procs.items():
            if p.pid == pid:
                return uid
        return None

    def mon_close(self, pid):
        uid = self.pid_uid(pid)
        if uid is not None:
            self.stop_uid(uid)
        else:
            self.log("[PID %d] Roblox closed" % pid)
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=NO_WINDOW)

    def mon_minimize(self, pid):
        hwnd = self.mon_hwnd.get(pid)
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE

    def mon_resize(self, pid):
        # puts this one window to the size from the Layout settings (custom size: into a free cell, other
        # windows stay where they are; fit-to-grid: the grid depends on the window count, so all are re-fitted)
        hwnd = self.mon_hwnd.get(pid)
        if not hwnd:
            self.log("[PID %d] window not found yet." % pid)
            return
        self.bg(lambda: self.lay_arrange_work(only={hwnd}), self.lay_arranged)

    def mon_focus(self, pid):
        hwnd = self.mon_hwnd.get(pid)
        if not hwnd:
            return
        user32 = ctypes.windll.user32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.keybd_event(0x12, 0, 0, 0)  # tap Alt so Windows allows the focus switch
        user32.SetForegroundWindow(hwnd)
        user32.keybd_event(0x12, 0, 2, 0)

    def update_monitor(self):
        if self.current_tab != "monitor" or not hasattr(self, "mon_inner"):
            return
        pids = sorted(self.stats, key=lambda p: (self.mon_start.get(p, 0), p))
        for pid in list(self.mon_cards):
            if pid not in self.stats or not self.mon_cards[pid].winfo_exists():
                card = self.mon_cards.pop(pid)
                if card.winfo_exists():
                    card.destroy()
                self.mon_last_layout = None
        for pid in pids:
            if pid not in self.mon_cards:
                self.mon_cards[pid] = MonCard(self.mon_inner, pid, self)
                self.mon_last_layout = None
        cols = _int(self.mon_cols_var.get(), 3, 1, 8)
        if self.mon_last_layout != (cols, tuple(pids)):
            self.mon_last_layout = (cols, tuple(pids))
            if pids:
                self.mon_empty.grid_remove()
            else:
                self.mon_empty.grid()
            # a fixed number of equal columns: every card fills its column, so they shrink with the window
            for c in range(24):
                self.mon_inner.grid_columnconfigure(c, weight=1 if c < cols else 0, uniform="moncol" if c < cols else "")
            for i, pid in enumerate(pids):
                self.mon_cards[pid].grid(row=i // cols, column=i % cols, padx=5, pady=(0, 10), sticky="new")
        for pid in pids:
            self.mon_cards[pid].refresh()

    # ----- presets -----
    # ----- presets -----
    PRE_OPT_DEFAULTS = {"arrange_after": True, "close_first": False, "rejoin_exact": False}

    def build_presets_page(self):
        f = self.new_scroll_page("presets", "Presets", "Save your whole setup - accounts, games, window layout and "
                                                      "settings - and start it again with one click.")
        po = dict(self.PRE_OPT_DEFAULTS, **(self.settings.get("preset_opts") or {}))
        self.settings["preset_opts"] = po
        self.pre_arrange = tk.BooleanVar(value=bool(po["arrange_after"]))
        self.pre_close = tk.BooleanVar(value=bool(po["close_first"]))
        self.pre_rejoin = tk.BooleanVar(value=bool(po["rejoin_exact"]))
        self.pre_startup = tk.StringVar(value=self.settings.get("startup_preset") or "(none)")
        self.pre_sel_idx = None
        self.pre_cards = []
        if not hasattr(self, "pre_av_cache"):
            self.pre_av_cache, self.pre_img_cache = {}, {}

        self.section(f, "Save what is running now", first=True)
        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w", pady=(0, 2))
        mklabel(row, "Preset name").pack(side="left", padx=(0, 12))
        mkentry(row, self.preset_name, 30).pack(side="left")
        mkbtn(row, "Save as preset", self.save_preset, "accent", padx=18).pack(side="left", padx=10)
        InfoIcon(row, "Saves every account that is running right now (in the order they were started), the game each "
                      "one is in, the window layout (Layout tab) and the launch delay / priority.\n"
                      "If nothing is running, the accounts selected on the left are saved instead.").pack(side="left")
        self.hint(f, "Saves the running accounts, their games, window positions and settings.")

        self.section(f, "Your presets")
        rf = RFrame(f, height=300)
        rf.pack(fill="x")
        rf.pack_propagate(False)
        self.pre_sb = ttk.Scrollbar(rf.inner, orient="vertical", style="Slim.Vertical.TScrollbar")
        self.pre_sb.pack(side="right", fill="y", padx=(4, 0))
        self.pre_canvas = tk.Canvas(rf.inner, bg=rf.fill, highlightthickness=0, bd=0, yscrollcommand=self.pre_sb.set,
                                    yscrollincrement=40)
        self.pre_canvas.pack(side="left", fill="both", expand=True)
        self.pre_sb.config(command=self.pre_canvas.yview)
        self.pre_inner = tk.Frame(self.pre_canvas, bg=rf.fill)
        self.pre_win = self.pre_canvas.create_window((0, 0), window=self.pre_inner, anchor="nw")
        self.pre_inner.bind("<Configure>", lambda _e: self.pre_fix())
        self.pre_canvas.bind("<Configure>", lambda e: (self.pre_canvas.itemconfigure(self.pre_win, width=e.width), self.pre_fix()))
        brow = tk.Frame(f, bg=BG2)
        brow.pack(anchor="w", pady=(8, 0))
        mkbtn(brow, "Run", self.run_preset, "accent", padx=24).pack(side="left")
        mkbtn(brow, "New...", lambda: self.edit_preset(None)).pack(side="left", padx=(8, 0))
        mkbtn(brow, "Edit...", self.edit_selected_preset).pack(side="left", padx=8)
        mkbtn(brow, "Update", self.update_preset).pack(side="left")
        mkbtn(brow, "Details", self.preset_details).pack(side="left", padx=8)
        mkbtn(brow, "Delete", self.delete_preset, "danger").pack(side="left")
        InfoIcon(brow, "Run: starts the saved accounts in the saved order.\nNew: builds a preset from any accounts of the "
                       "account list - they do not have to be running.\nEdit: name, picture and accounts of the preset.\n"
                       "Update: replaces the selected preset with what is running now.\nDetails: shows what is inside.\n"
                       "Delete: removes it.").pack(side="left", padx=8)
        self.hint(f, "Run starts everything exactly like it was saved. Double-click a preset to edit it.")

        self.section(f, "Options")
        self.check_line(f, "Rejoin the exact same servers (Job ID)", self.pre_rejoin, self.on_preset_opts,
                        "On: every account goes back to the exact server it was in when the preset was saved "
                        "(this fails if that server has closed).\nOff: it joins the same game on any server.",
                        "Off = join the same game, on any server (servers close after a while).")

        def startup_combo(r):
            self.pre_startup_cb = mkcombo(r, self.pre_startup, ["(none)"], 28, self.on_startup_change)
            self.pre_startup_cb.pack(side="left")

        self.line(f, "Run at startup", startup_combo,
                  "Pick a preset and it starts by itself a few seconds after Account Manager opens.")
        self.hint(f, "Runs a preset by itself every time Account Manager starts.")
        self.check_line(f, "Arrange the windows after launching", self.pre_arrange, self.on_preset_opts,
                        "When the last account has started, the saved window layout is applied.",
                        "Uses the layout stored in the preset.")
        self.check_line(f, "Close all running Roblox windows first", self.pre_close, self.on_preset_opts,
                        "Before a preset starts, every Roblox client that is running is closed.",
                        "Off: running accounts stay open.")
        self.refresh_presets()

    def on_preset_opts(self):
        self.settings["preset_opts"] = {"arrange_after": bool(self.pre_arrange.get()),
                                        "close_first": bool(self.pre_close.get()),
                                        "rejoin_exact": bool(self.pre_rejoin.get())}
        save_settings(self.settings)

    def on_startup_change(self):
        name = self.pre_startup.get()
        self.settings["startup_preset"] = "" if name == "(none)" else name
        save_settings(self.settings)

    def run_startup_preset(self):
        name = self.settings.get("startup_preset")
        if not name or self.launching:
            return
        for i, p in enumerate(self.settings["presets"]):
            if p["name"] == name:
                self.log("Starting preset '%s' (run at startup)." % name)
                self.start_preset(i, auto=True)
                return
        self.log("Startup preset '%s' no longer exists." % name)

    def pre_fix(self):
        try:
            ch, ih = self.pre_canvas.winfo_height(), self.pre_inner.winfo_reqheight()
            self.pre_canvas.configure(scrollregion=(0, 0, self.pre_canvas.winfo_width(), max(ch, ih)))
            if ih <= ch:
                self.pre_canvas.yview_moveto(0)
        except (AttributeError, tk.TclError):
            pass

    def pre_avatar(self, uid, size):
        raw = self.avatar_pil.get(uid)
        if raw is None or ImageTk is None:
            return None
        key = (uid, size, id(raw))
        img = self.pre_av_cache.get(key)
        if img is None:
            from PIL import ImageDraw
            im = raw.resize((size, size), Image.LANCZOS)
            big = size * 4
            mask = Image.new("L", (big, big), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
            mask = mask.resize((size, size), Image.LANCZOS)
            out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            out.paste(im, (0, 0), mask)
            img = self.pre_av_cache[key] = ImageTk.PhotoImage(out)
        return img

    def pre_thumb(self, fname, size):
        if not fname or Image is None or ImageTk is None:
            return None
        key = (fname, size)
        img = self.pre_img_cache.get(key)
        if img is None:
            try:
                with open(os.path.join(PRESET_IMG_DIR, fname), "rb") as fh:
                    img = ImageTk.PhotoImage(make_round_icon(fh.read(), size, 12))
            except Exception:
                return None
            self.pre_img_cache[key] = img
        return img

    def import_preset_image(self, path):
        im = Image.open(path).convert("RGBA")
        w, h = im.size
        s = min(w, h)
        x, y = (w - s) // 2, (h - s) // 2
        im = im.crop((x, y, x + s, y + s)).resize((256, 256), Image.LANCZOS)
        os.makedirs(PRESET_IMG_DIR, exist_ok=True)
        fname = uuid.uuid4().hex + ".png"
        im.save(os.path.join(PRESET_IMG_DIR, fname))
        return fname

    def drop_preset_image(self, fname):
        if not fname or any(p.get("image") == fname for p in self.settings["presets"]):
            return
        for k in [k for k in self.pre_img_cache if k[0] == fname]:
            del self.pre_img_cache[k]
        try:
            os.remove(os.path.join(PRESET_IMG_DIR, fname))
        except OSError:
            pass

    def pre_redraw_soon(self):
        if getattr(self, "_pre_redraw_job", None):
            return

        def go():
            self._pre_redraw_job = None
            if self.current_tab == "presets":
                self.refresh_presets()
            elif self.current_tab == "layout":
                for row in list(self.lay_rows.values()):
                    row.redraw()
        self._pre_redraw_job = self.root.after(300, go)

    def pre_pick(self, i):
        self.pre_sel_idx = i
        for c in self.pre_cards:
            c.set_sel(c.idx == i)

    def pre_edit_open(self, i):
        self.pre_pick(i)
        self.edit_preset(i)

    def refresh_presets(self):
        try:
            pos = self.pre_canvas.yview()[0]
            for c in self.pre_inner.winfo_children():
                c.destroy()
        except (AttributeError, tk.TclError):
            return
        names = {a["id"]: a["name"] for a in self.accounts}
        presets = self.settings["presets"]
        if self.pre_sel_idx is not None and self.pre_sel_idx >= len(presets):
            self.pre_sel_idx = None
        self.pre_cards = []
        for i, p in enumerate(presets):
            card = PresetCard(self.pre_inner, self, i, p, names, self.pre_pick, self.pre_edit_open)
            card.pack(fill="x", pady=2)
            self.pre_cards.append(card)
        if not presets:
            empty_state(self.pre_inner, "No presets yet", "Use New... to build one from your accounts.").pack(
                fill="x", padx=4, pady=12)
        self.pre_inner.update_idletasks()
        self.pre_fix()
        self.pre_canvas.yview_moveto(pos)
        if hasattr(self, "pre_startup_cb"):
            names_ = [p["name"] for p in presets]
            self.pre_startup_cb.configure(values=["(none)"] + names_)
            if self.pre_startup.get() not in ["(none)"] + names_:
                self.pre_startup.set("(none)")
                self.on_startup_change()

    def preset_sel(self):
        if self.pre_sel_idx is None or self.pre_sel_idx >= len(self.settings["presets"]):
            self.log("Select a preset in the list first.")
            return None
        return self.pre_sel_idx

    def edit_selected_preset(self):
        i = self.preset_sel()
        if i is not None:
            self.edit_preset(i)

    def edit_preset(self, i=None):
        if not self.accounts:
            self.log("Add some accounts first.")
            return
        presets = self.settings["presets"]
        old = presets[i] if i is not None else None
        dlg = tk.Toplevel(self.root, bg=BG2)
        dlg.title("Edit preset" if old else "New preset")
        dlg.transient(self.root)
        dlg.geometry("480x620")
        dlg.minsize(420, 460)
        name_var = tk.StringVar(value=old["name"] if old else "")
        state = {"image": old.get("image") if old else None, "new_image": None}
        old_ids = (old.get("accounts") or []) if old else []
        checked = {a["id"]: tk.BooleanVar(value=(a["id"] in old_ids) if old else (a["id"] in self.sel))
                   for a in self.accounts}

        top = tk.Frame(dlg, bg=BG2)
        top.pack(fill="x", padx=16, pady=(14, 6))
        mklabel(top, "Name").grid(row=0, column=0, sticky="w", padx=(0, 12), pady=4)
        mkentry(top, name_var, 30).grid(row=0, column=1, sticky="w")
        mklabel(top, "Picture").grid(row=1, column=0, sticky="w", padx=(0, 12), pady=4)
        prow = tk.Frame(top, bg=BG2)
        prow.grid(row=1, column=1, sticky="w")
        prev = tk.Label(prow, bg=BG2, fg=FG_DIM, font=FONT_S, width=8, height=3, text="No picture")
        prev.pack(side="left")

        def set_preview():
            img = self.pre_thumb(state["image"], 56)
            if img is not None:
                prev.configure(image=img, text="", width=56, height=56)
                prev.image = img
            else:
                prev.configure(image="", text="No picture", width=8, height=3)
                prev.image = None

        def choose_image():
            if Image is None:
                messagebox.showinfo("Picture", "Pictures need Pillow: pip install pillow", parent=dlg)
                return
            path = filedialog.askopenfilename(parent=dlg, title="Choose a picture", filetypes=[
                ("Images", "*.png *.jpg *.jpeg *.gif *.bmp *.webp"), ("All files", "*.*")])
            if not path:
                return
            try:
                fname = self.import_preset_image(path)
            except Exception as e:
                messagebox.showinfo("Picture", "Could not open this picture: %s" % e, parent=dlg)
                return
            if state["new_image"]:
                try:
                    os.remove(os.path.join(PRESET_IMG_DIR, state["new_image"]))
                except OSError:
                    pass
            state["image"] = state["new_image"] = fname
            set_preview()

        def clear_image():
            state["image"] = None
            set_preview()

        mkbtn(prow, "Choose...", choose_image, padx=10, pady=4).pack(side="left", padx=(10, 6))
        mkbtn(prow, "Remove", clear_image, padx=10, pady=4).pack(side="left")
        set_preview()

        head = tk.Frame(dlg, bg=BG2)
        head.pack(fill="x", padx=16, pady=(10, 4))
        count_lbl = mklabel(head, "", dim=True, font=FONT_S)
        mklabel(head, "Accounts", font=FONT_B, fg=ACCENT_TXT).pack(side="left")
        count_lbl.pack(side="right")

        def upd_count():
            count_lbl.config(text="%d selected" % sum(1 for v in checked.values() if v.get()))

        body = tk.Frame(dlg, bg=BG2)
        body.pack(fill="both", expand=True, padx=16)
        sb = ttk.Scrollbar(body, orient="vertical", style="Slim.Vertical.TScrollbar")
        sb.pack(side="right", fill="y", padx=(4, 0))
        cv = tk.Canvas(body, bg=BG3, highlightthickness=0, bd=0, yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.config(command=cv.yview)
        inner = tk.Frame(cv, bg=BG3)
        win = cv.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: cv.configure(scrollregion=(0, 0, cv.winfo_width(), inner.winfo_reqheight())))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))
        dlg.bind("<MouseWheel>", lambda ev: cv.yview_scroll(-1 if ev.delta > 0 else 1, "units")
                 if inner.winfo_reqheight() > cv.winfo_height() else None)
        for a in self.accounts:
            row = tk.Frame(inner, bg=BG3)
            row.pack(fill="x", padx=6, pady=2)
            img = self.pre_avatar(a["id"], 28)
            av = tk.Label(row, bg=BG3, image=img if img is not None else "", width=28 if img is not None else 4)
            av.image = img
            av.pack(side="left", padx=(2, 6))
            cb = tk.Checkbutton(row, text="%s   @%s" % (a.get("display") or a["name"], a["name"]), variable=checked[a["id"]],
                                command=upd_count, bg=BG3, fg=FG, selectcolor=BG, activebackground=BG3, activeforeground=FG,
                                highlightthickness=0, bd=0, font=FONT, anchor="w")
            cb.pack(side="left", fill="x", expand=True)
            av.bind("<Button-1>", lambda _e, u=a["id"]: (checked[u].set(not checked[u].get()), upd_count()))
        upd_count()

        tools = tk.Frame(dlg, bg=BG2)
        tools.pack(fill="x", padx=16, pady=(8, 0))

        def set_all(v):
            for var in checked.values():
                var.set(v)
            upd_count()

        def from_left():
            for u, var in checked.items():
                var.set(u in self.sel)
            upd_count()

        mkbtn(tools, "All", lambda: set_all(True), padx=10, pady=4).pack(side="left")
        mkbtn(tools, "None", lambda: set_all(False), padx=10, pady=4).pack(side="left", padx=6)
        mkbtn(tools, "Selected on the left", from_left, padx=10, pady=4).pack(side="left")
        mklabel(dlg, "Launch order: the order of the preset, new accounts follow the account list.\n"
                     "A new preset uses the game and layout currently set on the left.",
                dim=True, font=FONT_S, justify="left").pack(anchor="w", padx=16, pady=(8, 0))

        def finish(saved):
            if not saved and state["new_image"]:
                try:
                    os.remove(os.path.join(PRESET_IMG_DIR, state["new_image"]))
                except OSError:
                    pass
            dlg.destroy()

        def save():
            ids_on = {u for u, v in checked.items() if v.get()}
            if not ids_on:
                messagebox.showinfo("Preset", "Tick at least one account.", parent=dlg)
                return
            name = name_var.get().strip() or (old["name"] if old else "Preset %d" % (len(presets) + 1))
            keep = [u for u in old_ids if u in ids_on]
            order = keep + [a["id"] for a in self.accounts if a["id"] in ids_on and a["id"] not in keep]
            clash = [p for p in presets if p["name"] == name and p is not old]
            if clash and not messagebox.askyesno("Preset exists", "A preset called '%s' already exists. Replace it?" % name,
                                                 parent=dlg):
                return
            if old:
                if self.settings.get("startup_preset") == old["name"] and name != old["name"]:
                    self.settings["startup_preset"] = name
                    self.pre_startup.set(name)
                prev_img = old.get("image")
                old["runs"] = {u: r for u, r in (old.get("runs") or {}).items() if u in order}
                old.update(name=name, accounts=order, image=state["image"])
                target = old
            else:
                target = self.build_preset(name, order)
                target["image"] = state["image"]
                prev_img = None
                presets.append(target)
            self.settings["presets"] = [p for p in presets if p is target or p["name"] != name]
            for p in clash:
                self.drop_preset_image(p.get("image"))
            if prev_img and prev_img != state["image"]:
                self.drop_preset_image(prev_img)
            if state["new_image"] and state["new_image"] != state["image"]:
                try:
                    os.remove(os.path.join(PRESET_IMG_DIR, state["new_image"]))
                except OSError:
                    pass
            save_settings(self.settings)
            self.pre_sel_idx = self.settings["presets"].index(target)
            self.refresh_presets()
            self.log("Preset saved: %s (%d account(s))." % (name, len(order)))
            dlg.destroy()

        btns = tk.Frame(dlg, bg=BG2)
        btns.pack(fill="x", padx=16, pady=14)
        mkbtn(btns, "Save", save, "accent", padx=24).pack(side="right")
        mkbtn(btns, "Cancel", lambda: finish(False)).pack(side="right", padx=8)
        dlg.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        try:
            dlg.wait_visibility()
            dlg.grab_set()
        except tk.TclError:
            pass

    def build_preset(self, name, ids=None):
        # snapshot of what is running (or selected) + launch fields + layout + settings
        if ids is None:
            alive = self.alive_procs()
            ids = sorted(alive, key=lambda u: self.started.get(u, 0))
            if not ids:
                ids = [a["id"] for a in self.selected_accounts()]
                if not ids:
                    self.log("Nothing to save: start some accounts or select them on the left first.")
                    return None
                self.log("No accounts are running - saving the %d selected account(s) instead." % len(ids))
        runs = {}
        for uid in ids:
            w = self.wanted.get(uid)
            if not w:
                continue
            params, desc = dict(w[0]), w[1]
            runs[uid] = {"params": params, "desc": desc}
        return {
            "name": name, "saved": time.time(), "accounts": ids, "runs": runs,
            "mode": self.mode.get(), "place": self.place.get(), "job": self.job.get(),
            "private": self.private.get(), "player": self.player.get(),
            "layout": dict(self.settings.get("layout") or {}), "delay": self.get_delay(),
            "priority": self.priority.get(), "auto_prio": bool(self.auto_prio.get()),
        }

    def save_preset(self):
        name = self.preset_name.get().strip() or "Preset %d" % (len(self.settings["presets"]) + 1)
        preset = self.build_preset(name)
        if not preset:
            return
        old = [p for p in self.settings["presets"] if p["name"] == name]
        if old and not messagebox.askyesno("Preset exists", "A preset called '%s' already exists. Replace it?" % name):
            return
        self.settings["presets"] = [p for p in self.settings["presets"] if p["name"] != name] + [preset]
        save_settings(self.settings)
        self.refresh_presets()
        self.log("Preset saved: %s (%d account(s))." % (name, len(preset["accounts"])))

    def update_preset(self):
        i = self.preset_sel()
        if i is None:
            return
        name = self.settings["presets"][i]["name"]
        if not messagebox.askyesno("Update preset", "Replace '%s' with what is running now?" % name):
            return
        preset = self.build_preset(name)
        if preset:
            preset["image"] = self.settings["presets"][i].get("image")
            self.settings["presets"][i] = preset
            save_settings(self.settings)
            self.refresh_presets()
            self.log("Preset updated: %s (%d account(s))." % (name, len(preset["accounts"])))

    def rename_preset(self):
        i = self.preset_sel()
        if i is None:
            return
        p = self.settings["presets"][i]
        new = simpledialog.askstring("Rename preset", "New name:", initialvalue=p["name"], parent=self.root)
        new = (new or "").strip()
        if not new or new == p["name"]:
            return
        if any(q["name"] == new for q in self.settings["presets"]):
            self.log("A preset called '%s' already exists." % new)
            return
        if self.settings.get("startup_preset") == p["name"]:
            self.settings["startup_preset"] = new
            self.pre_startup.set(new)
        p["name"] = new
        save_settings(self.settings)
        self.refresh_presets()

    def delete_preset(self):
        i = self.preset_sel()
        if i is None:
            return
        name = self.settings["presets"][i]["name"]
        if not messagebox.askyesno("Delete preset", "Delete '%s'?" % name):
            return
        img = self.settings["presets"][i].get("image")
        del self.settings["presets"][i]
        self.drop_preset_image(img)
        self.pre_sel_idx = None
        save_settings(self.settings)
        self.refresh_presets()

    def preset_details(self):
        i = self.preset_sel()
        if i is None:
            return
        p = self.settings["presets"][i]
        names = {a["id"]: a["name"] for a in self.accounts}
        ids = p.get("accounts") or []
        lines = ["Saved: %s" % (time.strftime("%Y-%m-%d %H:%M", time.localtime(p["saved"])) if p.get("saved") else "-"),
                 "", "Accounts (%d), in launch order:" % len(ids)]
        for n, u in enumerate(ids, 1):
            run = (p.get("runs") or {}).get(u)
            lines.append("  %d. %s%s" % (n, names.get(u, "(deleted account)"), "  -  " + run["desc"] if run else ""))
        if not ids:
            lines.append("  (none saved - the accounts selected on the left are used)")
        if not p.get("runs"):
            lines += ["", "Game: %s %s" % (p.get("mode", "game"), p.get("place") or p.get("private") or p.get("player") or "")]
        lay = p.get("layout")
        if lay:
            lay = dict(LAYOUT_DEFAULTS, **lay)
            size = "custom %d \u00d7 %d" % (lay["w"], lay["h"]) if lay["size_mode"] == "custom" else "fit to the grid"
            lines += ["", "Layout: monitor %d, %s, %s, gap %d, margin %d" % (
                lay["monitor"] + 1, "%d columns" % lay["cols"] if lay["cols"] else "automatic columns", size,
                lay["gap"], lay["margin"])]
        lines += ["Delay between accounts: %s s" % p.get("delay", "-"),
                  "Priority: %s%s" % (p.get("priority", "-"), "" if p.get("auto_prio") else " (not applied)")]
        messagebox.showinfo("Preset: %s" % p["name"], "\n".join(lines))

    def run_preset(self):
        i = self.preset_sel()
        if i is not None:
            self.start_preset(i)

    def start_preset(self, i, auto=False):
        if self.launching:
            self.log("A launch is already in progress.")
            return
        p = self.settings["presets"][i]
        ids = [u for u in (p.get("accounts") or []) if self.find(u)]
        missing = len(p.get("accounts") or []) - len(ids)
        if missing:
            self.log("%d saved account(s) no longer exist and are skipped." % missing)
        if not p.get("accounts"):
            ids = [a["id"] for a in self.selected_accounts()]
        if not ids:
            self.log("This preset has no accounts to start (select accounts on the left for an old-style preset).")
            return
        if not auto and not self.multi.active and not self.pre_close.get() and not messagebox.askyesno(
                "Multi not active", "Multi is NOT active, new clients will close the old ones. Launch anyway?"):
            return
        # load the saved setup into the app
        self.mode.set(p.get("mode", "game"))
        self.place.set(p.get("place", ""))
        self.job.set(p.get("job", ""))
        self.private.set(p.get("private", ""))
        self.player.set(p.get("player", ""))
        if p.get("delay") is not None:
            self.delay.set(str(p["delay"]))
        if p.get("priority") in PRIORITIES:
            self.priority.set(p["priority"])
            self.auto_prio.set(bool(p.get("auto_prio")))
            self.settings["priority"], self.settings["auto_priority"] = self.priority.get(), bool(self.auto_prio.get())
        if p.get("layout"):
            self.lay_apply_cfg(p["layout"])
        save_settings(self.settings)
        self.sel = set(ids)
        self.after_select()
        prio = self.priority.get() if self.auto_prio.get() else None
        if self.pre_close.get():
            kill_roblox()
            self.wanted.clear()
            self.procs.clear()
            self.refresh_list()
        self.launching = True
        self.log("Running preset '%s' (%d account(s))..." % (p["name"], len(ids)))
        threading.Thread(target=self.preset_worker, args=(p, ids, self.get_delay(), prio, self.pre_close.get(),
                                                          self.pre_arrange.get(), self.pre_rejoin.get()),
                         daemon=True).start()

    def preset_worker(self, p, ids, delay, prio, closed, arrange_after, rejoin):
        gen = self.launch_gen
        names = {a["id"]: a["name"] for a in self.accounts}
        fields = (p.get("mode", "game"), p.get("place", ""), p.get("job", ""), p.get("private", ""), p.get("player", ""))
        runs = p.get("runs") or {}
        if not rejoin and fields[0] == "server":
            fields = ("game",) + fields[1:]     # a saved server id is only used with 'Rejoin the exact same servers'
        try:
            if closed:
                time.sleep(2)
                self.q.put(self.restart_multi)
                time.sleep(1.5)
            try:
                apply_roblox_settings(self.settings.get("perf"))
            except Exception:
                pass
            base = None
            for n, uid in enumerate(ids):
                if self.launch_gen != gen:
                    self.log("Launch cancelled.")
                    return
                run = runs.get(uid)
                if run:
                    params, desc = run["params"], run["desc"]
                    if params.get("request") == "RequestGameJob" and not rejoin:
                        params = {"request": "RequestGame", "placeId": params.get("placeId")}
                        desc = "place %s" % params["placeId"]
                else:
                    if base is None:
                        base = resolve_launch(*fields)
                    params, desc = base[0], base[1]
                self.launch_one(uid, params, desc, prio, names.get(uid, uid), manual=True, gen=gen)
                if n < len(ids) - 1 and not self.launch_wait(delay, gen):
                    self.log("Launch cancelled.")
                    return
            if arrange_after and p.get("layout"):
                time.sleep(max(2.0, int(self.settings["layout"].get("wait_ms", 1500)) / 1000.0))
                cnt, _r = self.lay_arrange_work()
                self.log("Preset layout applied to %d window(s)." % cnt)
                self.q.put(self.lay_refresh)
        except Exception as e:
            self.log("ERROR: %s" % e)
        finally:
            self.log("Preset finished.")
            self.launching = False

    # ----- perf -----
    def new_scroll_page(self, key, title, subtitle=""):
        page = tk.Frame(self.page_area, bg=BG2)
        self.pages[key] = page
        outer = tk.Frame(page, bg=BG2)
        outer.pack(fill="both", expand=True, padx=8, pady=4)
        mklabel(outer, title, font=FONT_H).pack(anchor="w")
        accent_line(outer).pack(anchor="w", pady=(3, 4))
        if subtitle:
            mklabel(outer, subtitle, dim=True).pack(anchor="w", pady=(2, 8))
        body = tk.Frame(outer, bg=BG2)
        body.pack(fill="both", expand=True)
        sb = ttk.Scrollbar(body, orient="vertical", style="Slim.Vertical.TScrollbar")
        sb.pack(side="right", fill="y", padx=(4, 0))
        cv = tk.Canvas(body, bg=BG2, highlightthickness=0, bd=0, yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.config(command=cv.yview)
        inner = tk.Frame(cv, bg=BG2)
        win = cv.create_window((0, 0), window=inner, anchor="nw")

        def fix(_e=None):
            ch, ih = cv.winfo_height(), inner.winfo_reqheight()
            cv.configure(scrollregion=(0, 0, cv.winfo_width(), max(ch, ih)))
            if ih <= ch:
                cv.yview_moveto(0)

        inner.bind("<Configure>", fix)
        cv.bind("<Configure>", lambda e: (cv.itemconfigure(win, width=e.width), fix()))
        self.scroll_areas.append((cv, inner))
        return inner

    @staticmethod
    def section(parent, text, first=False):
        head = tk.Frame(parent, bg=BG2)
        head.pack(anchor="w", fill="x", pady=(2 if first else 20, 8))
        tk.Frame(head, bg=ACCENT, width=6, height=6).pack(side="left", padx=(2, 8), pady=(2, 0))
        mklabel(head, text, font=("Segoe UI Semibold", 10), fg=FG).pack(side="left")
        tk.Frame(head, bg=BORDER, height=1).pack(side="left", fill="x", expand=True, padx=(12, 6), pady=(4, 0))

    @staticmethod
    def hint(parent, text):
        mklabel(parent, text, dim=True, font=FONT_S).pack(anchor="w", padx=(3, 0), pady=(2, 10))

    def line(self, parent, label, build, tip):
        # one row: label  <widget>  (i)
        row = tk.Frame(parent, bg=BG2)
        row.pack(anchor="w", pady=(2, 0))
        mklabel(row, label).pack(side="left", padx=(0, 12))
        build(row)
        InfoIcon(row, tip).pack(side="left", padx=8)
        return row

    def check_line(self, parent, text, var, cmd, tip, hint):
        row = tk.Frame(parent, bg=BG2)
        row.pack(anchor="w", pady=(2, 0))
        cb = mkcheck(row, text, var, cmd)
        cb.pack(side="left")
        InfoIcon(row, tip).pack(side="left", padx=8)
        self.hint(parent, hint)
        return cb

    def build_perf_page(self):
        f = self.new_scroll_page("perf", "Performance",
                                 "Keep many Roblox clients light: memory, frame rate, graphics and priority.")
        pc = dict(PERF_DEFAULTS, **(self.settings.get("perf") or {}))
        if pc.get("aa") == "Off":
            pc["aa"] = "1x"
        self.settings["perf"] = pc
        self.mem_auto = tk.BooleanVar(value=bool(pc["mem_auto"]))
        self.mem_pct = tk.StringVar(value=str(pc["mem_pct"]))
        self.mem_every = tk.StringVar(value=str(pc["mem_every"]))
        self.mem_trim = tk.BooleanVar(value=bool(pc["mem_trim"]))
        self.mem_cache = tk.BooleanVar(value=bool(pc["mem_cache"]))
        self.mem_modified = tk.BooleanVar(value=bool(pc["mem_modified"]))
        self.fps_var = tk.StringVar(value=str(pc["fps"]))
        self.g_mute = tk.BooleanVar(value=bool(pc["mute"]))
        self.g_preset = tk.StringVar(value=pc["preset"])
        self.g_gq = tk.StringVar(value=pc["gq"])
        self.g_tex = tk.StringVar(value=pc["tex"])
        self.g_aa = tk.StringVar(value=pc["aa"])
        self.g_grass = tk.BooleanVar(value=bool(pc["grass"]))
        self.g_union = tk.BooleanVar(value=bool(pc["union"]))
        self.g_light = tk.BooleanVar(value=bool(pc["light"]))
        self.g_sky = tk.BooleanVar(value=bool(pc["sky"]))
        self.g_api = tk.StringVar(value=pc["api"])
        self.g_frm_on = tk.BooleanVar(value=bool(pc["frm_on"]))
        self.g_dpi = tk.BooleanVar(value=bool(pc["dpi"]))
        self.g_frm = tk.StringVar(value=str(pc["frm"]))
        self.g_mesh_on = tk.BooleanVar(value=bool(pc["mesh_on"]))
        self.g_mesh = tk.StringVar(value=str(pc["mesh"]))
        self.mem_status = tk.StringVar(value="")
        self.thr_on = tk.BooleanVar(value=bool(pc["thr_on"]))
        self.thr_cpu = tk.StringVar(value=str(pc["thr_cpu"]))
        self.eff_on = tk.BooleanVar(value=bool(pc["eff_on"]))

        # ---- efficiency mode
        self.section(f, "Efficiency mode", first=True)
        self.check_line(f, "Efficiency mode for all Roblox clients (like in Task Manager)", self.eff_on,
                        self.on_eff_change,
                        "The same as Efficiency mode in the Windows 11 Task Manager: the client runs on efficient "
                        "cores at a low clock speed, with low CPU priority and low memory priority.\n"
                        "Works on Windows 10 (1709+) and 11.",
                        "Covers every Roblox client, also ones started later. Turn it off and they get normal settings back.")
        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w", pady=(2, 0))
        mkbtn(row, "Check clients", self.check_clients).pack(side="left")
        InfoIcon(row, "Writes into the activity log what priority every running Roblox client has now and whether "
                      "Windows lets this app change it.").pack(side="left", padx=8)
        self.hint(f, "Shows the real state of every running client in the activity log.")

        # ---- memory
        self.section(f, "Memory (RAM)")
        self.ram_lbl = mklabel(f, "", font=FONT_B)
        self.ram_lbl.pack(anchor="w", pady=(0, 6))
        self.ram_bar = MeterBar(f)
        self.ram_bar.pack(fill="x", pady=(0, 12))
        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w")
        mkbtn(row, "Clean memory now", self.clean_now, "accent", padx=20, pady=8).pack(side="left")
        InfoIcon(row, "Asks Windows to give back memory that programs are not really using.\n"
                      "Roblox clients and everything else keep running.").pack(side="left", padx=10)
        self.hint(f, "Frees RAM right away (asks for administrator permission once).")

        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w")
        mkcheck(row, "Clean automatically when RAM use goes over", self.mem_auto, self.on_mem_change).pack(side="left")
        mkspin(row, self.mem_pct, 30, 99, self.on_mem_change, 4).pack(side="left", padx=(10, 4))
        mklabel(row, "%", dim=True).pack(side="left")
        InfoIcon(row, "When used RAM goes over this percentage the memory is cleaned automatically.").pack(side="left", padx=10)
        self.hint(f, "Checks every second; cleans at most once a minute.")

        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w")
        mklabel(row, "Also every (minutes)").pack(side="left", padx=(0, 12))
        mkspin(row, self.mem_every, 0, 1440, self.on_mem_change, 5).pack(side="left")
        InfoIcon(row, "Cleans on a timer even if RAM is not full. 0 = no timer.").pack(side="left", padx=10)
        self.hint(f, "Optional extra clean on a timer (0 = off).")
        mklabel(f, "", textvariable=self.mem_status, dim=True, font=FONT_S).pack(anchor="w", padx=(3, 0), pady=(0, 12))

        self.check_line(f, "Trim running programs (working sets)", self.mem_trim, self.on_mem_change,
                        "Every program is asked to give back memory it is not using right now.\nIt takes it again if needed.",
                        "The biggest effect: programs give back memory they are not using.")
        self.check_line(f, "Empty the system file cache", self.mem_cache, self.on_mem_change,
                        "Clears the file cache and the standby list.\nNeeds administrator permission.",
                        "Frees memory Windows keeps for recently used files.")
        self.check_line(f, "Flush modified pages", self.mem_modified, self.on_mem_change,
                        "Writes memory that waits to be saved to disk and frees it.\nNeeds administrator permission.",
                        "Writes changed memory to disk so it can be reused.")

        # ---- priority
        self.section(f, "CPU priority")
        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w", pady=(0, 4))
        mklabel(row, "Process priority").pack(side="left", padx=(0, 12))
        ttk.Combobox(row, textvariable=self.priority, state="readonly", width=14, values=list(PRIORITIES)).pack(side="left")
        InfoIcon(row, "Lower priority = your PC stays responsive while many clients run.").pack(side="left", padx=8)
        mkbtn(row, "Apply to running clients", self.apply_priority, "accent").pack(side="left", padx=(4, 0))
        mkcheck(f, "Apply automatically after launch", self.auto_prio, self.save_perf).pack(anchor="w", pady=(4, 0))
        self.hint(f, "Minimized Roblox windows usually render even less.")

        # ---- low-load mode
        self.section(f, "Low-load mode (AFK farming)")
        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w", pady=(0, 4))
        mkbtn(row, "Minimal load: apply everything", self.minimal_load, "accent", padx=20, pady=8).pack(side="left")
        InfoIcon(row, "FPS cap 10, lowest graphics and the low-load mode below with a 15% CPU cap.\n"
                      "Best for clients that only stand in a game.").pack(side="left", padx=10)
        self.check_line(f, "Keep all Roblox clients light (works for clients started by anyone)", self.thr_on,
                        self.on_thr_change,
                        "Adds one shared CPU limit on top of Efficiency mode (which it also turns on for every client).",
                        "Checked every second, so clients started later are covered too.")
        self.line(f, "Max CPU for ALL clients together (%)",
                  lambda r: mkspin(r, self.thr_cpu, 5, 100, self.on_thr_change, 5).pack(side="left"),
                  "A hard limit shared by all clients, as a share of your whole CPU. 100 = no limit.\n"
                  "Lower = quieter PC, but the games run at a lower frame rate.")
        self.hint(f, "Hard limit for all clients together (100 = off).")

        # ---- graphics
        self.section(f, "Roblox graphics")
        self.line(f, "Preset", lambda r: mkcombo(r, self.g_preset, [P_DEFAULT, P_LIGHT, P_LOW, P_LOWEST, P_CUSTOM],
                                                 44, self.on_preset).pack(side="left"),
                  "Fills in all the settings below with one click. Changing any of them switches to Custom.")
        self.hint(f, "Quick settings that fill in everything below.")
        self.line(f, "FPS limit", lambda r: mkspin(r, self.fps_var, 0, 1000, self.on_gfx_custom, 5).pack(side="left"),
                  "Every Roblox window is limited to this many frames per second. Lower = less CPU and GPU.\n"
                  "10-30 is plenty for AFK.")
        self.hint(f, "0 = off. Applies to clients started after the change - restart running ones.")
        self.check_line(f, "Start without sound", self.g_mute, self.on_gfx_custom,
                        "Sets the Roblox master volume to 0 for clients started from now on. Turning it off puts the "
                        "old volume back.", "Silent clients. Restart running ones to apply.")
        self.line(f, "Graphics quality", lambda r: mkcombo(r, self.g_gq, GQ_OPTS, 22, self.on_gfx_custom).pack(side="left"),
                  "Roblox quality level 1-10.")
        self.hint(f, "Lower = less GPU and CPU work.")
        self.line(f, "Texture quality", lambda r: mkcombo(r, self.g_tex, TEX_OPTS, 22, self.on_gfx_custom).pack(side="left"),
                  "Resolution of textures.")
        self.hint(f, "Lower = less video memory and RAM.")
        self.line(f, "Anti-aliasing", lambda r: mkcombo(r, self.g_aa, AA_OPTS, 22, self.on_gfx_custom).pack(side="left"),
                  "Smooths jagged edges at the cost of GPU power.")
        self.hint(f, "Smooths jagged edges; 1x (off) is cheaper.")
        self.check_line(f, "Mesh detail", self.g_mesh_on, self.on_gfx_custom,
                        "Limits how detailed far-away meshes are. Lower levels can make meshes disappear.",
                        "Lower detail = less GPU work; very low can hide meshes.")
        self.line(f, "Mesh level (1 lowest - 5 highest)",
                  lambda r: mkspin(r, self.g_mesh, 1, 5, self.on_gfx_custom, 5).pack(side="left"),
                  "5 = Roblox default (nothing is changed). Used only when Mesh detail is on.")
        self.check_line(f, "FRM quality override", self.g_frm_on, self.on_gfx_custom,
                        "Forces the quality level Roblox's render manager (FRM) uses.",
                        "Overrides the automatic quality level.")
        self.line(f, "FRM level (1 lowest - 21 highest)",
                  lambda r: mkspin(r, self.g_frm, 1, 21, self.on_gfx_custom, 5).pack(side="left"),
                  "Used only when FRM quality override is on.")
        self.check_line(f, "Remove grass", self.g_grass, self.on_gfx_custom,
                        "Grass is not drawn.", "No grass in games that have it.")
        self.check_line(f, "Lowest detail for distant union parts", self.g_union, self.on_gfx_custom,
                        "Union (CSG) parts far away use their simplest shape.",
                        "Distant union (CSG) parts use their cheapest model.")
        self.check_line(f, "Plain grey sky", self.g_sky, self.on_gfx_custom,
                        "Replaces the sky with a flat grey one.", "Plain sky instead of the default one (tiny effect).")
        self.check_line(f, "Preserve rendering quality with display scaling", self.g_dpi, self.on_gfx_custom,
                        "Stops Roblox from lowering render quality when Windows display scaling is above 100%.",
                        "Sharper picture on scaled displays; costs a little GPU.")
        self.line(f, "Graphics API", lambda r: mkcombo(r, self.g_api, API_OPTS, 22, self.on_gfx_custom).pack(side="left"),
                  "Which rendering back-end Roblox uses.")
        self.hint(f, "Can change CPU use; may crash on some PCs.")
        self.section(f, "Custom FastFlags")
        mklabel(f, "Your own FastFlags as JSON: type or paste them here. They are saved as soon as the JSON is valid and "
                   "written to Roblox at every launch. Roblox ignores flags that are not on its allowlist.",
                dim=True, font=FONT_S, wraplength=640, justify="left").pack(anchor="w", pady=(0, 6))
        tf = tk.Frame(f, bg=BG2)
        tf.pack(anchor="w", fill="x")
        self.flags_box = tk.Text(tf, bg=BG3, fg=FG, insertbackground=FG, relief="flat", font=MONO, height=12, width=78,
                                 undo=True, wrap="none", highlightthickness=1, highlightbackground=BORDER,
                                 highlightcolor=ACCENT, padx=8, pady=6)
        fsb = ttk.Scrollbar(tf, orient="vertical", command=self.flags_box.yview, style="Slim.Vertical.TScrollbar")
        self.flags_box.configure(yscrollcommand=fsb.set)
        self.flags_box.pack(side="left", fill="x", expand=True)
        fsb.pack(side="left", fill="y", padx=(4, 0))
        self._flags_job, self._flags_loading = None, False
        self.flags_status = mklabel(f, "", dim=True, font=FONT_S)
        self.flags_status.pack(anchor="w", pady=(4, 4))
        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w", pady=(0, 4))
        mkbtn(row, "Browse Roblox flags", self.flags_browse, "accent", padx=16).pack(side="left", padx=(0, 6))
        mkbtn(row, "Import JSON", self.flags_import).pack(side="left", padx=6)
        mkbtn(row, "Export JSON", self.flags_export).pack(side="left", padx=6)
        InfoIcon(row, "Browse lists the flags Roblox currently sets; pick one and it is added to the box. "
                      "A flag with a ? in the list is not on the allowlist I know, so Roblox may ignore it.").pack(side="left", padx=8)
        self.flags_load_text()
        self.flags_box.bind("<<Modified>>", self.flags_modified)
        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w", pady=(4, 0))
        mkbtn(row, "Restore Roblox defaults", self.restore_gfx, "danger", padx=40, pady=8).pack(side="left")
        InfoIcon(row, "Removes everything this app wrote to Roblox's settings.").pack(side="left", padx=10)
        self.hint(f, "Go back to Roblox's own settings.")
        mklabel(f, "Graphics and FPS settings apply to clients you start after changing them. "
                   "Roblox may ignore some settings after its updates.", dim=True, font=FONT_S,
                wraplength=640, justify="left").pack(anchor="w", pady=(0, 24))
        self.on_mem_change()

    # ---- memory logic
    @staticmethod
    def _int(var, default, lo, hi):
        try:
            return max(lo, min(hi, int(float(var.get()))))
        except (ValueError, tk.TclError):
            return default

    def on_mem_change(self, *_a):
        cfg = {
            "auto": bool(self.mem_auto.get()), "pct": self._int(self.mem_pct, 80, 30, 99),
            "every": self._int(self.mem_every, 0, 0, 1440), "trim": bool(self.mem_trim.get()),
            "cache": bool(self.mem_cache.get()), "modified": bool(self.mem_modified.get()),
        }
        if cfg != self.mem_cfg:
            self.mem_cfg = cfg
            self.mem_timer_start = time.time()
            pc = self.settings["perf"]
            pc.update(mem_auto=cfg["auto"], mem_pct=cfg["pct"], mem_every=cfg["every"], mem_trim=cfg["trim"],
                      mem_cache=cfg["cache"], mem_modified=cfg["modified"])
            save_settings(self.settings)
        if cfg["auto"] or cfg["every"] > 0:
            self.prewarm_helper()
        self.set_mem_status()

    def set_mem_status(self):
        c = self.mem_cfg
        parts = []
        if c["auto"]:
            parts.append("Auto-clean is on (above %d%%)." % c["pct"])
        elif c["every"] > 0:
            parts.append("Auto-clean by RAM is off.")
        else:
            parts.append("Auto-clean is off.")
        if c["every"] > 0:
            parts.append("Timer: every %d min." % c["every"])
        if self.last_clean:
            t, freed = self.last_clean
            parts.append("Last clean %s, freed %s." % (time.strftime("%H:%M:%S", time.localtime(t)),
                                                       comma("%.2f GB" % (freed / 1024.0)) if freed >= 1024
                                                       else "%d MB" % freed))
        self.mem_status.set("  ".join(parts))

    def update_ram_label(self):
        if not hasattr(self, "ram_lbl") or self.current_tab != "perf":
            return
        pct, used, total, _free = ram_info()
        rb = sum(m for _c, m in self.stats.values()) / 1024.0
        self.ram_lbl.config(text=comma("RAM in use right now: %d%%  (%.2f GB of %.2f GB)  -  Roblox: %.2f GB"
                                       % (pct, used, total, rb)))
        try:
            self.ram_bar.set(pct / 100.0, rb / total if total else 0.0)
        except (AttributeError, tk.TclError):
            pass

    def clean_now(self):
        if self.cleaning:
            return
        self.log("Cleaning memory...")
        threading.Thread(target=self.run_clean, args=(dict(self.mem_cfg), False), daemon=True).start()

    def helper_request(self, req, timeout=40):
        port, token = self.helper
        sk = socket.create_connection(("127.0.0.1", port), timeout=3)
        try:
            sk.settimeout(timeout)
            sk.sendall((json.dumps(dict(req, token=token)) + "\n").encode())
            data = b""
            while not data.endswith(b"\n"):
                chunk = sk.recv(4096)
                if not chunk:
                    break
                data += chunk
            return json.loads(data.decode() or "{}")
        finally:
            sk.close()

    def ensure_helper(self):
        with _HELPER_LOCK:
            return self._ensure_helper()

    def prewarm_helper(self):
        # asks for administrator permission now (while the user is at the PC) instead of during an AFK auto-clean
        if getattr(self, "_helper_pending", False) or self.helper or self.helper_denied or is_admin():
            return
        self._helper_pending = True

        def work():
            try:
                self.ensure_helper()
            finally:
                self._helper_pending = False

        self.bg(work)

    def _ensure_helper(self):
        # The administrator helper is started once (one UAC prompt) and then reused
        if self.helper:
            try:
                self.helper_request({"cmd": "ping"}, 5)
                return True
            except Exception:
                self.helper = None
        if self.helper_denied:
            return False
        tmp = socket.socket()
        tmp.bind(("127.0.0.1", 0))
        port = tmp.getsockname()[1]
        tmp.close()
        token = uuid.uuid4().hex
        exe = sys.executable
        if getattr(sys, "frozen", False):
            params = "--cleaner %d %s %d" % (port, token, os.getpid())
        else:
            w = os.path.join(os.path.dirname(exe), "pythonw.exe")
            if os.path.isfile(w):
                exe = w
            params = '"%s" --cleaner %d %s %d' % (os.path.abspath(__file__), port, token, os.getpid())
        sh = ctypes.windll.shell32
        sh.ShellExecuteW.restype = ctypes.c_void_p
        r = sh.ShellExecuteW(None, "runas", exe, params, None, 0)
        if (r or 0) <= 32:
            self.helper_denied = True
            self.log("Administrator permission was not granted - only a partial clean is possible.")
            return False
        self.helper = (port, token)
        for _ in range(100):
            try:
                self.helper_request({"cmd": "ping"}, 5)
                return True
            except Exception:
                time.sleep(0.3)
        self.helper = None
        return False

    def run_clean(self, cfg, auto):
        if self.cleaning:
            return
        self.cleaning = True
        try:
            before = ram_info()[3]
            errs, detail = None, ""
            if is_admin():
                errs = clean_memory(cfg["trim"], cfg["cache"], cfg["modified"])
                detail = clean_memory.detail
            elif self.ensure_helper():
                try:
                    res = self.helper_request({"cmd": "clean", "trim": cfg["trim"], "cache": cfg["cache"],
                                               "modified": cfg["modified"]}, 60)
                    errs, detail = res.get("errors", []), res.get("detail", "")
                except Exception:
                    self.helper = None
            if errs is None:
                errs = clean_memory(cfg["trim"], False, False)
                detail = clean_memory.detail
                errs.append("no administrator rights, only programs of this user were trimmed")
            if detail and not auto:
                self.log("Memory clean steps: " + detail)
            time.sleep(1.0)
            freed = max(0, ram_info()[3] - before) / 1048576.0
            self.log("%s memory clean done, freed %d MB.%s" % ("Auto" if auto else "Manual", freed,
                                                              ("  Note: " + "; ".join(errs)) if errs else ""))
            self.q.put(lambda t=time.time(), fr=freed: self.set_last_clean(t, fr))
        except Exception as e:
            self.log("Memory clean failed: %s" % e)
        finally:
            self.cleaning = False

    def set_last_clean(self, t, freed):
        self.last_clean = (t, freed)
        self.set_mem_status()

    def mem_loop(self):
        last_auto = 0.0
        self.mem_timer_start = time.time()
        while not self.stopping:
            time.sleep(1)
            try:
                c = self.mem_cfg
                if not c or self.cleaning:
                    continue
                now = time.time()
                if c["auto"] and now - last_auto >= 60 and ram_info()[0] >= c["pct"]:
                    last_auto = now
                    self.run_clean(dict(c), True)
                elif c["every"] > 0 and now - self.mem_timer_start >= c["every"] * 60:
                    self.mem_timer_start = now
                    self.run_clean(dict(c), True)
            except Exception:
                pass

    # ---- graphics logic
    def on_preset(self):
        pr = GFX_PRESETS.get(self.g_preset.get())
        if pr:
            self.g_gq.set(pr["gq"])
            self.g_tex.set(pr["tex"])
            self.g_aa.set(pr["aa"])
            self.g_grass.set(pr["grass"])
            self.g_union.set(pr["union"])
            self.g_light.set(pr["light"])
            self.g_sky.set(pr["sky"])
            self.g_api.set(pr["api"])
            self.g_frm_on.set(False)
            self.g_mesh_on.set(False)
            self.g_dpi.set(False)
        self.schedule_gfx()

    def on_gfx_custom(self):
        self.g_preset.set(P_CUSTOM)
        self.schedule_gfx()

    def schedule_gfx(self):
        if self._gfx_job:
            self.root.after_cancel(self._gfx_job)
        self._gfx_job = self.root.after(600, self.apply_gfx_now)

    def gfx_cfg(self):
        return {
            "fps": self._int(self.fps_var, 0, 0, 1000), "mute": bool(self.g_mute.get()), "preset": self.g_preset.get(), "gq": self.g_gq.get(),
            "tex": self.g_tex.get(), "aa": self.g_aa.get(), "grass": bool(self.g_grass.get()),
            "union": bool(self.g_union.get()), "light": bool(self.g_light.get()), "sky": bool(self.g_sky.get()),
            "api": self.g_api.get(),
            "frm_on": bool(self.g_frm_on.get()), "frm": self._int(self.g_frm, 1, 1, 21),
            "mesh_on": bool(self.g_mesh_on.get()), "mesh": self._int(self.g_mesh, 5, 1, 5), "dpi": bool(self.g_dpi.get()),
        }

    def apply_gfx_now(self):
        self._gfx_job = None
        self.settings["perf"].update(self.gfx_cfg())
        save_settings(self.settings)
        cfg = dict(self.settings["perf"])
        cur_keys = sorted((self.settings["perf"].get("custom_flags") or {}).keys())

        def done(n):
            self.settings["perf"]["custom_written"] = cur_keys
            save_settings(self.settings)
            self.log("Roblox settings saved for %d install(s). They apply to clients started from now on." % n)
        self.bg(lambda: apply_roblox_settings(cfg), done)

    # ---- custom FastFlags (a JSON text box in the Preferences tab)
    @staticmethod
    def parse_flag_value(text):
        t = str(text).strip()
        if t.lower() == "true":
            return True
        if t.lower() == "false":
            return False
        try:
            return int(t)
        except ValueError:
            return t

    @staticmethod
    def flag_text(v):
        return ("True" if v else "False") if isinstance(v, bool) else str(v)

    def flag_store(self):
        pc = self.settings.setdefault("perf", {})
        if not isinstance(pc.get("custom_flags"), dict):
            pc["custom_flags"] = {}
        return pc["custom_flags"]

    def flags_clean(self, data):
        # {name: value} from the user -> (valid flags, number of skipped entries)
        out, bad = {}, 0
        for k, v in data.items():
            k = str(k).strip()
            if not re.fullmatch(r"[A-Za-z0-9_]+", k) or isinstance(v, (dict, list)) or v is None:
                bad += 1
                continue
            if isinstance(v, float):
                v = str(v)
            if isinstance(v, str):
                v = self.parse_flag_value(v)
            out[k] = v
        return out, bad

    def flags_json(self, items=None):
        items = self.flag_store() if items is None else items
        return json.dumps({k: self.flag_text(v) for k, v in sorted(items.items())}, indent=4) if items else ""

    def flags_load_text(self):
        # shows the saved flags in the box
        self._flags_loading = True
        try:
            self.flags_box.delete("1.0", "end")
            self.flags_box.insert("1.0", self.flags_json())
            self.flags_box.edit_modified(False)
        finally:
            self._flags_loading = False
        n = len(self.flag_store())
        self.flags_status.config(text="%d flag(s) saved." % n if n else "No custom flags yet.", fg=FG_DIM)

    def flags_modified(self, _e=None):
        if self._flags_loading or not self.flags_box.edit_modified():
            return
        self.flags_box.edit_modified(False)
        if self._flags_job:
            self.root.after_cancel(self._flags_job)
        self._flags_job = self.root.after(700, self.flags_text_apply)

    def flags_parse_text(self):
        txt = self.flags_box.get("1.0", "end").strip()
        if not txt:
            return {}, None
        try:
            data = json.loads(txt)
        except ValueError as e:
            return None, str(e)
        if not isinstance(data, dict):
            return None, 'it must be an object like {"Name": "Value"}'
        return data, None

    def flags_text_apply(self):
        self._flags_job = None
        data, err = self.flags_parse_text()
        if err:
            self.flags_status.config(text="Invalid JSON, not saved yet: %s" % err, fg=RED)
            return
        clean, bad = self.flags_clean(data)
        store = self.flag_store()
        store.clear()
        store.update(clean)
        save_settings(self.settings)
        self.schedule_gfx()
        self.flags_status.config(text="%d flag(s) saved.%s" % (len(clean), ("  %d skipped (bad name or value)." % bad) if bad else ""),
                                 fg=GREEN)

    def flags_add(self, items):
        # adds flags to the box text (merging with what is typed there); returns how many were added
        if self._flags_job:
            self.root.after_cancel(self._flags_job)
            self._flags_job = None
        data, err = self.flags_parse_text()
        if err:
            messagebox.showwarning("Custom FastFlags", "Fix the JSON in the box first: %s" % err)
            return 0
        cur, _bad = self.flags_clean(data)
        new, bad = self.flags_clean(items)
        cur.update(new)
        store = self.flag_store()
        store.clear()
        store.update(cur)
        save_settings(self.settings)
        self.schedule_gfx()
        self.flags_load_text()
        return len(new)

    def flags_import(self):
        d = tk.Toplevel(self.root, bg=BG2)
        d.title("Import JSON")
        d.geometry("520x360")
        d.transient(self.root)
        d.grab_set()
        box = tk.Text(d, bg=BG3, fg=FG, insertbackground=FG, relief="flat", font=MONO, height=12,
                      highlightthickness=1, highlightbackground=BORDER)
        box.pack(fill="both", expand=True, padx=14, pady=(14, 6))
        box.insert("1.0", '{\n    "FFlagDebugSkyGray": "True"\n}')

        def from_file():
            p = filedialog.askopenfilename(parent=d, filetypes=[("JSON", "*.json"), ("All files", "*.*")])
            if p:
                try:
                    with open(p, "r", encoding="utf-8") as fh:
                        txt = fh.read()
                except OSError as e:
                    messagebox.showerror("Import", str(e), parent=d)
                    return
                box.delete("1.0", "end")
                box.insert("1.0", txt)

        def ok():
            try:
                data = json.loads(box.get("1.0", "end"))
                if not isinstance(data, dict):
                    raise ValueError('it must be an object like {"Name": "Value"}')
            except ValueError as e:
                messagebox.showerror("Import JSON", "Not valid JSON: %s" % e, parent=d)
                return
            n = self.flags_add(data)
            self.log("Custom FastFlags: %d imported." % n)
            d.destroy()
        rowb = tk.Frame(d, bg=BG2)
        rowb.pack(pady=10)
        mkbtn(rowb, "From file...", from_file).pack(side="left", padx=6)
        mkbtn(rowb, "OK", ok, "accent", padx=22).pack(side="left", padx=6)
        mkbtn(rowb, "Cancel", d.destroy).pack(side="left", padx=6)

    def flags_export(self):
        data, err = self.flags_parse_text()
        clean = self.flags_clean(data)[0] if not err else self.flag_store()
        text = self.flags_json(clean) or "{}"
        d = tk.Toplevel(self.root, bg=BG2)
        d.title("Export JSON")
        d.geometry("520x360")
        d.transient(self.root)
        box = tk.Text(d, bg=BG3, fg=FG, insertbackground=FG, relief="flat", font=MONO, height=12,
                      highlightthickness=1, highlightbackground=BORDER)
        box.pack(fill="both", expand=True, padx=14, pady=(14, 6))
        box.insert("1.0", text)

        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(text)

        def save():
            p = filedialog.asksaveasfilename(parent=d, defaultextension=".json", filetypes=[("JSON", "*.json")],
                                             initialfile="fastflags.json")
            if p:
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write(text)
        rowb = tk.Frame(d, bg=BG2)
        rowb.pack(pady=10)
        mkbtn(rowb, "Copy", copy, "accent", padx=22).pack(side="left", padx=6)
        mkbtn(rowb, "Save to file...", save).pack(side="left", padx=6)
        mkbtn(rowb, "Close", d.destroy).pack(side="left", padx=6)

    def flags_browse(self):
        old = getattr(self, "flags_dlg", None)
        if old is not None and old.winfo_exists():
            old.deiconify()
            old.lift()
            return
        d = tk.Toplevel(self.root, bg=BG2)
        self.flags_dlg = d
        d.title("Flags Roblox currently sets")
        d.geometry("820x560")
        d.minsize(600, 380)
        d.transient(self.root)
        bq = tk.StringVar()
        data = {"flags": {}}
        tp = tk.Frame(d, bg=BG2)
        tp.pack(fill="x", padx=14, pady=(12, 6))
        mklabel(tp, "Search").pack(side="left")
        mkentry(tp, bq, 30).pack(side="left", padx=8)
        st = mklabel(tp, "Loading...", dim=True, font=FONT_S)
        st.pack(side="right")
        bb = tk.Frame(d, bg=BG2)
        bb.pack(side="bottom", fill="x", padx=14, pady=10)
        bt = tree_box(d, columns=("name", "value", "ok", "note"), show="headings", selectmode="extended")
        for c, t, w in (("name", "Name", 330), ("value", "Roblox value", 90), ("ok", "Allowed", 60), ("note", "What it does", 260)):
            bt.heading(c, text=t)
            bt.column(c, width=w, anchor="center" if c == "ok" else "w")

        def fill(*_a):
            bt.delete(*bt.get_children())
            want = bq.get().strip().lower()
            n = 0
            for k in sorted(data["flags"]):
                if want in k.lower() or want in FLAG_NOTES.get(k, "").lower():
                    bt.insert("", "end", iid=k, values=(k, self.flag_text(data["flags"][k]),
                                                        "\u2713" if k in KNOWN_ALLOWED_FLAGS else "?",
                                                        FLAG_NOTES.get(k, "no description available")))
                    n += 1
                    if n >= 3000:
                        break
            st.config(text="%d of %d shown" % (n, len(data["flags"])))

        def done(flags):
            if d.winfo_exists():
                data["flags"] = flags
                fill()

        def failed():
            if d.winfo_exists():
                st.config(text="Could not load the list (no internet?)")

        def run():
            try:
                r = requests.get(FLAGS_URL, headers=UA, timeout=20)
                r.raise_for_status()
                js = r.json()
                flags = js.get("applicationSettings", js) if isinstance(js, dict) else {}
                res = {k: v for k, v in flags.items() if isinstance(k, str)}
            except Exception:
                self.q.put(failed)
                return
            self.q.put(lambda: done(res))
        threading.Thread(target=run, daemon=True).start()

        def add_sel(_e=None):
            items = {k: data["flags"][k] for k in bt.selection() if k in data["flags"]}
            if items:
                n = self.flags_add(items)
                st.config(text="%d added to the box" % n)
        bq.trace_add("write", fill)
        bt.bind("<Double-1>", add_sel)
        mkbtn(bb, "Add selected to the box", add_sel, "accent", padx=20).pack(side="left")
        mkbtn(bb, "Close", d.destroy).pack(side="right")
        mklabel(bb, "Double-click also adds. This is the list Roblox sets on its servers; it has no descriptions.",
                dim=True, font=FONT_S).pack(side="left", padx=12)

    def restore_gfx(self):
        d = PERF_DEFAULTS
        self.fps_var.set(str(d["fps"]))
        self.g_mute.set(d["mute"])
        self.g_preset.set(d["preset"])
        self.g_gq.set(d["gq"])
        self.g_tex.set(d["tex"])
        self.g_aa.set(d["aa"])
        self.g_grass.set(d["grass"])
        self.g_union.set(d["union"])
        self.g_light.set(d["light"])
        self.g_sky.set(d["sky"])
        self.g_api.set(d["api"])
        self.g_frm_on.set(d["frm_on"])
        self.g_frm.set(str(d["frm"]))
        self.g_mesh_on.set(d["mesh_on"])
        self.g_mesh.set(str(d["mesh"]))
        self.g_dpi.set(d["dpi"])
        self.apply_gfx_now()

    def on_thr_change(self, *_a):
        pc = self.settings["perf"]
        pc.update(thr_on=bool(self.thr_on.get()), thr_cpu=self._int(self.thr_cpu, 20, 5, 100),
                  thr_eco=True, thr_idle=True, thr_mem=True)
        save_settings(self.settings)
        self.throttle.done.clear()
        self.bg(self.throttle_tick)

    def minimal_load(self):
        self.fps_var.set("10")
        self.g_preset.set(P_LOWEST)
        self.on_preset()
        self.thr_on.set(True)
        self.thr_cpu.set("15")
        self.on_thr_change()
        self.log("Minimal load set. Restart running clients so the FPS cap and graphics apply to them.")

    def throttle_loop(self):
        while not self.stopping:
            pc = self.settings.get("perf") or {}
            time.sleep(1 if (pc.get("eff_on") or pc.get("thr_on")) else 5)
            try:
                self.throttle_tick()
            except Exception:
                pass

    def throttle_tick(self):
        with self.thr_lock:
            pc = self.settings.get("perf") or {}
            eff, thr = bool(pc.get("eff_on")), bool(pc.get("thr_on"))
            pids = list_roblox_pids()
            if not (eff or thr):
                self.throttle.uncap()
                if self.throttle.touched:
                    n = restore_clients(self.throttle, pids, self.settings.get("priority", "Normal"))
                    if n:
                        self.log("Efficiency / low-load mode off: %d client(s) back to normal." % n)
                return
            cfg = {"cpu": int(pc.get("thr_cpu", 20)) if thr else 100,
                   "eco": True,
                   "idle": True,
                   "mem": True,
                   "prio": "Idle"}
            seen = set(self.throttle.denied)
            n, bad, denied = self.throttle.apply(pids, cfg)
            if self.throttle.denied - seen:
                self.log("Windows refused some settings for %d Roblox client(s) (Roblox protects its own process). "
                         "Use 'Check clients' below; clients started by this app still get their CPU priority at launch."
                         % len(self.throttle.denied))
            if n:
                self.log("%s applied to %d client(s)." % ("Efficiency mode" if eff else "Low-load mode", n))
            if bad:
                self.log("CPU cap could not be applied to %d client(s) (Windows refused access)." % bad)

    def check_clients(self):
        pids = sorted(list_roblox_pids())
        if not pids:
            self.log("No Roblox clients are running.")
            return
        self.bg(lambda: [client_report(p) for p in pids], lambda lines: [self.log(x) for x in lines])

    def on_eff_change(self, *_a):
        pc = self.settings["perf"]
        pc.update(eff_on=bool(self.eff_on.get()))
        save_settings(self.settings)
        self.throttle.done.clear()
        self.bg(self.throttle_tick)

    def save_perf(self):
        self.settings["priority"] = self.priority.get()
        self.settings["auto_priority"] = bool(self.auto_prio.get())
        save_settings(self.settings)

    def apply_priority(self):
        self.save_perf()
        label = self.priority.get()
        pids = list(list_roblox_pids())
        if not pids:
            self.log("No Roblox clients are running.")
            return

        def done(ok):
            if ok == len(pids):
                self.log("Priority '%s' applied to %d client(s)." % (label, ok))
            else:
                self.log("Priority '%s' really changed on %d of %d client(s). Roblox refuses changes to its running "
                         "process; clients started by this app get the priority at launch (turn on 'Apply "
                         "automatically after launch')." % (label, ok, len(pids)))

        self.bg(lambda: set_priority(pids, label), done)

    # ----- settings -----
    # ----- webhook -----
    def build_webhook_page(self):
        f = self.new_scroll_page("webhook", "Webhook",
                                 "Send what happens to a Discord channel and, if you want, control the manager from there.")
        w = self.hub.cfg()
        V = self.wh_vars = {}
        self._wh_job = None

        def var(key, kind="s", init=None):
            if kind == "b":
                v = tk.BooleanVar(value=bool(w[key]))
            else:
                v = tk.StringVar(value=str(w[key]) if init is None else init)
            V[key] = v
            v.trace_add("write", lambda *_a: self.wh_changed())
            return v

        def hint(text):
            mklabel(f, text, dim=True, font=FONT_S, justify="left", wraplength=660).pack(anchor="w", padx=(3, 0), pady=(2, 8))

        def check(key, text, tip):
            row = tk.Frame(f, bg=BG2)
            row.pack(anchor="w", pady=1)
            mkcheck(row, text, var(key, "b"), lambda: None).pack(side="left")
            InfoIcon(row, tip).pack(side="left", padx=8)

        def entry(label, key, width, tip, init=None, secret=False):
            row = tk.Frame(f, bg=BG2)
            row.pack(anchor="w", pady=(3, 0))
            mklabel(row, label).pack(side="left", padx=(0, 12))
            e = mkentry(row, var(key, "s", init), width)
            e.pack(side="left")
            if secret:
                e.entry.configure(show="\u2022")
                sh = tk.BooleanVar(value=False)
                sh.trace_add("write", lambda *_a: e.entry.configure(show="" if sh.get() else "\u2022"))
                mkcheck(row, "Show", sh, lambda: None).pack(side="left", padx=6)
            InfoIcon(row, tip).pack(side="left", padx=8)

        self.section(f, "Connection", first=True)
        check("enabled", "Enable Discord webhook", "Master switch. When it is off nothing is sent and Discord commands are ignored.")
        entry("Webhook link", "url", 46,
              "In Discord: channel settings > Integrations > Webhooks > New Webhook > Copy Webhook URL. "
              "It is stored encrypted for your Windows user.", init=dec_text(w["url_enc"]), secret=True)
        entry("Name shown in Discord", "username", 22, "The sender name of the messages.")
        entry("Ping this user on errors", "mention", 22,
              "Your Discord user ID (Discord settings > Advanced > Developer Mode, then right-click yourself > Copy User ID). "
              "Leave empty for no ping.")
        btns = tk.Frame(f, bg=BG2)
        btns.pack(anchor="w", pady=(10, 0))
        mkbtn(btns, "Send test", lambda: self.wh_run(self.hub.test), "accent").pack(side="left")
        mkbtn(btns, "Send status now", lambda: self.wh_run(lambda: self.hub.send_report(False))).pack(side="left", padx=6)
        mkbtn(btns, "Send screenshots now", lambda: self.wh_run(lambda: self.hub.send_report(True))).pack(side="left")

        self.section(f, "Tell me when...")
        check("ev_launch", "an account was launched", "One line per account that started.")
        check("ev_stop", "an account was closed", "You stopped it, or its window disappeared.")
        check("ev_relaunch", "the manager relaunches an account (or gives up)", "Needs 'Relaunch' in Settings to be on.")
        check("ev_error", "something went wrong", "Launch errors, cookie problems, window limit reached. Pings you if a user ID is set.")
        check("ev_signout", "Roblox signed accounts out", "Found by the check of saved logins. Pings you if a user ID is set.")
        check("ev_startup", "the manager started", "Handy to notice that the PC restarted.")
        hint("Events that happen at the same moment are sent as one message.")

        self.section(f, "Status report")
        check("rep_on", "Send a status report every", "A message with the status below, on a timer.")
        entry("Minutes", "rep_min", 6, "From 1 to 1440.")
        check("rep_shot", "Attach screenshots of the game windows to the report", "Minimized windows cannot be captured.")
        entry("Max screenshots per report", "shot_max", 6, "From 1 to 10.")
        mklabel(f, "What the status shows (report, button and !status):", font=FONT_B).pack(anchor="w", pady=(10, 2))
        check("rep_summary", "how many accounts are running", "For example '3 / 12 accounts running'.")
        check("rep_multi", "multi-instance state", "Active or not.")
        check("rep_system", "CPU and RAM of the whole PC", "Needs the psutil package.")
        check("rep_accounts", "a line for every running account", "The lines below depend on this one.")
        check("rep_game", "   the game it is in", "From Roblox presence, same as the Home tab.")
        check("rep_uptime", "   how long the client runs", "Since the manager started the window.")
        check("rep_res", "   CPU and memory of the client", "Same numbers as the Monitor tab.")
        check("rep_stopped", "   also the accounts that are not running", "Can make the message long with many accounts.")

        self.section(f, "Control from Discord (optional)")
        hint("A webhook can only SEND messages. To also READ commands the manager needs a bot:\n"
             "1) discord.com/developers > New Application > Bot > Reset Token, copy it here.\n"
             "2) On the same Bot page turn ON 'Message Content Intent', otherwise the bot sees empty messages.\n"
             "3) OAuth2 > URL Generator: scope 'bot', permissions View Channels + Read Message History. Open the link and add the bot to your server.\n"
             "4) Put the channel ID (right-click the channel > Copy Channel ID) and your own user ID below.\n"
             "Only the user IDs you list can give commands; everybody else is ignored.")
        check("cmd_on", "Listen for commands", "Off by default.")
        entry("Bot token", "token", 46, "Stored encrypted for your Windows user. Never share it.",
              init=dec_text(w["token_enc"]), secret=True)
        entry("Channel ID", "channel", 24, "The channel where the bot reads commands (best: the same channel as the webhook).")
        entry("Allowed user IDs", "allowed", 34, "Discord user IDs separated by spaces or commas. Empty = all commands are ignored.")
        entry("Command prefix", "prefix", 6, "Messages must start with this, e.g. !status")
        entry("Check every (seconds)", "poll", 6, "From 2 to 60. Lower = faster answers.")
        mklabel(f, "What commands may do:", font=FONT_B).pack(anchor="w", pady=(10, 2))
        check("cmd_status", "show status (!status, !accounts)", "Read-only.")
        check("cmd_shot", "take screenshots (!shot)", "Anyone allowed can see your game windows.")
        check("cmd_launch", "launch accounts (!launch)", "Starts Roblox on this PC. Off by default.")
        check("cmd_stop", "close accounts (!stop)", "Off by default.")
        mkbtn(f, "Check bot connection", lambda: self.wh_run(self.wh_check_bot, False)).pack(anchor="w", pady=(10, 0))
        hint(WH_HELP.format(p="!").replace("`", ""))

    def wh_changed(self):
        if self._wh_job:
            self.root.after_cancel(self._wh_job)
        self._wh_job = self.root.after(500, self.wh_save)

    def wh_save(self):
        if self._wh_job:
            self.root.after_cancel(self._wh_job)
            self._wh_job = None
        w, V = self.hub.cfg(), self.wh_vars
        for k, v in V.items():
            if k in ("url", "token"):
                continue
            val = v.get()
            if k in WH_INTS:
                lo, hi = WH_INTS[k]
                try:
                    val = max(lo, min(hi, int(float(val))))
                except ValueError:
                    val = WEBHOOK_DEFAULTS[k]
            elif k == "prefix":
                val = val.strip()[:3] or "!"
            w[k] = val
        try:
            w["url_enc"] = enc_text(V["url"].get().strip())
            w["token_enc"] = enc_text(re.sub(r"^Bot\s+", "", V["token"].get().strip()))
        except OSError as e:
            self.log("Webhook: could not encrypt the link/token (%s)" % e)
            return
        save_settings(self.settings)
        self.hub.refresh()

    def wh_run(self, fn, save=True):
        # button handler: store the fields first, then do the network work in a thread
        self.wh_save()

        def work():
            try:
                res = fn()
                if isinstance(res, str):
                    self.log("Webhook: " + res)
            except Exception as e:
                self.log("Webhook: %s" % e)

        threading.Thread(target=work, daemon=True).start()

    def wh_check_bot(self):
        return self.hub.check_bot()

    # ----- updates -----
    def build_update_section(self, f):
        self.upd_check = tk.BooleanVar(value=bool(self.settings.get("auto_update", False)))
        self.section(f, "Updates")
        self.upd_current = mklabel(f, "", font=FONT_B)
        self.upd_current.pack(anchor="w", padx=(3, 0), pady=(0, 2))
        self.upd_status = mklabel(f, "Not checked yet.", justify="left", wraplength=560)
        self.upd_status.pack(anchor="w", padx=(3, 0))
        self.upd_details = mklabel(f, "", dim=True, font=FONT_S, justify="left", wraplength=560)
        self.upd_details.pack(anchor="w", padx=(3, 0), pady=(2, 6))
        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w", pady=(0, 6))
        mkbtn(row, "Check for updates", self.check_updates).pack(side="left")
        mkbtn(row, "Update now", self.install_update).pack(side="left", padx=8)
        self.check_line(f, "Auto-update", self.upd_check, self.on_upd_check_change,
                        "When the app starts and a newer version is on GitHub, it is installed and the app restarts.",
                        "When off, a bar at the top tells you that your version is outdated.")
        self.render_update()

    def on_upd_check_change(self, *_a):
        self.settings["auto_update"] = bool(self.upd_check.get())
        save_settings(self.settings)

    def read_update_state(self):
        # runs in a background thread
        try:
            info = fetch_update_info()
            if self.my_hash is None and getattr(sys, "frozen", False):
                self.my_hash = file_sha256(sys.executable)    # hashed once: this is the build that is running
            return info, self.my_hash, None
        except Exception as e:
            return None, None, str(e)

    def check_updates(self, startup=False):
        if self.upd_busy:
            return
        self.upd_busy = True
        self.upd_status.config(text="Checking GitHub...", fg=FG)
        self.bg(self.read_update_state, lambda res: self.show_update_result(res, startup))

    def update_tick(self):
        # quiet check while the app is open: it only updates the bar, it never restarts the app by itself
        def done(res):
            if not self.upd_busy and not res[2] and res != self.upd_result:
                self.show_update_result(res, False)

        if not self.upd_busy:
            self.bg(self.read_update_state, done)
        self.root.after(UPDATE_CHECK_EVERY * 1000, self.update_tick)

    def show_update_result(self, res, startup):
        info, mine, error = res
        self.upd_busy, self.upd_info, self.upd_result = False, None, res
        if error:
            self.log("Update check failed: %s" % error)
        elif mine == info["exe_sha256"]:
            self.version = info.get("version", APP_VERSION)
        elif mine and version_tuple(info.get("version")) > version_tuple(APP_VERSION):
            self.upd_info = info
            if self.upd_told != info.get("version"):    # one log line per new version
                self.upd_told = info.get("version")
                self.log("Update available: version %s (you have %s)." % (info.get("version"), self.version))
        self.render_update()
        if startup and self.upd_info and self.settings.get("auto_update", False):
            self.install_update(auto=True)

    def render_update(self):
        self.root.title("%s %s" % (APP_TITLE, self.version))
        self.upd_current.config(text="Current version: %s" % self.version)
        self.show_banner()
        if not self.upd_result:
            return
        info, mine, error = self.upd_result
        if error:
            self.upd_status.config(text="Could not check for updates.", fg=BAD_RED)
            self.upd_details.config(text=error)
            return
        version = info.get("version", "?")
        if mine is None:
            self.upd_status.config(text="Latest version: %s. Updating works only in the exe." % version, fg=FG)
        elif self.upd_info:
            self.upd_status.config(text="Update available: version %s." % version, fg=ACCENT_TXT)
        else:
            self.upd_status.config(text="You have the latest version.", fg=OK_GREEN)
        notes = info.get("changelog") or []
        self.upd_details.config(text="What's new:\n" + "\n".join("- %s" % n for n in notes) if notes else "")

    # ----- "outdated version" bar at the top -----
    def build_banner(self):
        fr = tk.Frame(self.bgc, bg=BG2)
        self.wins["banner"] = self.bgc.create_window(0, 0, window=fr, anchor="nw", state="hidden")
        mkbtn(fr, "\u2715", self.dismiss_banner, padx=8, pady=3).pack(side="right")
        mkbtn(fr, "Update", self.install_update, "accent", pady=3).pack(side="right", padx=6)
        self.banner_label = mklabel(fr, "", font=FONT_B, fg=ACCENT_TXT)
        self.banner_label.pack(side="left")
        self.banner_on = False

    def show_banner(self):
        if not hasattr(self, "banner_label"):
            return
        info = self.upd_info
        self.banner_on = bool(info) and not self.banner_closed
        if self.banner_on:
            self.banner_label.config(text="Outdated version %s  \u2192  %s is available" % (self.version, info.get("version")))
        self.relayout()

    def dismiss_banner(self):
        self.banner_closed = True
        self.show_banner()

    def set_update_text(self, text):
        self.upd_status.config(text=text, fg=FG)
        self.banner_label.config(text=text)

    def install_update(self, auto=False):
        info = self.upd_info
        if self.upd_busy:
            return
        if not info:
            self.check_updates()
            return
        if self.launching and not auto:
            messagebox.showinfo(APP_TITLE, "Wait until the accounts have launched, then update.")
            return
        if not auto and not messagebox.askyesno("Update", "Version %s is available. Install it now?\n\n"
                                   "The app will restart. Your accounts and settings stay." % info.get("version", "?")):
            return
        self.upd_busy = True
        exe = sys.executable
        new = exe + ".new"

        def progress(pct):
            self.q.put(lambda: self.set_update_text("Downloading update... %d%%" % pct))

        def work():
            try:
                download_update(info["exe_sha256"], new, progress)
                swap_exe(exe, new)
            except Exception as e:
                try:
                    os.remove(new)
                except OSError:
                    pass
                return str(e)
            return None

        def restart():
            self.upd_busy = True    # the new exe is in place, no further checks
            if self.launching:    # never restart in the middle of a launch
                self.root.after(2000, restart)
                return
            self.upd_restart = True
            self.close()

        def done(error):
            self.upd_busy = False
            if error:
                self.upd_status.config(text="Update failed.", fg=BAD_RED)
                self.upd_details.config(text=error)
                self.log("Update failed: %s" % error)
                self.show_banner()
                if not auto:
                    messagebox.showerror("Update", "Update failed:\n%s" % error)
                return
            restart()

        self.bg(work, done)

    def build_settings_page(self):
        f = self.new_scroll_page("settings", "Settings")
        box = tk.Frame(f, bg=BG2)
        box.pack(anchor="w", pady=(0, 4), fill="x")
        mklabel(box, "Delay between accounts (sec)").pack(side="left")
        mkentry(box, self.delay, 5).pack(side="left", padx=8)
        mkbtn(box, "Restart multi", self.restart_multi).pack(side="left", padx=(16, 0))
        mkbtn(box, "Close all Roblox", self.close_all_roblox, "danger").pack(side="left", padx=8)

        o = self.opts
        self.o_method = tk.StringVar(value=LAUNCH_LABELS.get(o["launch_method"], LAUNCH_LABELS["exe"]))
        self.o_close_prev = tk.BooleanVar(value=bool(o["close_prev"]))
        self.o_keep = tk.BooleanVar(value=bool(o["keep_multi"]))
        self.o_admin = tk.BooleanVar(value=bool(o["run_as_admin"]))
        self.o_max = tk.StringVar(value=str(o["max_windows"]))
        self.o_refresh = tk.BooleanVar(value=bool(o["refresh_cookie"]))
        self.o_show = tk.BooleanVar(value=bool(o["show_status"]))
        self.o_every = tk.StringVar(value=str(o["status_every"]))
        self.o_check = tk.BooleanVar(value=bool(o["check_logins"]))
        self.o_relaunch = tk.BooleanVar(value=bool(o["relaunch"]))
        self.o_watch = tk.StringVar(value=str(o["watch_every"]))
        self.o_left = tk.BooleanVar(value=bool(o["relaunch_left"]))
        self.o_breaker = tk.BooleanVar(value=bool(o["crash_breaker"]))
        self.o_giveup = tk.StringVar(value=str(o["give_up"]))
        self.o_afk = tk.StringVar(value=AFK_LABELS.get(o["afk_action"], AFK_LABELS["click"]))
        ch = self.on_opt_change

        self.build_update_section(f)
        self.section(f, "Launching")
        self.line(f, "Launch method", lambda r: mkcombo(r, self.o_method, list(LAUNCH_LABELS.values()), 44, ch).pack(side="left"),
                  "Direct: starts RobloxPlayerBeta.exe itself, the window is tracked at once.\n"
                  "Link: opens the roblox-player link like Account Manager does; the window is found afterwards.")
        self.hint(f, "How Roblox is started.")
        self.check_line(f, "Ask for administrator rights when the app starts", self.o_admin, ch,
                        "The app asks Windows for administrator rights once at start, so memory cleaning and the "
                        "performance limits can work without further prompts. Takes effect at the next start.",
                        "One prompt at start instead of prompts later.")
        self.check_line(f, "Keep multi-instance active after this app is closed", self.o_keep, ch,
                        "When the app closes, a small hidden background process keeps multi-instance alive, so Roblox "
                        "clients started later still run side by side. It stops by itself when no Roblox client has "
                        "been running for 2 minutes, or when this app is opened again.",
                        "Closing the app does not break multi-instance.")
        self.check_line(f, "Close an account's previous window when it is launched again", self.o_close_prev, ch,
                        "If the account is already running, that window is closed before the new one starts.",
                        "Never runs the same account twice.")
        self.line(f, "Maximum windows", lambda r: mkspin(r, self.o_max, 0, 99, ch, 5).pack(side="left"),
                  "Launching is refused when this many Roblox windows are already open. 0 = no limit.")
        self.hint(f, "Refuse launches beyond this many windows (0 = no limit).")
        self.check_line(f, "Refresh the cookie before every launch", self.o_refresh, ch,
                        "Asks Roblox for a new login cookie first. WARNING: this signs the account out on other "
                        "devices. If it fails, the saved cookie is used.",
                        "Gets a fresh login cookie before each launch.")

        self.section(f, "Accounts")
        self.check_line(f, "Show online / in-game status", self.o_show, ch,
                        "Shows a colored dot and text (Online, In game...) for every account.",
                        "Colored dot and text for every account.")
        self.line(f, "Refresh every (seconds)", lambda r: mkspin(r, self.o_every, 5, 3600, ch, 5).pack(side="left"),
                  "How often the status is asked from Roblox.")
        self.hint(f, "How often the status is refreshed.")
        self.check_line(f, "Check all saved logins when Account Manager starts", self.o_check, ch,
                        "At start every saved cookie is tested, and the log lists the accounts that Roblox signed out.",
                        "Tells you which accounts Roblox signed out since last time.")

        self.section(f, "Automation")
        self.check_line(f, "Auto-relaunch (watcher)", self.o_relaunch, ch,
                        "Accounts started from this app are started again when their window is gone.\n"
                        "Accounts you stop yourself are left alone.",
                        "Relaunches accounts whose window disappeared.")
        self.line(f, "Check every (seconds)", lambda r: mkspin(r, self.o_watch, 10, 3600, ch, 5).pack(side="left"),
                  "How often the watcher looks for missing windows.")
        self.hint(f, "How often the watcher checks.")
        self.check_line(f, "Also relaunch when the account left the game", self.o_left, ch,
                        "If the account is no longer 'In game' for two checks in a row, its window is closed and started again.",
                        "Catches windows that stay open after a disconnect.")
        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w", pady=(2, 0))
        mkcheck(row, "Crash breaker", self.o_breaker, ch).pack(side="left")
        mklabel(row, "Give up after").pack(side="left", padx=(16, 10))
        mkspin(row, self.o_giveup, 1, 99, ch, 4).pack(side="left")
        InfoIcon(row, "After this many relaunches in a row (an account that does not stay up for 5 minutes) "
                      "the watcher stops relaunching it.").pack(side="left", padx=8)
        self.hint(f, "Stop relaunching an account that keeps dying.")
        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w", pady=(2, 0))
        mkcheck(row, "Anti-AFK", self.afk_var, self.on_afk_change).pack(side="left")
        mklabel(row, "Every (minutes)").pack(side="left", padx=(16, 10))
        mkspin(row, self.afk_min_var, 1, 720, lambda: None, 5).pack(side="left")
        InfoIcon(row, "Prevents the 20 minute idle kick of Roblox.").pack(side="left", padx=8)
        self.hint(f, "Each window briefly comes to the front and gets one small input, this often.")
        self.line(f, "Anti-AFK action", lambda r: mkcombo(r, self.o_afk, list(AFK_LABELS.values()), 52, ch).pack(side="left"),
                  "Mouse nudge moves the mouse by a few pixels and back. Space makes the character jump.")
        self.hint(f, "What input is sent - 'Mouse nudge' does not interrupt auto-hatch / auto-farm.")
        self.on_opt_change()

        head = tk.Frame(f, bg=BG2)
        head.pack(anchor="w", fill="x", pady=(12, 6))
        tk.Frame(head, bg=ACCENT, width=3).pack(side="left", fill="y", padx=(0, 8))
        mklabel(head, "Appearance", font=FONT_B, fg=ACCENT_TXT).pack(side="left")

        g = tk.Frame(f, bg=BG2)
        g.pack(fill="x")
        g.columnconfigure(1, weight=1)
        mklabel(g, "Accent color").grid(row=0, column=0, sticky="w", pady=8, padx=(0, 12))
        sw = tk.Frame(g, bg=BG2)
        sw.grid(row=0, column=1, columnspan=2, sticky="w")
        self.swatches = []
        for col in ACCENTS:
            s = tk.Canvas(sw, width=28, height=28, bg=BG2, highlightthickness=0, cursor="hand2")
            s.create_oval(3, 3, 25, 25, width=2, tags="dot")
            self.swatches.append((col, s))
            s.bind("<Button-1>", lambda _e, c=col: self.set_accent(c))
            s.pack(side="left", padx=2)
        self.mark_swatch()
        mkentry(sw, self.hex_var, 8).pack(side="left", padx=(10, 4))
        mkbtn(sw, "Set", lambda: self.set_accent(self.hex_var.get().strip()), padx=10).pack(side="left")
        mkbtn(sw, "Palette", self.pick_color, padx=10).pack(side="left", padx=4)

        row = tk.Frame(f, bg=BG2)
        row.pack(anchor="w", pady=10)
        mkbtn(row, "Reset look", self.reset_look).pack(side="left")
        if Image is None:
            mklabel(row, "Window previews need: pip install pillow", dim=True, font=FONT_S).pack(side="left", padx=10)

    def on_opt_change(self, *_a):
        inv_m = {v: k for k, v in LAUNCH_LABELS.items()}
        inv_a = {v: k for k, v in AFK_LABELS.items()}
        old = self.opts
        new = {
            "launch_method": inv_m.get(self.o_method.get(), "exe"), "close_prev": bool(self.o_close_prev.get()),
            "keep_multi": bool(self.o_keep.get()), "run_as_admin": bool(self.o_admin.get()),
            "max_windows": self._int(self.o_max, 0, 0, 99), "refresh_cookie": bool(self.o_refresh.get()),
            "show_status": bool(self.o_show.get()), "status_every": self._int(self.o_every, 30, 5, 3600),
            "check_logins": bool(self.o_check.get()), "relaunch": bool(self.o_relaunch.get()),
            "watch_every": self._int(self.o_watch, 60, 10, 3600), "relaunch_left": bool(self.o_left.get()),
            "crash_breaker": bool(self.o_breaker.get()), "give_up": self._int(self.o_giveup, 3, 1, 99),
            "afk_action": inv_a.get(self.o_afk.get(), "click"),
        }
        if new == old:
            return
        self.opts = new
        self.settings["opts"] = new
        save_settings(self.settings)
        if new["show_status"] != old.get("show_status"):
            for uid in list(self.rows):
                self.update_row(uid)

    def on_delay_change(self, *_a):
        try:
            self.settings["delay"] = float(self.delay.get())
            save_settings(self.settings)
        except ValueError:
            pass

    def get_delay(self):
        try:
            return max(0.0, float(self.delay.get()))
        except ValueError:
            return 8.0

    # ----- help -----
    def build_help_page(self):
        f = self.new_scroll_page("help", "Help", "How everything in Account Manager works.")
        topics = (
            ("Quick start", (
                "1. Press + Add (left) and log in to your Roblox account in the window that opens. "
                "Repeat for every account. More > Add by cookie adds an account from a .ROBLOSECURITY cookie.\n"
                "2. Select accounts in the list (Ctrl+click or Shift+click for several).\n"
                "3. Open the Launch tab, choose where they should go and press Launch selected.\n"
                "Start Roblox only from this app. The top right must say 'Multi-instance: ACTIVE'. If it says "
                "NOT ACTIVE, close Roblox (Settings > Close all Roblox) and press Restart multi.")),
            ("Accounts list (left)", (
                "Edit changes name, note, group and saved password. Remove deletes the account from the app. "
                "Check tests whether the saved login still works. The search box and group menu filter the list, "
                "the arrow buttons move the selected account up or down (this is also the launch order). "
                "The coloured dot shows Offline / Online / In game. Stop all closes every Roblox client.")),
            ("Launch tab", (
                "Public server: any server, like the normal Play button. Specific server: needs a Job ID "
                "(Random fills one, Pick server... lets you choose from a list). Private server: paste the "
                "link that contains privateServerLinkCode. Follow a player: every selected account joins "
                "the server of that user. Place ID or link accepts the game number or the full game URL; "
                "Search game... finds a game by name. 'Delay between accounts' (Settings) is the pause "
                "between two launches - keep it at 8+ seconds for many accounts.")),
            ("Servers tab", (
                "Lists public servers of the place from the Launch tab with players, ping and FPS. "
                "Select one and press Use selected server to fill the Job ID on the Launch tab.")),
            ("Layout tab", (
                "Spreads all Roblox windows over a monitor in a grid. Choose the monitor, columns "
                "(0 = automatic), gap and margin, or give every window an exact size. 'Remove window borders' "
                "and 'Bypass minimum size' allow very small windows. Press Arrange now, or turn on "
                "'Apply changes immediately' / 'Auto-capture new Roblox windows' so it happens by itself. "
                "Hotkeys: Ctrl+Alt+F9 arranges; F11 on a Roblox window cycles full screen / a bit smaller / layout; F12 is blocked in Roblox.")),
            ("Monitor tab", (
                "Live cards for every running client: CPU and memory graphs, a preview picture and quick "
                "buttons. Previews are only captured while this tab is open, so it costs nothing otherwise.")),
            ("Presets tab", (
                "A preset remembers which accounts run, in which game, the window layout and the launch "
                "settings. Press Save as preset while your clients are running, then Run to start it all "
                "again with one click (or double-click the preset). 'Run at startup' starts a preset by "
                "itself when the app opens. 'Rejoin the exact same servers' only works while those servers "
                "still exist.")),
            ("Perf tab (keep your PC light)", (
                "Memory: Clean memory now frees RAM; it can also run automatically above a RAM percentage "
                "or on a timer (needs administrator permission once).\n"
                "CPU priority: lower priority keeps your PC responsive.\n"
                "Efficiency mode: like Task Manager's Efficiency mode for every Roblox client (efficient cores, "
                "low clock, Idle priority, low memory priority); turning it off restores normal settings. "
                "The FPS limit next to it is the strongest setting for CPU and GPU load: 10-30 is plenty for AFK.\n"
                "Roblox graphics: presets and single options (quality, textures, anti-aliasing, grass...). "
                "FPS and graphics apply to clients started afterwards - restart running ones.\n"
                "Low-load mode: one hard CPU limit for all clients together, efficiency mode, idle priority "
                "and low memory priority. 'Minimal load' sets everything at once. A very low CPU limit means "
                "a very low frame rate - fine for farming, bad for playing. Roblox windows themselves cannot "
                "use less GPU than the FPS cap and graphics level allow; making the window smaller helps only a little.")),
            ("Macro (separate window)", (
                "Press the Macro tab to open the recorder, like TinyTask. Record (or the record hotkey) saves "
                "your mouse and keyboard, Play (or the play hotkey) repeats it. Playback speed 2 = twice as "
                "fast; set 'Play (times)' or 'Repeat until stopped'; 'Pause between' waits between repeats. "
                "Open / Save keep recordings as files in RobloxMultiData/macros. 'Hide this window while "
                "recording or playing' keeps it out of the way, 'Small' shrinks the window. The hotkeys work "
                "in other programs and games. The Anti-AFK settings are at the bottom of that window.")),
            ("Settings tab", (
                "How Roblox is started (direct or link), closing the previous window of an account, a maximum "
                "number of windows, status refresh, checking saved logins on start, Auto-relaunch (restarts "
                "accounts whose window disappeared; it stops after the crash-breaker limit), and Anti-AFK "
                "(a tiny mouse nudge every few minutes so Roblox does not kick for idling after 20 minutes). "
                "Careful: 'Refresh the cookie before every launch' signs the account out on other devices.")),
            ("Appearance (Settings > Appearance)", (
                "Accent colour changes buttons and highlights. Reset look restores the default colour.")),
            ("Problems", (
                "Login window does not open: pip install pywebview. Window previews need: pip install pillow. "
                "A client does not start: check that Multi-instance is ACTIVE and read the activity log at the "
                "bottom, everything the app does is written there. Hotkey not working: another program may "
                "already use it, pick a different one.")),
        )
        first = True
        for title, body in topics:
            self.section(f, title, first=first)
            first = False
            mklabel(f, body, justify="left", wraplength=640).pack(anchor="w", padx=(3, 0))

    # ----- macro -----
    def open_macro(self):
        w = self.macro_win
        if w is not None and w.alive and w.win.winfo_exists():
            w.win.deiconify()
            w.win.lift()
            w.win.focus_force()
            return
        self.macro_win = MacroWindow(self)

    def on_afk_change(self):
        self.afk_enabled = bool(self.afk_var.get())
        try:
            self.afk_minutes = max(0.5, float(self.afk_min_var.get()))
        except ValueError:
            pass
        self.settings["antiafk"] = self.afk_enabled
        self.settings["afk_minutes"] = self.afk_minutes
        save_settings(self.settings)

    def afk_loop(self):
        while not self.stopping:
            time.sleep(1)
            if self.afk_enabled and time.time() - self.afk_last >= self.afk_minutes * 60:
                self.afk_last = time.time()
                try:
                    n = afk_input(list_roblox_pids(), self.opts.get("afk_action", "mouse"),
                                  lock=True, log=self.log)
                    if n:
                        self.log("Anti-AFK input sent to %d window(s)." % n)
                        self.q.put(lambda n=n: self.stats_afk(n))
                except Exception as e:
                    self.log("Anti-AFK error: %s" % e)

    # ---------- log / threads ----------
    def log(self, text):
        self.q.put(lambda: self._log(text))
        hub = getattr(self, "hub", None)
        if hub is not None:
            hub.on_log(text)

    def _log(self, text):
        t = self.log_text
        t.config(state="normal")
        self._log_n = getattr(self, "_log_n", 0) + 1
        low = text.lower()
        bad = "error" in low or "failed" in low or "could not" in low or "refused" in low
        bgt = ("errbg",) if bad else (("alt",) if self._log_n % 2 == 0 else ())
        t.insert("end", " %04d  " % (self._log_n % 10000), ("ln",) + bgt)
        t.insert("end", time.strftime("%H:%M:%S") + "  ", ("ts",) + bgt)
        t.insert("end", text + " \n", (("err",) if bad else ("msg",)) + bgt)
        lines = int(t.index("end-1c").split(".")[0])
        if lines > 500:
            t.delete("1.0", "%d.0" % (lines - 500))
        t.see("end")
        t.config(state="disabled")

    def bg(self, work, done=None):
        def run():
            try:
                res = work()
            except Exception as e:
                self.log("ERROR: %s" % e)
                return
            if done:
                self.q.put(lambda: done(res))

        threading.Thread(target=run, daemon=True).start()

    def set_app_icon(self):
        # set again after the window is mapped, otherwise the taskbar may keep the default Tk feather
        path = resource_path("icon.ico")
        try:
            self.root.iconbitmap(path)
        except Exception:
            pass
        try:
            if Image is not None and ImageTk is not None:
                self._app_icon = ImageTk.PhotoImage(Image.open(path).convert("RGBA").resize((64, 64)))
                self.root.iconphoto(True, self._app_icon)
        except Exception:
            pass

    def setup_tray(self):
        self.tray = None
        if pystray is None or Image is None:
            return
        try:
            try:
                img = Image.open(resource_path("icon.ico")).convert("RGBA")
            except Exception:
                img = Image.new("RGBA", (64, 64), ACCENT)
            menu = pystray.Menu(
                pystray.MenuItem("Open", lambda *_: self.q.put(self.show_window), default=True),
                pystray.MenuItem("Exit", lambda *_: self.q.put(self.close)))
            self.tray = pystray.Icon("AccountManager", img, APP_TITLE, menu)
            self.tray.run_detached()
        except Exception:
            self.tray = None

    def on_window_close(self):
        # the X button hides the window to the tray; Exit in the tray menu really closes the app
        if self.tray is None:
            self.close()
        else:
            self.root.withdraw()

    def show_window(self):
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.focus_force()

    def pump(self):
        if K32.WaitForSingleObject(self.quit_evt, 0) == 0:
            self.close()
            return
        while True:
            try:
                fn = self.q.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                traceback.print_exc()
        self.root.after(200, self.pump)

    def close(self):
        self.stopping = True
        tray = getattr(self, "tray", None)
        if tray is not None:
            try:
                tray.stop()
            except Exception:
                pass
        try:
            for uid in list(self.sess_open):
                self.sess_close(uid)
            save_sessions(self.stats_db)
        except Exception:
            pass
        proc = self.login_proc
        if proc is not None and proc.poll() is None:
            proc.terminate()
        if self.helper:
            try:
                self.helper_request({"cmd": "quit"}, 2)
            except Exception:
                pass
        if self.lay_kh:
            self.lay_kh.stop()
        if self.lay_hk:
            self.lay_hk.stop()
        if self.macro_win:
            self.macro_win.close()
        try:
            self.throttle.uncap()
        except Exception:
            pass
        if getattr(self, "_launch_save", None):
            try:
                self._write_launch_fields()
            except Exception:
                pass
        keep = (self.multi.active and bool(self.opts.get("keep_multi"))
                and K32.WaitForSingleObject(self.quit_evt, 0) != 0)
        self.multi.stop()
        if keep:
            try:
                spawn_multi_holder()
            except Exception:
                pass
        self.root.destroy()

    def update_multi_label(self):
        if self.multi.active:
            self.multi_label.config(text="Multi-instance: ACTIVE", fg=OK_GREEN)
        else:
            self.multi_label.config(text="Multi-instance: NOT ACTIVE", fg=BAD_RED)

    def multi_watch_loop(self):
        # Multi-instance was NOT ACTIVE because Roblox was already running: once no Roblox client is left,
        # take over the singleton objects without restarting the app.
        while not self.stopping:
            time.sleep(1 if self.multi.active else 0.25)
            try:
                if self.multi.active or self.launching:
                    continue
                if list_roblox_pids():
                    continue
                if self.multi.start():
                    self.log("Roblox was closed - Multi-instance is now active.")
                    self.q.put(self.update_multi_label)
            except Exception:
                pass

    def restart_multi(self):
        self.multi.start()
        self.update_multi_label()
        self.log("Multi is active." if self.multi.active else "Roblox is still running. Close it or press Close all Roblox.")

    def close_all_roblox(self):
        if not messagebox.askyesno("Close Roblox", "Close ALL running Roblox clients?"):
            return
        kill_roblox()
        self.wanted.clear()
        self.procs.clear()
        self.log("Closing Roblox...")
        self.root.after(1500, self.restart_multi)

    # ---------- live data ----------
    def alive_procs(self):
        return {uid: p for uid, p in self.procs.items() if p.poll() is None}

    def live_loop(self):
        last = 0.0
        while not self.stopping:
            now = time.time()
            if now - last >= max(5, self.opts.get("status_every", 30)):
                last = now
                try:
                    self.refresh_live_data()
                except Exception:
                    pass
            time.sleep(1)

    def stats_loop(self):
        while not self.stopping:
            try:
                snap = collect_stats()
                frames, hw = {}, None
                if snap and self.current_tab == "monitor":   # only grab screenshots while the Monitor tab is open
                    hw = find_window_map(set(snap))
                    for pid, hwnd in hw.items():
                        frames[pid] = capture_window(hwnd)
                self.q.put(lambda s=snap, fr=frames, h=hw: self.apply_stats(s, fr, h))
            except Exception:
                pass
            time.sleep(2)

    def refresh_live_data(self):
        ids = [a["id"] for a in self.accounts]
        if not ids:
            return
        missing = [i for i in ids if i not in self.avatars and i not in self.avatar_tried]
        if missing:
            self.avatar_tried.update(missing)
            try:
                for uid, url in fetch_avatar_urls(missing).items():
                    try:
                        data = requests.get(url, timeout=15).content
                        self.q.put(lambda uid=uid, data=data: self._set_avatar(uid, data))
                    except Exception:
                        pass
            except Exception:
                pass
        if self.opts.get("show_status", True):
            cookie = None
            for a in self.accounts:
                try:
                    cookie = load_cookie(a["id"])
                    break
                except Exception:
                    continue
            if cookie:
                pres = fetch_presence(cookie, ids)
                self.q.put(lambda: self._set_presence(pres))
        for uid, proc in list(self.alive_procs().items()):
            try:
                own = fetch_presence_full(load_cookie(uid), [uid])
            except Exception:
                continue
            if own:
                info = own.get(uid) or {}
                self.q.put(lambda u=uid, i=info, pid=proc.pid: self._set_ingame(u, i.get("type", 0), pid, i))
        if self.opts.get("relaunch_left"):
            # every account asks for its OWN presence (others may hide theirs), used to notice "left the game"
            for uid in list(self.wanted):
                try:
                    own = fetch_presence(load_cookie(uid), [uid])
                    if own:
                        self.notgame[uid] = 0 if own.get(uid) == 2 else self.notgame.get(uid, 0) + 1
                except Exception:
                    pass

    def _set_avatar(self, uid, data):
        try:
            if Image is not None:
                full = Image.open(io.BytesIO(data)).convert("RGBA")
                self.avatar_pil[uid] = full
                for k in [k for k in self.lay_av_cache if k[0] == uid]:
                    del self.lay_av_cache[k]
                img = circle_photo(full, 40)
            else:
                img = tk.PhotoImage(data=base64.b64encode(data)).subsample(2)
        except Exception:
            return
        self.avatars[uid] = img
        if self.current_tab == "layout":
            self.lay_draw()
        if self.current_tab in ("layout", "presets"):
            self.pre_redraw_soon()
        card = self.rows.get(uid)
        if card:
            card.avatar = img
            card.redraw()

    def _set_ingame(self, uid, typ, pid, info=None):
        # time in a game counts from the moment the client is seen in a game; leaving (kick, crash) or a new
        # client process for the same account starts it over
        self.own_pres[uid] = typ
        cur = self.ingame_since.get(uid)
        if typ == 2:
            if cur is None or cur[0] != pid:
                self.ingame_since[uid] = (pid, time.time())
            self.sess_track(uid, info or {})
        else:
            self.ingame_since.pop(uid, None)
            self.sess_close(uid)
        self.update_row(uid)

    def _set_presence(self, pres):
        self.presence.update(pres)
        for uid in list(self.rows):
            self.update_row(uid)

    def apply_stats(self, snap, frames=None, hwnds=None):
        self.stats = snap
        if hwnds is not None:
            self.mon_hwnd = hwnds
        now = time.time()
        self.sess_beat(now)
        for pid, (cpu, mem) in snap.items():
            h = self.mon_hist.get(pid)
            if h is None:
                h = self.mon_hist[pid] = {"cpu": deque(maxlen=MON_HIST), "mem": deque(maxlen=MON_HIST)}
                try:
                    self.mon_start[pid] = psutil.Process(pid).create_time()
                except Exception:
                    self.mon_start[pid] = now
            h["cpu"].append(cpu if cpu is not None else 0.0)
            h["mem"].append(mem)
        for pid in list(self.mon_hist):
            if pid not in snap:
                self.mon_hist.pop(pid, None)
                self.mon_photo.pop(pid, None)
                self.mon_frame.pop(pid, None)
                self.mon_hwnd.pop(pid, None)
                self.mon_start.pop(pid, None)
        for pid, im in (frames or {}).items():
            if pid in snap and im is not None:
                try:
                    self.mon_photo[pid] = ImageTk.PhotoImage(im)
                    self.mon_frame[pid] = im
                    self.mon_frame_ver[pid] = self.mon_frame_ver.get(pid, 0) + 1
                except Exception:
                    pass
        for uid, p in list(self.procs.items()):
            if p.poll() is not None:
                a = self.find(uid)
                self.log("[%s] Roblox closed" % (a["name"] if a else uid))
                del self.procs[uid]
                self.started.pop(uid, None)
                self.ingame_since.pop(uid, None)
                self.sess_close(uid)
        self.update_totals()
        for uid in list(self.rows):
            self.update_row(uid)
        self.update_monitor()
        self.update_ram_label()
        self.update_home()

    def update_totals(self):
        alive = self.alive_procs()
        pids = [p.pid for p in alive.values() if p.pid in self.stats] or list(self.stats.keys())
        n = len(pids)
        cpus = [self.stats[p][0] for p in pids if self.stats[p][0] is not None]
        mem = sum(self.stats[p][1] for p in pids)
        self.st_running[0].config(text="%d / %d" % (len(alive), len(self.accounts)))
        self.st_running[1].config(text="%d window(s)" % len(self.stats))
        if cpus:
            self.st_cpu[0].config(text="%.1f%%" % sum(cpus))
            self.st_cpu[1].config(text="avg %.1f%%" % (sum(cpus) / len(cpus)))
        else:
            self.st_cpu[0].config(text="-")
            self.st_cpu[1].config(text="no psutil" if not psutil else "")
        self.st_mem[0].config(text="%d MB" % mem)
        self.st_mem[1].config(text="avg %d MB" % (mem / n) if n else "")

    # ---------- account actions ----------
    def copy_info(self, kind):
        lines = []
        for a in self.selected_accounts():
            password = dec_text(a.get("password", ""))
            if kind in ("pass", "both") and not password:
                self.log("No saved password for %s (re-add the account and type the password)" % a["name"])
                continue
            if kind == "name":
                lines.append(a["name"])
            elif kind == "pass":
                lines.append(password)
            elif kind == "both":
                lines.append("%s:%s" % (a["name"], password))
            else:
                lines.append(a["profile"])
        if lines:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(lines))
            self.log("Copied %d line(s) to clipboard." % len(lines))

    def open_profile(self):
        for a in self.selected_accounts():
            os.startfile(a["profile"])

    def add_account(self):
        self.log("Login window opened...")
        threading.Thread(target=self.add_worker, daemon=True).start()

    def relogin_selected(self):
        accs = self.selected_accounts()
        if len(accs) != 1:
            self.log("Select exactly one account to re-login.")
            return
        self.log("[%s] re-login window opened..." % accs[0]["name"])
        threading.Thread(target=self.add_worker, args=(accs[0],), daemon=True).start()

    def add_worker(self, target=None):
        fd, tmp = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        try:
            cmd = [sys.executable] + ([] if getattr(sys, "frozen", False) else [os.path.abspath(__file__)]) + ["--login", tmp]
            if target:
                cmd.append(target["name"])
            self.login_proc = subprocess.Popen(cmd, stderr=subprocess.PIPE, text=True)
            _, err = self.login_proc.communicate()
            with open(tmp, "r", encoding="utf-8") as f:
                raw = f.read().strip()
            if not raw:
                if "WEBVIEW_MISSING" in (err or ""):
                    self.log("pywebview is not installed (pip install pywebview). Paste the cookie instead.")
                    self.q.put(self.add_by_cookie)
                else:
                    self.log("Login cancelled. See RobloxMultiData/login_error.log")
                return
            try:
                data = json.loads(raw)
            except ValueError:
                data = {"cookie": raw, "password": ""}
            self.finish_add(data.get("cookie", "").strip(), data.get("password", ""),
                            target["id"] if target else None)
        except Exception as e:
            self.log("Add failed: %s" % e)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def add_by_cookie(self):
        cookie = simpledialog.askstring("Add by cookie", "Paste the .ROBLOSECURITY cookie:", parent=self.root)
        if cookie and cookie.strip():
            threading.Thread(target=self._add_by_cookie_worker, args=(cookie.strip(),), daemon=True).start()

    def _add_by_cookie_worker(self, cookie):
        try:
            self.finish_add(cookie, "")
        except Exception as e:
            self.log("Add failed: %s" % e)

    def finish_add(self, cookie, password, expect_uid=None):
        user_id, name, display = get_user_full(cookie)
        if expect_uid is not None and user_id != expect_uid:
            self.log("Re-login cancelled: you logged into %s, which is a different account. Nothing was changed." % name)
            return
        save_cookie(user_id, cookie)

        def apply():
            old = self.find(user_id)
            entry = {
                "id": user_id, "name": name, "display": display,
                "profile": "https://www.roblox.com/users/%d/profile" % user_id,
                "password": enc_text(password) if password else (old.get("password", "") if old else ""),
                "note": old.get("note", "") if old else "",
                "group": old.get("group", "") if old else "",
                "last_used": old.get("last_used") if old else None,
            }
            if old:
                self.accounts[self.accounts.index(old)] = entry
            else:
                self.accounts.append(entry)
            self.invalid.discard(user_id)
            save_accounts(self.accounts)
            self.refresh_list()
            self.log("%s: %s" % ("Login updated" if old else "Added", name))
            threading.Thread(target=self.refresh_live_data, daemon=True).start()

        self.q.put(apply)

    def edit_selected(self):
        accs = self.selected_accounts()
        if not accs:
            self.log("Select an account to edit.")
            return
        dlg = tk.Toplevel(self.root, bg=BG2)
        dlg.title("Edit")
        dlg.transient(self.root)
        dlg.grab_set()
        group = tk.StringVar(value=accs[0].get("group", ""))
        note = tk.StringVar(value=accs[0].get("note", "") if len(accs) == 1 else "")
        mklabel(dlg, "Editing %d account(s)" % len(accs), font=FONT_B).grid(row=0, column=0, columnspan=2, padx=16, pady=12)
        mklabel(dlg, "Group").grid(row=1, column=0, sticky="w", padx=16, pady=4)
        mkentry(dlg, group, 28).grid(row=1, column=1, padx=16)
        mklabel(dlg, "Description").grid(row=2, column=0, sticky="w", padx=16, pady=4)
        ne = mkentry(dlg, note, 28)
        ne.grid(row=2, column=1, padx=16)
        if len(accs) != 1:
            ne.config(state="disabled")

        def save():
            for a in accs:
                a["group"] = group.get().strip()
                if len(accs) == 1:
                    a["note"] = note.get().strip()
            save_accounts(self.accounts)
            dlg.destroy()
            self.refresh_list()

        mkbtn(dlg, "Save", save, "accent").grid(row=3, column=0, columnspan=2, pady=16)

    def remove_selected(self):
        ids = list(self.sel)
        if not ids or not messagebox.askyesno("Remove", "Remove %d account(s)?" % len(ids)):
            return
        for i in ids:
            delete_cookie(i)
        self.accounts = [a for a in self.accounts if a["id"] not in ids]
        self.sel.clear()
        save_accounts(self.accounts)
        self.refresh_list()
        self.log("Removed %d account(s)." % len(ids))

    def check_selected(self):
        accs = self.selected_accounts() or list(self.accounts)
        if not accs:
            return
        self.log("Checking %d cookie(s)..." % len(accs))

        def work():
            for a in accs:
                try:
                    get_user_full(load_cookie(a["id"]))
                    self.q.put(lambda u=a["id"]: (self.invalid.discard(u), self.update_row(u)))
                    self.log("[%s] cookie OK" % a["name"])
                except Exception as e:
                    self.q.put(lambda u=a["id"]: (self.invalid.add(u), self.update_row(u)))
                    self.log("[%s] cookie INVALID: %s" % (a["name"], e))
            self.log("Check finished.")

        threading.Thread(target=work, daemon=True).start()

    # ---------- launching ----------
    def launch_selected(self):
        self.start_launch([a["id"] for a in self.selected_accounts()])

    def launch_all(self):
        self.start_launch([a["id"] for a in self.accounts])

    def start_launch(self, ids):
        if self.launching:
            self.log("A launch is already in progress.")
            return
        if not ids:
            self.log("Select accounts on the left first.")
            return
        if not self.multi.active and not messagebox.askyesno(
            "Multi not active", "Multi is NOT active, new clients will close the old ones. Launch anyway?"
        ):
            return
        fields = (self.mode.get(), self.place.get(), self.job.get(), self.private.get(), self.player.get())
        prio = self.priority.get() if self.auto_prio.get() else None
        self.launching = True
        threading.Thread(target=self.launch_worker, args=(ids, fields, self.get_delay(), prio), daemon=True).start()

    def launch_wait(self, seconds, gen):
        # sleep that ends early (False) when Stop all was pressed
        end = time.time() + seconds
        while time.time() < end:
            if self.launch_gen != gen:
                return False
            time.sleep(0.2)
        return self.launch_gen == gen

    def launch_worker(self, ids, fields, delay, prio):
        gen = self.launch_gen
        names = {a["id"]: a["name"] for a in self.accounts}
        try:
            try:
                apply_roblox_settings(self.settings.get("perf"))
            except Exception:
                pass
            params, desc, place = resolve_launch(*fields)
            if place:
                gname = game_name(place)
                if gname:
                    self.log("Game selected: %s (%s)." % (gname, place))
                if fields[0] == "server" and not fields[2].strip():
                    self.log("Server selected: %s" % params["gameId"])
                if place not in self.settings["recent_places"]:
                    self.settings["recent_places"] = ([place] + self.settings["recent_places"])[:15]
                    save_settings(self.settings)
                    self.q.put(lambda: self.place_box.configure(values=self.settings["recent_places"]))
            self.log("Launching %d account(s): %s" % (len(ids), desc))
            for n, uid in enumerate(ids):
                if self.launch_gen != gen:
                    self.log("Launch cancelled.")
                    break
                name = names.get(uid, uid)
                self.launch_one(uid, params, desc, prio, name, manual=True, gen=gen)
                if n < len(ids) - 1 and not self.launch_wait(delay, gen):
                    self.log("Launch cancelled.")
                    break
        except Exception as e:
            self.log("ERROR: %s" % e)
        finally:
            self.log("Launch sequence finished.")
            self.launching = False

    def on_main(self, fn, timeout=10):
        # run fn in the Tk thread and wait for its result (for worker threads that must read Tk variables)
        box, done = {}, threading.Event()

        def run():
            try:
                box["r"] = fn()
            except Exception as e:
                box["e"] = e
            finally:
                done.set()

        self.q.put(run)
        if not done.wait(timeout):
            raise RuntimeError("the manager window did not answer")
        if "e" in box:
            raise box["e"]
        return box.get("r")

    def remote_launch(self, ids, place=None):
        # the Discord "launch" command: like the Launch button, but without dialogs; returns the answer text
        if self.launching:
            return "A launch is already in progress."
        if not self.multi.active:
            return "Multi-instance is not active, new clients would close the old ones. Fix that in the manager first."

        def grab():
            return ((self.mode.get(), self.place.get(), self.job.get(), self.private.get(), self.player.get()),
                    self.priority.get() if self.auto_prio.get() else None, self.get_delay())

        fields, prio, delay = self.on_main(grab)
        if place:
            fields = ("game", place, "", "", "")
        elif fields[0] in ("game", "server"):
            try:
                parse_place(fields[1])
            except RuntimeError:
                return "The Launch tab has no Place ID, so add one to the command: `launch name 920587237`."
        self.launching = True
        threading.Thread(target=self.launch_worker, args=(ids, fields, delay, prio), daemon=True).start()
        names = ", ".join((self.find(u) or {}).get("name", u) for u in ids)
        return "Launching %d account(s): %s (%s)." % (
            len(ids), names, ("place %s" % place) if place else "as set on the Launch tab")

    def launch_prio_flags(self, prio):
        # priority class given to the client at creation: works even when Windows refuses changes afterwards
        pc = self.settings.get("perf") or {}
        flag = 0
        if pc.get("eff_on"):
            flag = PRIO_CLASS[PRIORITIES.get(pc.get("eff_prio", "Idle"), "Idle")]
        if pc.get("thr_on") and pc.get("thr_idle"):
            flag = PRIO_CLASS["Idle"]
        if not flag and prio:
            flag = PRIO_CLASS.get(PRIORITIES.get(prio, "Normal"), 0)
        return flag if flag in (0x40, 0x4000, 0x8000) else 0

    def launch_one(self, uid, params, desc, prio, name=None, manual=False, gen=None):
        # Starts one account (used by the Launch tab and by the auto-relaunch watcher). Runs in a worker thread.
        o = self.opts
        name = name or (self.find(uid) or {}).get("name", uid)
        try:
            if manual:
                self.relaunch_count.pop(uid, None)
            if o.get("close_prev"):
                old = self.procs.get(uid)
                if old is not None and old.poll() is None:
                    self.log("[%s] closing its previous window" % name)
                    old.terminate()
                    time.sleep(1.5)
                    self.q.put(lambda u=uid: self.stop_uid(u, keep_wanted=True))
                    time.sleep(0.5)
            cap = int(o.get("max_windows") or 0)
            if cap and len(list_roblox_pids()) >= cap:
                self.log("[%s] NOT launched: the limit of %d window(s) is reached." % (name, cap))
                return False
            cookie = load_cookie(uid)
            if o.get("refresh_cookie"):
                try:
                    new = refresh_cookie(cookie)
                    save_cookie(uid, new)
                    cookie = new
                    self.log("[%s] cookie refreshed" % name)
                except Exception as e:
                    self.log("[%s] cookie refresh failed (%s), using the saved one" % (name, e))
            if gen is not None and self.launch_gen != gen:
                return False
            self.log("[%s] requesting login ticket..." % name)
            known = list_roblox_pids()
            method, proc = launch_account(cookie, params, o.get("launch_method", "exe"), self.launch_prio_flags(prio))
            self.log("[%s] Roblox is starting (%s)" % (name, desc))
            if proc is None:
                end = time.time() + 45
                while time.time() < end and proc is None:
                    taken = {getattr(x, "pid", None) for x in list(self.procs.values())}
                    new = list_roblox_pids() - known - taken
                    if new:
                        proc = PidProc(min(new))
                    else:
                        time.sleep(1)
            if proc is not None and gen is not None and self.launch_gen != gen:
                try:
                    proc.terminate()
                except Exception:
                    pass
                self.log("[%s] launch cancelled" % name)
                return False
            if proc is not None:
                self.log("[%s] started (PID %d)" % (name, proc.pid))
                self.q.put(lambda u=uid, p=proc: self.register_proc(u, p, (params, desc, prio)))
                if prio:
                    set_priority([proc.pid], prio)
                try:
                    self.throttle_tick()        # efficiency / low-load mode from the first second
                except Exception:
                    pass
            else:
                self.log("[%s] started, but its window was not found (not tracked)" % name)
            self.notgame[uid] = 0
            self.q.put(lambda u=uid: self.mark_used(u))
            return True
        except Exception as e:
            self.log("[%s] ERROR: %s" % (name, e))
            time.sleep(2)
            return False

    def watch_loop(self):
        last = 0.0
        while not self.stopping:
            time.sleep(1)
            try:
                o = self.opts
                now = time.time()
                for uid, p in list(self.procs.items()):
                    if p.poll() is None and now - self.started.get(uid, now) > 300:
                        self.relaunch_count.pop(uid, None)   # it lived long enough: not a crash loop
                if not o.get("relaunch") or self.launching or now - last < o.get("watch_every", 60):
                    continue
                last = now
                for uid, (params, desc, prio) in list(self.wanted.items()):
                    p = self.procs.get(uid)
                    alive = p is not None and p.poll() is None
                    reason = None
                    if not alive:
                        reason = "its window disappeared"
                    elif o.get("relaunch_left") and self.notgame.get(uid, 0) >= 2 and now - self.started.get(uid, now) > 120:
                        reason = "it left the game"
                    if not reason:
                        continue
                    name = (self.find(uid) or {}).get("name", uid)
                    n = self.relaunch_count.get(uid, 0)
                    if o.get("crash_breaker") and n >= o.get("give_up", 3):
                        self.log("[%s] crash breaker: %d relaunches in a row failed, giving up." % (name, n))
                        self.wanted.pop(uid, None)
                        continue
                    self.relaunch_count[uid] = n + 1
                    self.log("[%s] %s - relaunching (try %d)" % (name, reason, n + 1))
                    self.launching = True
                    try:
                        if alive:
                            p.terminate()
                            time.sleep(1.5)
                        self.q.put(lambda u=uid: self.stop_uid(u, keep_wanted=True))
                        time.sleep(1)
                        self.launch_one(uid, params, desc, prio, name)
                    finally:
                        self.launching = False
                    time.sleep(5)
            except Exception as e:
                self.log("Watcher error: %s" % e)

    def startup_check(self):
        bad, total = [], 0
        for a in list(self.accounts):
            if self.stopping:
                return
            uid = a["id"]
            total += 1
            try:
                get_user_full(load_cookie(uid))
                self.q.put(lambda u=uid: (self.invalid.discard(u), self.update_row(u)))
            except RuntimeError as e:
                if re.match(r"HTTP 40[13]", str(e)):
                    bad.append(a["name"])
                    self.q.put(lambda u=uid: (self.invalid.add(u), self.update_row(u)))
            except requests.RequestException:
                pass  # no internet right now: say nothing
            except Exception:
                bad.append(a["name"])
                self.q.put(lambda u=uid: (self.invalid.add(u), self.update_row(u)))
        if bad:
            self.log("Roblox signed out %d of %d saved login(s) since last time: %s" % (len(bad), total, ", ".join(bad)))
        elif total:
            self.log("All %d saved login(s) are still valid." % total)

    def register_proc(self, uid, proc, wanted=None):
        self.procs[uid] = proc
        self.started[uid] = time.time()
        if wanted:
            self.wanted[uid] = wanted
        self.update_row(uid)

    def mark_used(self, uid):
        a = self.find(uid)
        if a:
            a["last_used"] = time.time()
            save_accounts(self.accounts)
            self.update_row(uid)

    def stop_uid(self, uid, keep_wanted=False):
        if not keep_wanted:
            self.wanted.pop(uid, None)
        p = self.procs.pop(uid, None)
        self.started.pop(uid, None)
        a = self.find(uid)
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except Exception:
                pass
            self.log("[%s] stopped" % (a["name"] if a else uid))
        self.update_row(uid)

    def stop_selected(self):
        if not self.sel:
            self.log("Select accounts on the left first.")
            return
        for uid in list(self.sel):
            self.stop_uid(uid)

    def stop_all(self):
        self.launch_gen += 1          # cancels every launch sequence that is still starting accounts
        kill_roblox()
        self.wanted.clear()
        self.procs.clear()
        self.started.clear()
        self.log("All Roblox clients stopped.")
        for uid in list(self.rows):
            self.update_row(uid)


def relaunch_as_admin():
    # True when an elevated copy was started (the caller then exits); False when refused or not possible
    try:
        sh = ctypes.windll.shell32
        sh.ShellExecuteW.restype = ctypes.c_void_p
        params = "" if getattr(sys, "frozen", False) else '"%s"' % os.path.abspath(__file__)
        r = sh.ShellExecuteW(None, "runas", sys.executable, params, BASE_DIR, 1)
        return (r or 0) > 32
    except Exception:
        return False


def spawn_multi_holder():
    # hidden background copy of this script that keeps the Roblox singleton objects alive after the app is closed
    exe = sys.executable
    if getattr(sys, "frozen", False):
        cmd = [exe, "--holder"]
    else:
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.isfile(w):
            exe = w
        cmd = [exe, os.path.abspath(__file__), "--holder"]
    subprocess.Popen(cmd, creationflags=0x00000008 | 0x00000200, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)


def multi_holder():
    quit_evt = K32.CreateEventW(None, True, False, "RobloxMultiManagerQuit")
    lock = K32.CreateMutexW(None, False, "RobloxMultiManagerLock")
    if K32.WaitForSingleObject(lock, 20000) not in (0, 0x80):   # wait until the closing app has exited
        return
    m = Multi()
    m.mutex = K32.CreateMutexW(None, True, "ROBLOX_singletonMutex")
    m.event = K32.CreateEventW(None, True, False, "ROBLOX_singletonEvent")
    m.lock_cookies()
    idle_since = None
    try:
        # a new app instance sets the quit event; no clients for 2 minutes also ends the holder
        while K32.WaitForSingleObject(quit_evt, 1000) != 0:
            if list_roblox_pids():
                idle_since = None
            elif idle_since is None:
                idle_since = time.time()
            elif time.time() - idle_since > 120:
                break
    finally:
        m.stop()


if __name__ == "__main__":
    if getattr(sys, "frozen", False):
        # child processes (holder, login window) must unpack their own temp dir, else the parent cannot delete its own
        os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    if len(sys.argv) > 1 and sys.argv[1] == "--holder":
        multi_holder()
        sys.exit(0)
    if len(sys.argv) > 4 and sys.argv[1] == "--cleaner":
        cleaner_server(int(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
        sys.exit(0)
    if len(sys.argv) > 2 and sys.argv[1] == "--login":
        login_window(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
        sys.exit(0)
    if (not is_admin() and "--no-admin" not in sys.argv
            and (load_settings().get("opts") or {}).get("run_as_admin", True) and relaunch_as_admin()):
        sys.exit(0)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    os.makedirs(COOKIES_DIR, exist_ok=True)
    try:
        _quit_evt, _lock = take_over_previous()
    except RuntimeError as e:
        hidden = tk.Tk()
        hidden.withdraw()
        messagebox.showerror(APP_TITLE, str(e))
        sys.exit(1)
    tk_root = tk.Tk()
    app = App(tk_root, _quit_evt)
    tk_root.mainloop()
    if app.upd_restart:
        args = [a for a in sys.argv[1:] if a == "--no-admin"]
        subprocess.Popen([sys.executable] + args, cwd=BASE_DIR)
