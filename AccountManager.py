# Account Manager on PySide6. Run: py am_qt.py
import functools
import html
import hashlib
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import json
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut, QLinearGradient, QRadialGradient, QBrush, QColor, QCursor, QFont, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QBoxLayout, QSlider,
                               QAbstractSpinBox, QAbstractItemView, QApplication, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QInputDialog, QLayout, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QTabBar,
                               QPlainTextEdit, QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
                               QLabel, QSplitter, QFileDialog, QFrame, QGridLayout, QSizePolicy, QRadioButton, QScrollArea, QStyledItemDelegate,
                               QCheckBox, QColorDialog, QMenu, QStyle, QSystemTrayIcon, QSpinBox, QTabWidget, QButtonGroup, QToolButton, QScrollBar, QHeaderView)

import calendar
import ctypes
from ctypes import wintypes
import base64
import datetime as _dt
import math
import queue
import random
import socket
import io
import traceback
import urllib.parse
import uuid
import requests

# ===================== logic (no interface) =====================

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


COOKIES_DIR = os.path.join(APP_DIR, "cookies")


ACCOUNTS_FILE = os.path.join(APP_DIR, "accounts.json")


LOGIN_LOG = os.path.join(APP_DIR, "login_error.log")


APP_VERSION = "1.1.4"    # raised by build_release.py
APP_DATE = "24.12.2026"    # release date, set by build_release.py


SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")


STATS_FILE = os.path.join(APP_DIR, "sessions.json")
CLIENTS_FILE = os.path.join(APP_DIR, "clients.json")


PRESET_IMG_DIR = os.path.join(APP_DIR, "preset_images")


ROBLOX_EXE = "RobloxPlayerBeta.exe"


FG_DIM = "#8a91a6"


ACCENT = "#8b5cf6"


ACCENT_TXT = "#c4b5fd"


GREEN = "#35c46f"


BLUE = "#6ea8ff"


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


ADOPTED = []    # singleton handles taken over from the previous manager or its helper


def adopt_singletons():
    # call BEFORE the previous copy is closed, so the Roblox singleton objects never disappear
    k = ctypes.windll.kernel32
    k.OpenEventW.restype = ctypes.c_void_p
    mark = k.OpenEventW(0x00100000, False, "RobloxMultiManagerOwner")
    if mark:
        ADOPTED.extend([mark, K32.CreateMutexW(None, False, "ROBLOX_singletonMutex"),
                        K32.CreateEventW(None, True, False, "ROBLOX_singletonEvent")])


class Multi:
    # Owns Roblox singleton objects; active only if nobody else (a running Roblox) owned them first
    def __init__(self):
        self.mutex = None
        self.event = None
        self.cookie_lock = None
        self.mark = None    # tells the next copy that the singletons are ours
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
        self.active = bool(self.mutex) and (not already or bool(ADOPTED))
        if self.active:
            self.mark = K32.CreateEventW(None, True, False, "RobloxMultiManagerOwner")
            while ADOPTED:
                K32.CloseHandle(ADOPTED.pop())
            self.lock_cookies()
        else:
            self.stop()
        return self.active

    def stop(self):
        for h in (self.mutex, self.event, self.cookie_lock, self.mark):
            if h:
                K32.CloseHandle(h)
        self.mutex = None
        self.event = None
        self.cookie_lock = None
        self.mark = None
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


PRIORITIES = {"Idle": "Idle", "Below normal": "BelowNormal", "Normal": "Normal", "Above normal": "AboveNormal"}


DEFAULT_SETTINGS = {
    "opts": {},
    "delay": 8, "recent_places": [], "presets": [], "priority": "Normal",
    "auto_priority": False, "antiafk": False, "afk_minutes": 10, "columns": 3,
    "accent": "#8b5cf6",
}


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


# ---------------------------------------------------------------- live window preview (Monitor tab)
MON_PREV_W, MON_PREV_H = 560, 315   # preview area inside a monitor card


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
    "size_mode": "fit", "w": 640, "h": 360, "snap_size": True,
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


def custom_grid(aw, ah, cfg):
    # -> (cols, rows, w, h) for the custom size; snapping resizes cells so the grid has no leftover space
    w, h, gap = max(1, cfg["w"]), max(1, cfg["h"]), cfg["gap"]
    snap = cfg.get("snap_size", True)
    extra = 0.5 if snap else 0.0
    cols = cfg["cols"] or max(1, int((aw + gap) / float(w + gap) + extra))
    rows = max(1, int((ah + gap) / float(h + gap) + extra))
    if snap:
        w = max(1, (aw - gap * (cols - 1)) / float(cols))
        h = max(1, (ah - gap * (rows - 1)) / float(rows))
    return cols, rows, w, h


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
        cols, _rows, w, h = custom_grid(aw, ah, cfg)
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


def subtract_rect(a, b):
    # parts of rectangle a (l, t, r, b) that rectangle b does not cover
    l, t, r, bt = a
    x1, y1, x2, y2 = max(l, b[0]), max(t, b[1]), min(r, b[2]), min(bt, b[3])
    if x1 >= x2 or y1 >= y2:
        return [a]
    parts = [(l, t, r, y1), (l, y2, r, bt), (l, y1, x1, y2), (x2, y1, r, y2)]
    return [p for p in parts if p[2] - p[0] > 2 and p[3] - p[1] > 2]    # 1-2 px slivers do not count


def visible_rect(hwnd):
    # window frame without the invisible resize borders
    rc = wintypes.RECT()
    dwm = ctypes.windll.dwmapi
    if dwm.DwmGetWindowAttribute(_VP(hwnd), 9, ctypes.byref(rc), ctypes.sizeof(rc)) != 0:
        _WU.GetWindowRect(hwnd, ctypes.byref(rc))
    return rc.left, rc.top, rc.right, rc.bottom


def is_solid_window(hwnd):
    # only a window that really hides what is under it counts (no overlays, hidden or see-through windows)
    u = ctypes.windll.user32
    if not u.IsWindowVisible(_VP(hwnd)) or _WU.IsIconic(hwnd):
        return False
    cloaked = wintypes.DWORD()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(_VP(hwnd), 14, ctypes.byref(cloaked), 4)
    ex = _WU.GetWindowLongW(hwnd, -20) & 0xFFFFFFFF
    if cloaked.value or ex & 0x20:                    # WS_EX_TRANSPARENT
        return False
    if ex & 0x80000:                                  # WS_EX_LAYERED
        key, alpha, flags = wintypes.DWORD(), ctypes.c_ubyte(), wintypes.DWORD()
        if not u.GetLayeredWindowAttributes(_VP(hwnd), ctypes.byref(key), ctypes.byref(alpha), ctypes.byref(flags)):
            return False
        if flags.value & 1 or (flags.value & 2 and alpha.value < 255):
            return False
    return True


def on_screen(rect):
    # the part of rect that is inside the desktop (all monitors)
    m = ctypes.windll.user32.GetSystemMetrics
    x, y = m(76), m(77)
    return (max(rect[0], x), max(rect[1], y), min(rect[2], x + m(78)), min(rect[3], y + m(79)))


def rect_is_hidden(rect, windows):
    left = [rect]
    for h in windows:
        if not left:
            break
        if _WU.IsWindow(h) and is_solid_window(h):
            cover = visible_rect(h)
            left = [p for a in left for p in subtract_rect(a, cover)]
    return not left


# Alt+Tab, Task View and the desktop fill the screen too, but they are not applications
SHELL_CLASSES = {"XamlExplorerHostIslandWindow", "MultitaskingViewFrame", "TaskSwitcherWnd",
                 "TaskSwitcherOverlayWnd", "ForegroundStaging", "Progman", "WorkerW"}


def alt_tab_active():
    if _WU.GetAsyncKeyState(0x12) & 0x8000:           # Alt is held down
        return True
    fg = _WU.GetForegroundWindow()
    if not fg:
        return False
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(_VP(fg), buf, 256)
    return buf.value in SHELL_CLASSES - {"Progman", "WorkerW"}


def is_fullscreen_app(hwnd, roblox_pids):
    # a non-Roblox window that is maximized or full screen on one of the monitors
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(_VP(hwnd), buf, 256)
    if buf.value in SHELL_CLASSES:
        return False
    pid = wintypes.DWORD(0)
    _WU.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value in roblox_pids or not is_solid_window(hwnd):
        return False
    l, t, r, b = visible_rect(hwnd)
    for m in list_monitors():
        wl, wt, wr, wb = m["work"]
        if l <= wl + 2 and t <= wt + 2 and r >= wr - 2 and b >= wb - 2:
            return True
    return False


def window_covers(hwnd, roblox_pids, ignore=()):
    # -> (rect, windows above it) when hwnd is COMPLETELY hidden, otherwise None
    u = ctypes.windll.user32
    u.GetWindow.restype = _VP
    rect = on_screen(visible_rect(hwnd))
    if rect[2] <= rect[0] or rect[3] <= rect[1]:
        return None
    above, h = [], u.GetWindow(_VP(hwnd), 3)          # GW_HWNDPREV: the next window up
    while h and len(above) < 2000:
        if (h not in ignore and is_fullscreen_app(h, roblox_pids)
                and subtract_rect(rect, visible_rect(h)) != [rect]):
            above.append(h)
        h = u.GetWindow(_VP(h), 3)
    return (rect, set(above)) if rect_is_hidden(rect, above) else None


def show_again(hwnd):
    # restore without taking the focus; stays under the active window if that one overlaps it
    u = ctypes.windll.user32
    _WU.ShowWindow(hwnd, 4)                           # SW_SHOWNOACTIVATE
    fg = _WU.GetForegroundWindow()
    rect = visible_rect(hwnd)
    flags = 0x0001 | 0x0002 | 0x0010                  # NOSIZE | NOMOVE | NOACTIVATE
    if fg and fg != hwnd and is_solid_window(fg) and subtract_rect(rect, visible_rect(fg)) != [rect]:
        u.SetWindowPos(_VP(hwnd), _VP(fg), 0, 0, 0, 0, flags)
    else:
        u.SetWindowPos(_VP(hwnd), _VP(-1), 0, 0, 0, 0, flags)
        u.SetWindowPos(_VP(hwnd), _VP(-2), 0, 0, 0, 0, flags)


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
    throttle.touched.difference_update(alive)
    for pid in alive:
        throttle.done.pop(pid, None)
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


def process_born(pid):
    # start time of a process (unix time) or None; together with the PID it identifies one client
    if psutil:
        try:
            return psutil.Process(pid).create_time()
        except Exception:
            return None
    h = K32.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    t = [wintypes.FILETIME() for _ in range(4)]
    ok = ctypes.windll.kernel32.GetProcessTimes(_VP(h), *[ctypes.byref(x) for x in t])
    K32.CloseHandle(h)
    return ((t[0].dwHighDateTime << 32) + t[0].dwLowDateTime) / 1e7 - 11644473600 if ok else None


def accounts_from_logs(born):
    # {pid: start time} -> {pid: user id}, read from the Roblox log that was opened right after the process started
    logs = []
    for path in glob.glob(os.path.join(glob.escape(os.environ.get("LOCALAPPDATA", "")), "Roblox", "logs", "*_Player_*.log")):
        m = re.search(r"_(\d{8}T\d{6})Z_Player_", os.path.basename(path))
        if m and "CrashHandler" not in path:
            logs.append((calendar.timegm(time.strptime(m.group(1), "%Y%m%dT%H%M%S")), path))
    found = {}
    for pid, start in born.items():
        near = [path for t, path in logs if -2 <= t - start <= 30]
        others = [p for p, b in born.items() if p != pid and abs(b - start) <= 32]
        if len(near) != 1 or others:    # never guess between two clients started together
            continue
        try:
            with open(near[0], "r", encoding="utf-8", errors="replace") as f:
                ids = re.findall(r"\buserid:(\d+)", f.read(8 * 1024 * 1024), re.I)
        except OSError:
            continue
        if ids:
            found[pid] = int(ids[-1])
    return found


def client_disconnected(pid):
    # True when the client's own Roblox log shows a disconnect with no game join after it
    born = process_born(pid)
    if born is None:
        return False
    logs = []
    folder = os.path.join(glob.escape(os.environ.get("LOCALAPPDATA", "")), "Roblox", "logs")
    for path in glob.glob(os.path.join(folder, "*_Player_*.log")):
        m = re.search(r"_(\d{8}T\d{6})Z_Player_", os.path.basename(path))
        if m and "CrashHandler" not in path:
            if -2 <= calendar.timegm(time.strptime(m.group(1), "%Y%m%dT%H%M%S")) - born <= 6:
                logs.append(path)
    if len(logs) != 1:    # never guess which log belongs to the client
        return False
    try:
        with open(logs[0], "rb") as f:
            f.seek(max(0, os.path.getsize(logs[0]) - 4 * 1024 * 1024))
            data = f.read()
    except OSError:
        return False
    lost = max(data.rfind(mark) for mark in (
        b"Sending disconnect with reason", b"Disconnection Notification", b"Connection lost"))
    return lost > data.rfind(b"! Joining game")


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


ACCENTS = ["#8b5cf6", "#5b8cff", "#2fb6a7", "#34c76b", "#f0a73a", "#f0703c", "#ec5a78", "#e5484d", "#22b8e8"]


def _rgb(c):
    if isinstance(c, str):
        c = c.lstrip("#")
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    return tuple(c)


def mix(a, b, t):
    ra, rb = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(ra[i] + (rb[i] - ra[i]) * t))) for i in range(3))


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
    ready = K32.CreateEventW(None, True, False, "RobloxMultiManagerHolderReady")
    ctypes.windll.kernel32.ResetEvent(_VP(ready))
    subprocess.Popen(cmd, creationflags=0x00000008 | 0x00000200, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    K32.WaitForSingleObject(ready, 20000)    # do not let go until the helper holds the objects
    K32.CloseHandle(ready)


def multi_holder():
    quit_evt = K32.CreateEventW(None, True, False, "RobloxMultiManagerQuit")
    lock = K32.CreateMutexW(None, False, "RobloxMultiManagerLock")
    m = Multi()
    m.mutex = K32.CreateMutexW(None, False, "ROBLOX_singletonMutex")
    m.event = K32.CreateEventW(None, True, False, "ROBLOX_singletonEvent")
    m.mark = K32.CreateEventW(None, True, False, "RobloxMultiManagerOwner")
    ready = K32.CreateEventW(None, True, False, "RobloxMultiManagerHolderReady")
    ctypes.windll.kernel32.SetEvent(_VP(ready))
    if K32.WaitForSingleObject(lock, 30000) not in (0, 0x80):   # wait until the closing app has exited
        return
    K32.WaitForSingleObject(m.mutex, 0)    # take over the ownership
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
            cols, rows, w, h = custom_grid(aw, ah, cfg)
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
    except (KeyError, IndexError, AttributeError, ZeroDivisionError):
        return []


# ---- custom FastFlags (a JSON text box in the Preferences tab)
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


def flag_text(v):
    return ("True" if v else "False") if isinstance(v, bool) else str(v)


def flags_clean(data):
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
            v = parse_flag_value(v)
        out[k] = v
    return out, bad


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


def dated(version, date):
    return "%s (%s)" % (version, date) if date else str(version)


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


def pick_free_cells(area, cfg, busy, count):
    # custom size: cells for `count` windows, least covered by the `busy` rects (x, y, w, h) first
    l, t, r, b = area
    m, gap = cfg["margin"], cfg["gap"]
    aw, ah = max(1, r - l - 2 * m), max(1, b - t - 2 * m)
    cols, rows, _w, _h = custom_grid(aw, ah, cfg)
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


# ===================== interface =====================

STYLE = """
/* Account Manager — unified dark desktop design */
* { outline: none; }
QWidget {
    color: #E8EAF2;
    font: 9pt "Segoe UI";
    selection-background-color: #6D4AE6;
    selection-color: #FFFFFF;
}
QWidget#root { background: #0B0D13; }
QLabel, QCheckBox, QRadioButton { background: transparent; }
QLabel#title { font: 21pt "Segoe UI Semibold"; color: #F7F7FB; }
QLabel#section {
    color: #C4B5FD; font: 10pt "Segoe UI Semibold";
    border-left: 3px solid #8B5CF6; padding-left: 10px;
}
QLabel#dim, QLabel#subtitle { color: #8991A3; font-size: 8pt; }
QLabel#hint { color: #8991A3; font-size: 8pt; padding: 0 0 6px 22px; }
QLabel#sectiontext { font: 10pt "Segoe UI Semibold"; color: #E8EAF2; }
QLabel#info { border: 1px solid #596176; border-radius: 8px; color: #A7AFC0; font: bold 8pt "Segoe UI"; }

/* Buttons */
QPushButton {
    background: #242B39; color: #E8EAF2;
    border: 1px solid #343C4D; border-radius: 10px;
    padding: 8px 14px; min-height: 19px; font-weight: 600;
}
QPushButton:hover { background: #2B3240; border-color: #6550A8; }
QPushButton:pressed { background: #151923; }
QPushButton:disabled { color: #596174; background: #151923; border-color: #222834; }
QPushButton#accent {
    background: #7048D8; border: 1px solid #8B6AE8;
    color: #FFFFFF; font-weight: 600;
}
QPushButton#accent:hover { background: #805BE6; border-color: #A18AF2; }
QPushButton#accent:disabled { color: #8f88a8; background: #2b2640; border-color: #3a3258; }
QPushButton#accent:pressed { background: #5D39BE; }
QPushButton#danger {
    background: #2A1B24; border: 1px solid #57303D; color: #F28A9A;
}
QPushButton#danger:hover { background: #3A202B; border-color: #A3445A; }
QPushButton#range {
    background: transparent; border: 1px solid transparent;
    color: #9299AA; padding: 4px 11px;
}
QPushButton#range:hover { background: #202633; color: #F4F4F8; }
QPushButton#range:checked { background: #2B2342; border-color: #59458D; color: #E8DFFF; }

/* Account toolbar: every control has the same height and corners */
QPushButton[bar="true"], QLineEdit[bar="true"], QComboBox[bar="true"] {
    min-height: 36px; max-height: 36px; padding-top: 0; padding-bottom: 0; border-radius: 9px;
}
QPushButton[bar="true"] { padding-left: 12px; padding-right: 12px; }

/* Inputs */
QLineEdit, QComboBox, QPlainTextEdit, QSpinBox {
    background: #10141D; color: #E8EAF2;
    border: 1px solid #2A3140; border-radius: 9px;
    padding: 9px 12px; min-height: 20px;
}
QComboBox { combobox-popup: 0; border-color: #343C4D; border-radius: 10px; padding: 9px 12px; }
QLineEdit:hover, QComboBox:hover, QSpinBox:hover { border-color: #414B60; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {
    border: 1px solid #8B5CF6; background: #121722;
}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled { color: #5E6677; }
QComboBox::drop-down {
    subcontrol-origin: padding; subcontrol-position: center right;
    width: 27px; border: none; background: transparent;
}
QComboBox::down-arrow { width: 10px; height: 10px; }
QComboBox QAbstractItemView {
    background: #171C27; color: #E8EAF2; border: 1px solid #343C4D;
    border-radius: 10px; outline: 0; padding: 4px;
}
QComboBoxPrivateContainer { background: transparent; border: none; }
QSpinBox { padding-right: 12px; }
QSpinBox#joined { border-top-right-radius: 0; border-bottom-right-radius: 0; }
QToolButton#unit {
    background: #1B202B; color: #A7AFC0; border: 1px solid #2A3140; border-left: none;
    border-radius: 0; border-top-right-radius: 9px; border-bottom-right-radius: 9px;
    padding: 0; min-height: 38px;
}
QToolButton#unit:hover { background: #242B39; color: #F4F4F8; }
QToolButton#unit::menu-indicator { image: none; width: 0; }
QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border; width: 18px; border: none; background: #202633;
}
QSpinBox::up-button { subcontrol-position: top right; border-top-right-radius: 7px; }
QSpinBox::down-button { subcontrol-position: bottom right; border-bottom-right-radius: 7px; }
QSpinBox::up-arrow, QSpinBox::down-arrow { width: 8px; height: 8px; }

/* Checkboxes and radio buttons */
QCheckBox, QRadioButton { spacing: 10px; }
QCheckBox { font-weight: 600; }
QCheckBox::indicator, QRadioButton::indicator, QListWidget::indicator {
    width: 16px; height: 16px; background: #111722;
    border: 1px solid #4A5365;
}
QCheckBox::indicator, QListWidget::indicator { border-radius: 5px; }
QRadioButton::indicator { border-radius: 8px; }
QCheckBox::indicator:checked, QListWidget::indicator:checked {
    background: #E8DFFF; border: 1px solid #E8DFFF;
}
QRadioButton::indicator:checked { background: #8B5CF6; border: 1px solid #B49AFF; }
QCheckBox::indicator:hover, QRadioButton::indicator:hover { border-color: #A78BFA; }
QCheckBox:disabled, QRadioButton:disabled { color: #596174; }

/* Main surfaces and cards */
QFrame#panel, QFrame#statcard, QFrame#card, QFrame#tile { background: transparent; border: 1px solid transparent; }
QFrame#statcard QLabel, QFrame#tile QLabel { background: transparent; border: none; }
QFrame#statcard QLabel#chip {
    background: #29213F; border: 1px solid #49366F; border-radius: 10px;
}
QLabel#chip {
    border-radius: 10px; background: #29213F; border: 1px solid #49366F;
    color: #C4B5FD; font: bold 11pt "Segoe UI";
}
QLabel#logo {
    border-radius: 12px; background: #7048D8; border: 1px solid #A78BFA;
    color: #FFFFFF; font: bold 14pt "Segoe UI";
}

/* Account list */
QWidget#panel QListWidget {
    background: #151A24; border: 1px solid #293242;
    border-radius: 12px; padding: 6px;
}
QWidget#panel QListWidget#accounts {
    background: transparent; border: none; padding: 0;
}
QListWidget { background: #151A24; border: 1px solid #293242; border-radius: 12px; padding: 6px; }
QListWidget::item { border: none; padding: 2px; }
QListWidget::item:selected { background: transparent; color: #FFFFFF; }

/* Navigation tabs — explicitly paint the bar, not the platform default */
QTabWidget { background: transparent; border: none; }
QTabWidget::pane { border: none; background: transparent; top: 0px; }
QWidget#panel QFrame#card QPlainTextEdit#log { border: none; }
QTabWidget::tab-bar { background: transparent; border: none; left: 0px; }
QTabBar { background: transparent; border: none; qproperty-drawBase: 0; }
QTabBar::tab {
    background: transparent; color: #9299A8;
    padding: 9px 13px; border: 1px solid transparent;
    border-radius: 8px; margin: 0px 3px 6px 0px;
    min-height: 22px; text-align: left;
}
QTabBar::tab:hover { background: #1A202B; color: #F1F1F5; }
QTabBar::tab:selected {
    color: #F0EAFE; background: #211B31;
    border: 1px solid #3B3054;
}
QTabBar::tab:disabled { color: #596174; }
QTabBar QToolButton { background: #171D28; color: #DDE1EA; border: 1px solid #293242; }
QToolButton#navtab { background: transparent; color: #9299A8; border: 1px solid transparent; border-radius: 8px; padding: 0px 13px; }
QToolButton#navtab:hover { background: #1A202B; color: #F1F1F5; }
QToolButton#navtab:checked { color: #F0EAFE; background: #211B31; border: 1px solid #3B3054; }
QToolButton#navarrow { padding: 0px; }
QToolButton#logtoggle { background: transparent; border: none; color: #8a91a6; padding: 2px 0px; }
QToolButton#logtoggle:hover { color: #F1F1F5; }

/* Tables, menus, progress */
QTableWidget { background: #151A24; border: 1px solid #293242; border-radius: 10px; gridline-color: #252D3B; }
QHeaderView::section { background: #1B2230; color: #AAB2C2; border: none; padding: 8px; }
QTableWidget::item:selected { background: #30264C; }
QMenu { background: #171D28; border: 1px solid #343C4D; border-radius: 9px; padding: 5px; }
QMenu::item { padding: 7px 22px; border-radius: 5px; }
QMenu::item:selected { background: #3B2C60; color: #FFFFFF; }
QProgressBar { background: #202633; border: none; border-radius: 5px; text-align: center; color: #FFFFFF; }
QProgressBar::chunk { background: #8B5CF6; border-radius: 5px; }
QToolTip { background: #2B303B; color: #F4F4F8; border: 1px solid #414858; padding: 7px 10px; }

/* Scrollbars and splitter */
QScrollBar:vertical { background: transparent; border: none; width: 10px; margin: 0; padding: 2px 3px; }
QScrollBar::handle:vertical { background: #6550A8; border: none; border-radius: 2px; min-height: 32px; }
QScrollBar:horizontal { background: transparent; border: none; height: 10px; margin: 0; padding: 3px 2px; }
QScrollBar::handle:horizontal { background: #6550A8; border: none; border-radius: 2px; min-width: 32px; }
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover { background: #A78BFA; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; border: none; background: transparent; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSplitter::handle { background: transparent; width: 8px; }
QDialog, QScrollArea, QScrollArea > QWidget > QWidget, QTabWidget > QStackedWidget > QWidget {
    background: #11151E;
}
QWidget#panel QLineEdit, QWidget#panel QComboBox, QWidget#panel QSpinBox { background: #10141D; }
/* The editor inside a spin box must not inherit the QLineEdit frame and padding */
QSpinBox QLineEdit, QSpinBox QLineEdit:hover, QSpinBox QLineEdit:focus, QWidget#panel QSpinBox QLineEdit {
    background: transparent; border: none; border-radius: 0; padding: 0; margin: 0; min-height: 0;
}
QWidget#panel QPlainTextEdit#log {
    background: #090C12; color: #DCE1EC; font: 9pt "Consolas";
    border: 1px solid #252C39; border-radius: 12px; padding: 10px;
}
QRadioButton { font-weight: 600; }

/* Remove native platform-colored frames and focus halos */
QWidget:focus { outline: none; }
QFrame { outline: none; }
QAbstractScrollArea, QAbstractItemView, QStackedWidget { background: transparent; }
QAbstractItemView { outline: none; border-color: #293242; }
QAbstractItemView::item:focus { outline: none; border: none; }
QHeaderView { background: #171D28; border: none; }
QHeaderView::section { background: #171D28; color: #9299A8; border: none; border-bottom: 1px solid #293242; padding: 8px 10px; }
QToolButton { color: #DDE1EA; background: #171D28; border: 1px solid #293242; border-radius: 7px; padding: 4px; }
QToolButton:hover { background: #202735; border-color: #414B60; }
QSplitter::handle:hover { background: #29213F; }
"""

@functools.lru_cache(maxsize=None)
@functools.lru_cache(maxsize=None)
def check_mark():
    # thin dark tick drawn once into a temp file: a style sheet can only take an image from a path
    path = os.path.join(tempfile.gettempdir(), "am_check_thin.png")
    img = QImage(14, 14, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#17141f"), 1.25, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolyline([QPointF(4, 7.2), QPointF(6.1, 9.2), QPointF(10.2, 4.9)])
    p.end()
    img.save(path)
    return path.replace("\\", "/")


@functools.lru_cache(maxsize=None)
@functools.lru_cache(maxsize=None)
def arrow_mark(up=False):
    path = os.path.join(tempfile.gettempdir(), "am_arrow_up.png" if up else "am_arrow.png")
    img = QImage(10, 10, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#8a91a6"), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    a, b = (6.8, 3.2) if up else (3.2, 6.8)
    p.drawPolyline([QPointF(1.5, a), QPointF(5, b), QPointF(8.5, a)])
    p.end()
    img.save(path)
    return path.replace("\\", "/")


def search_icon():
    img = QImage(32, 32, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#8a91a6"), 2.6, Qt.SolidLine, Qt.RoundCap))
    p.drawEllipse(QRectF(5, 5, 17, 17))
    p.drawLine(QPointF(20, 20), QPointF(27, 27))
    p.end()
    return QIcon(QPixmap.fromImage(img))


# Neutral colors of controls and cards, with the share of the accent mixed into each
TINTS = {
    # fields, dropdowns, checkboxes
    "#10141D": .10, "#121722": .14, "#111722": .14, "#2A3140": .38, "#414B60": .60, "#4A5365": .60,
    "#171C27": .12, "#343C4D": .40,
    # buttons
    "#1B202B": .18, "#242B39": .28, "#151923": .10, "#2B3240": .42, "#222834": .18, "#202633": .22,
    "#202735": .24, "#2b2640": .18, "#3a3258": .30,
    # badges and the round "i"
    "#596176": .65, "#A7AFC0": .45,
    # panels, cards, lists, tables, menus, tabs, scrollbars
    "#11151E": .05, "#252C39": .22, "#171D28": .09, "#293242": .28, "#151A24": .08, "#1B2230": .14,
    "#252D3B": .22, "#1A202B": .16, "#090C12": .05, "#343D4D": .45, "#515D72": .65,
}


def theme(a):
    s = STYLE + 'QSpinBox::up-arrow { image: url("%s"); } QSpinBox::down-arrow { image: url("%s"); }' % (
        arrow_mark(True), arrow_mark()) + 'QComboBox::down-arrow { image: url("%s"); }' % arrow_mark() + 'QComboBox::down-arrow:on { image: url("%s"); }' % arrow_mark(True) + 'QCheckBox::indicator:checked, QListWidget::indicator:checked { image: url("%s"); }' % check_mark()
    for old, new in (("#8B5CF6", a), ("#7048D8", mix(a, "#000000", 0.14)),
                     ("#805BE6", mix(a, "#ffffff", 0.08)), ("#5D39BE", mix(a, "#000000", 0.24)),
                     ("#A78BFA", mix(a, "#ffffff", 0.24)), ("#C4B5FD", mix(a, "#ffffff", 0.42)),
                     ("#29213F", mix("#171b24", a, 0.20)), ("#49366F", mix("#171b24", a, 0.45)),
                     ("#3B2C60", mix("#171b24", a, 0.35)),
                     ("#4e78db", mix(a, "#000000", 0.14)), ("#7ea5ff", mix(a, "#ffffff", 0.22)),
                     ("#84a8ff", mix(a, "#ffffff", 0.25)), ("#a9c0ff", mix(a, "#ffffff", 0.45)),
                     ("#24314f", mix("#171b24", a, 0.20)), ("#35508a", mix("#171b24", a, 0.45)),
                     ("#212b42", mix("#171b24", a, 0.14)), ("#2f4068", mix("#171b24", a, 0.30)),
                     ("#8B6AE8", mix(a, "#ffffff", 0.12)),
                     ("#A18AF2", mix(a, "#ffffff", 0.28)),
                     ("#6D4AE6", mix(a, "#000000", 0.14)),
                     ("#6550A8", mix("#171b24", a, 0.65)),
                     ("#59458D", mix("#171b24", a, 0.55)),
                     ("#49347B", mix("#171b24", a, 0.45)),
                     ("#3D3659", mix("#171b24", a, 0.30)),
                     ("#3B3054", mix("#171b24", a, 0.28)),
                     ("#30264C", mix("#171b24", a, 0.25)),
                     ("#2B2342", mix("#171b24", a, 0.20)),
                     ("#211B31", mix("#171b24", a, 0.12)),
                     ("#E8DFFF", mix(a, "#ffffff", 0.82)),
                     ("#F0EAFE", mix(a, "#ffffff", 0.90)),
                     ("#B49AFF", mix(a, "#ffffff", 0.28)),
                     ("#5b8cff", a)):
        s = s.replace(old, new)
    s += glass_sheet(a)
    for old, amount in TINTS.items():
        s = s.replace(old, mix(old, a, amount))
    return s


# name, title, accent, wallpaper gradient (dark, mid, light)
THEMES = [
    ("midnight", "Midnight", "#8b5cf6", ("#04021a", "#260a80", "#5a16e8")),
    ("sunset", "Sunset", "#f0703c", ("#3a0f1f", "#b8392f", "#f79a4b")),
    ("forest", "Forest", "#2fbf71", ("#06201a", "#0f6b45", "#46c27a")),
    ("ocean", "Ocean", "#22a7f0", ("#041a38", "#0a5bb5", "#2bc4f0")),
    ("purple", "Purple Dream", "#a855f7", ("#1b0a33", "#6a1fb0", "#c26bf2")),
    ("neon", "Neon", "#f0435f", ("#161a4a", "#c22650", "#2f7df0")),
    ("mono", "Monochrome", "#9aa0ad", ("#0c0d10", "#3b3e46", "#a3a7b0")),
]
LOOK_DEFAULTS = {"theme": "", "background": "theme", "image": "", "dim": 0, "glass": 72, "intensity": 100}


def load_look():
    data = load_settings()
    look = dict(LOOK_DEFAULTS, **(data.get("look") or {}))
    look["base"] = str(data.get("accent") or THEMES[0][2])
    if not look["theme"]:
        look["theme"] = "midnight" if look["base"].lower() == THEMES[0][2] else "custom"
    return look


def shade_accent(color, intensity):
    # intensity 100 keeps the picked color, lower values fade it towards gray
    c = QColor(color)
    gray = QColor(c.lightness(), c.lightness(), c.lightness()).name()
    return mix(gray, c.name(), max(0, min(100, intensity)) / 100)


def glass_sheet(accent):
    a = round(LOOK.get("glass", 72) * 2.55)
    field = min(255, a + 30)

    def rgb(color):
        return "%d,%d,%d" % _rgb(mix(color, accent, TINTS[color]))

    return """
QWidget#root QScrollArea, QWidget#root QScrollArea > QWidget > QWidget,
QWidget#root QTabWidget > QStackedWidget > QWidget { background: transparent; }
QPushButton { background: rgba(%(button)s,%(f)d); }
QLineEdit, QComboBox, QSpinBox, QWidget#panel QLineEdit, QWidget#panel QComboBox,
QWidget#panel QSpinBox { background: rgba(%(field)s,%(f)d); }
QListWidget, QWidget#panel QListWidget, QTableWidget { background: rgba(%(list)s,%(a)d); }
QWidget#panel QPlainTextEdit#log { background: rgba(%(log)s,%(f)d); }
QHeaderView, QHeaderView::section { background: rgba(%(card)s,%(f)d); }
""" % {"edge": "%d,%d,%d" % _rgb(accent), "a": a, "f": field, "panel": rgb("#11151E"), "card": rgb("#171D28"),
       "button": rgb("#242B39"), "field": rgb("#10141D"), "list": rgb("#151A24"), "log": rgb("#090C12")}


def glass(color):
    # card color for the painted delegates, with the chosen panel opacity
    c = QColor(color)
    c.setAlpha(round(LOOK.get("glass", 72) * 2.55))
    return c


def paint_wallpaper(p, w, h, colors):
    # dark base with soft ribbons that glow along their edges; coordinates are fractions of the size
    dark, mid, light = (QColor(c) for c in colors)

    def tone(color, alpha):
        c = QColor(color)
        c.setAlpha(alpha)
        return c

    def curve(start, *parts):
        path = QPainterPath(QPointF(start[0] * w, start[1] * h))
        for c1x, c1y, c2x, c2y, x, y in parts:
            path.cubicTo(c1x * w, c1y * h, c2x * w, c2y * h, x * w, y * h)
        return path

    def glow(path, cx, cy, radius, alpha):
        g = QRadialGradient(cx * w, cy * h, radius * w)
        g.setColorAt(0, tone(light, alpha))
        g.setColorAt(0.35, tone(mid, round(alpha * 0.65)))
        g.setColorAt(1, tone(mid, round(alpha * 0.12)))
        p.fillPath(path, g)

    def edge(path, x1, x2, alpha):
        # the line is invisible at x1 and brightest at x2
        g = QLinearGradient(x1 * w, 0, x2 * w, 0)
        g.setColorAt(0, tone(light, 0))
        g.setColorAt(1, tone(light.lighter(125), alpha))
        p.strokePath(path, QPen(QBrush(g), max(1.0, h / 520)))

    base = QLinearGradient(0, 0, 0, h)
    base.setColorAt(0, dark)
    base.setColorAt(0.55, dark)
    base.setColorAt(1, QColor(mix(dark.name(), mid.name(), 0.22)))
    p.fillRect(QRectF(0, 0, w, h), base)

    top = ((0.40, 0.25, 0.60, 0.24, 0.81, 0.0),)
    area = curve((0.22, 0.14), *top)
    area.lineTo(w, 0)
    area.lineTo(w, h * 0.55)
    area.closeSubpath()
    glow(area, 0.86, -0.04, 0.34, 210)
    edge(curve((0.22, 0.14), *top), 0.28, 0.82, 190)

    back = ((0.52, 0.70, 0.66, 0.70, 0.80, 0.66), (0.88, 0.63, 0.94, 0.57, 1.0, 0.54))
    area = curve((0.38, 0.63), *back)
    area.lineTo(w, h)
    area.lineTo(w * 0.38, h)
    area.closeSubpath()
    glow(area, 1.02, 0.55, 0.45, 80)
    edge(curve((0.38, 0.63), *back), 0.5, 1.0, 70)

    upper = ((0.11, 0.59, 0.26, 0.575, 0.40, 0.615), (0.50, 0.645, 0.56, 0.68, 0.66, 0.68))
    ribbon = curve((0.0, 0.685), *upper)
    for c1x, c1y, c2x, c2y, x, y in ((0.52, 0.75, 0.42, 0.81, 0.30, 0.838), (0.18, 0.825, 0.08, 0.875, 0.0, 0.93)):
        ribbon.cubicTo(c1x * w, c1y * h, c2x * w, c2y * h, x * w, y * h)
    ribbon.closeSubpath()
    glow(ribbon, -0.02, 0.70, 0.55, 225)
    edge(curve((0.0, 0.685), *upper), 0.55, 0.0, 170)

    top = ((0.48, 0.81, 0.66, 0.66, 0.82, 0.663), (0.89, 0.663, 0.95, 0.69, 1.0, 0.712))
    lens = curve((0.30, 0.838), *top)
    for c1x, c1y, c2x, c2y, x, y in ((0.93, 0.87, 0.84, 0.94, 0.73, 0.94), (0.58, 0.94, 0.45, 0.855, 0.30, 0.838)):
        lens.cubicTo(c1x * w, c1y * h, c2x * w, c2y * h, x * w, y * h)
    lens.closeSubpath()
    glow(lens, 1.04, 0.73, 0.58, 240)
    edge(curve((0.30, 0.838), *top), 0.42, 1.0, 210)


def wallpaper_colors(name, accent):
    for key, _title, _accent, colors in THEMES:
        if key == name:
            return colors
    return (mix("#020206", accent, 0.09), mix("#020206", accent, 0.50), accent)


class ThemeTile(QAbstractButton):
    def __init__(self, key, title, colors):
        super().__init__()
        self.key, self.title, self.colors = key, title, colors
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(92, 82)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        card = QRectF(2, 2, self.width() - 4, 56)
        clip = QPainterPath()
        clip.addRoundedRect(card, 10, 10)
        p.save()
        p.setClipPath(clip)
        p.translate(card.topLeft())
        paint_wallpaper(p, card.width(), card.height(), self.colors)
        p.restore()
        on = self.isChecked()
        p.setBrush(Qt.NoBrush)
        edge = QColor(mix(accent_color(), "#ffffff", 0.45)) if on else QColor(255, 255, 255, 90 if self.underMouse() else 35)
        p.setPen(QPen(edge, 2 if on else 1))
        p.drawRoundedRect(card, 10, 10)
        if on:
            dot = QRectF(card.right() - 20, card.top() + 4, 16, 16)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(dot)
            p.setPen(QPen(QColor(accent_color()), 2))
            p.drawPolyline([dot.topLeft() + QPointF(4, 8), dot.topLeft() + QPointF(7, 11),
                            dot.topLeft() + QPointF(12, 5)])
        p.setPen(QColor("#e8eaf2"))
        p.drawText(QRectF(0, 62, self.width(), 18), Qt.AlignCenter, self.title)


class ColorArea(QWidget):
    # hue_only: vertical hue bar, otherwise the saturation / brightness square
    changed = Signal(float, float)
    PAD = 8    # room around the gradient so the circle is not cut off at the edges

    def __init__(self, hue_only=False):
        super().__init__()
        self.hue_only, self.hue, self.x, self.y = hue_only, 0.0, 0.0, 0.0
        self.setCursor(Qt.CrossCursor)
        if hue_only:
            self.setFixedSize(18, 170 + 2 * self.PAD)
        else:
            self.setFixedSize(260 + 2 * self.PAD, 170 + 2 * self.PAD)

    def area(self):
        # the gradient itself, inside the padding
        side = 0 if self.hue_only else self.PAD
        return QRectF(self.rect()).adjusted(side, self.PAD, -side, -self.PAD)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        a = self.area()
        r = a.adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(Qt.NoPen)
        if self.hue_only:
            g = QLinearGradient(a.topLeft(), a.bottomLeft())
            for i in range(7):
                g.setColorAt(i / 6, QColor.fromHsvF(min(i / 6, 0.999), 1, 1))
            p.setBrush(g)
            p.drawRoundedRect(r, 9, 9)
        else:
            g = QLinearGradient(a.topLeft(), a.topRight())
            g.setColorAt(0, QColor("#ffffff"))
            g.setColorAt(1, QColor.fromHsvF(self.hue, 1, 1))
            p.setBrush(g)
            p.drawRoundedRect(r, 10, 10)
            v = QLinearGradient(a.topLeft(), a.bottomLeft())
            v.setColorAt(0, QColor(0, 0, 0, 0))
            v.setColorAt(1, QColor(0, 0, 0))
            p.setBrush(v)
            p.drawRoundedRect(r, 10, 10)
        point = QPointF(a.center().x() if self.hue_only else a.left() + self.x * a.width(),
                        a.top() + self.y * a.height())
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.drawEllipse(point, 7, 7)

    def mousePressEvent(self, event):
        self.pick(event.position())

    def mouseMoveEvent(self, event):
        self.pick(event.position())

    def pick(self, pos):
        a = self.area()
        self.x = max(0.0, min(1.0, (pos.x() - a.left()) / a.width()))
        self.y = max(0.0, min(1.0, (pos.y() - a.top()) / a.height()))
        self.update()
        self.changed.emit(self.x, self.y)


class StatIcon(QLabel):    # the same shapes as draw_icon in the original
    def __init__(self, kind):
        super().__init__(objectName="chip")
        self.kind = kind
        self.setFixedSize(34, 34)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(mix(accent_color(), "#ffffff", 0.45))
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        if self.kind == "run":
            path = QPainterPath()
            path.moveTo(13, 10); path.lineTo(13, 24); path.lineTo(25, 17)
            p.drawPath(path)
        elif self.kind == "cpu":
            p.drawRect(15, 15, 4, 4)
            p.setPen(QPen(c, 2))
            p.setBrush(Qt.NoBrush)
            p.drawRect(11, 11, 12, 12)
            for v in (14, 20):
                for line in ((v, 7, v, 10), (v, 24, v, 27), (7, v, 10, v), (24, v, 27, v)):
                    p.drawLine(*line)
        else:
            for x, top in ((10, 19), (15, 14), (20, 9)):
                p.drawRoundedRect(x, top, 4, 25 - top, 1, 1)


class LayersLogo(QWidget):    # painted in code, follows the accent color
    def __init__(self):
        super().__init__()
        self.setFixedSize(40, 40)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        accent = accent_color()
        fill = QLinearGradient(4, 3, 36, 37)
        fill.setColorAt(0, QColor(mix(accent, "#ffffff", 0.30)))
        fill.setColorAt(1, QColor(mix(accent, "#000000", 0.18)))
        brush = QBrush(fill)
        p.setPen(QPen(brush, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(brush)
        p.drawPolygon([QPointF(20, 3), QPointF(35, 11.5), QPointF(20, 20), QPointF(5, 11.5)])
        p.setPen(QPen(brush, 4.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        for y in (20, 28):
            p.drawPolyline([QPointF(5, y), QPointF(20, y + 8.5), QPointF(35, y)])


class StatusPill(QWidget):    # flat pill with a dot: green = on, red = off
    def __init__(self):
        super().__init__()
        self.text, self.on = "", False
        font = QFont("Segoe UI Semibold")
        font.setPointSize(9)
        font.setWeight(QFont.DemiBold)
        self.setFont(font)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def set_state(self, on, text):
        if (on, text) != (self.on, self.text):
            self.on, self.text = on, text
            self.updateGeometry()
            self.update()

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text) + 40, 26)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = QColor("#2ee88a" if self.on else "#ff5a68")
        rect = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        edge = QColor(color)
        edge.setAlpha(80)
        p.setPen(QPen(edge, 1))
        fill = QColor(color)
        fill.setAlpha(38)
        p.setBrush(fill)
        p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        # dot and text are centered together
        left = (self.width() - self.fontMetrics().horizontalAdvance(self.text) - 16) / 2
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(left + 4, rect.center().y()), 4, 4)
        p.setPen(QColor("#d6f5e5" if self.on else "#ffdde0"))
        p.drawText(rect.adjusted(left + 15.5, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, self.text)


def draw_glyph(p, kind, x, y, size, color):
    # Line icons on a 24x24 grid
    p.save()
    p.translate(x, y)
    p.scale(size / 24.0, size / 24.0)
    p.setPen(QPen(color, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)

    def line(*pts):
        p.drawPolyline([QPointF(pts[i], pts[i + 1]) for i in range(0, len(pts), 2)])

    if kind == "total":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        line(12, 7, 12, 12, 16, 14)
    elif kind in ("count", "account"):
        p.drawEllipse(QRectF(8, 3, 8, 8))
        p.drawArc(QRectF(4, 13, 16, 16), 0, 180 * 16)
    elif kind == "avg":
        for bx, top in ((5, 13), (12, 4), (19, 9)):
            line(bx, 20, bx, top)
    elif kind == "longest":
        line(7, 4, 17, 4, 17, 9, 14, 13, 10, 13, 7, 9, 7, 4)
        line(7, 6, 3, 6, 4, 9, 7, 10)
        line(17, 6, 21, 6, 20, 9, 17, 10)
        line(12, 13, 12, 19)
        line(8, 20, 16, 20)
    elif kind == "afk":
        p.drawRoundedRect(QRectF(6, 3, 12, 18), 6, 6)
        line(12, 7, 12, 10)
    elif kind == "trend":
        line(3, 18, 9, 11, 13, 14, 21, 5)
        line(15, 5, 21, 5, 21, 11)
    elif kind == "day":
        p.drawEllipse(QRectF(8, 8, 8, 8))
        for ray in ((12, 2, 12, 4), (12, 20, 12, 22), (2, 12, 4, 12), (20, 12, 22, 12),
                    (5, 5, 6, 6), (18, 18, 19, 19), (5, 19, 6, 18), (18, 6, 19, 5)):
            line(*ray)
    elif kind == "week":
        p.drawRoundedRect(QRectF(4, 5, 16, 16), 3, 3)
        line(4, 10, 20, 10)
        line(8, 3, 8, 6)
        line(16, 3, 16, 6)
    elif kind == "game":
        p.drawRoundedRect(QRectF(2, 7, 20, 11), 5, 5)
        line(6, 12.5, 10, 12.5)
        line(8, 10.5, 8, 14.5)
        p.drawPoint(QPointF(16, 11))
        p.drawPoint(QPointF(18, 14))
    p.restore()


def draw_menu_icon(p, kind, x, y, color):
    # 18 px line icons on a 24x24 grid
    p.save()
    p.translate(x, y)
    p.scale(.75, .75)
    p.setPen(QPen(color, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)

    def line(*pts):
        p.drawPolyline([QPointF(pts[i], pts[i + 1]) for i in range(0, len(pts), 2)])

    if kind == "play":
        p.setBrush(color)
        p.drawPolygon([QPointF(7, 4), QPointF(20, 12), QPointF(7, 20)])
    elif kind == "stop":
        p.setBrush(color)
        p.drawRoundedRect(QRectF(5, 5, 14, 14), 2, 2)
    elif kind == "copy":
        p.drawRoundedRect(QRectF(8, 7, 12, 15), 2, 2)
        line(16, 3, 6, 3, 4, 5, 4, 17)
    elif kind == "info":
        p.drawEllipse(QRectF(2, 2, 20, 20))
        line(12, 11, 12, 17)
        p.drawPoint(QPointF(12, 7))
    elif kind == "ticket":
        line(7, 17, 7, 3, 20, 3, 20, 18)
        p.drawRoundedRect(QRectF(3, 17, 14, 5), 2, 2)
        line(11, 8, 16, 8)
        line(11, 12, 16, 12)
    elif kind == "open":
        line(10, 5, 4, 5, 4, 20, 19, 20, 19, 14)
        line(14, 3, 21, 3, 21, 10)
        line(21, 3, 11, 13)
    elif kind in ("refresh", "sync"):
        p.drawArc(QRectF(4, 4, 16, 16), 40 * 16, 140 * 16)
        p.drawArc(QRectF(4, 4, 16, 16), 220 * 16, 140 * 16)
        line(18, 3, 18, 8, 13, 8)
        line(6, 21, 6, 16, 11, 16)
    elif kind == "folder":
        line(3, 19, 3, 5, 9, 5, 12, 8, 21, 8, 21, 19, 3, 19)
    elif kind == "edit":
        line(4, 20, 5, 15, 16, 4, 20, 8, 9, 19, 4, 20)
    elif kind == "trash":
        line(4, 7, 20, 7)
        line(9, 7, 9, 3, 15, 3, 15, 7)
        line(6, 7, 7, 21, 17, 21, 18, 7)
        line(10, 11, 10, 17)
        line(14, 11, 14, 17)
    elif kind == "cookie":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        for x1, y1 in ((9, 9), (15, 11), (10, 15), (15, 16)):
            p.drawPoint(QPointF(x1, y1))
    p.restore()


def accent_shade(base, share):
    # a soft surface color like the app's glass cards: a light grey base tinted with the accent
    return QColor(mix(base, accent_color(), share))


class AccountMenu(QMenu):    # right-click menu of the account list, painted in the current accent
    def __init__(self, parent=None, icons=True):
        super().__init__(parent)
        self.left = 46 if icons else 14
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("QMenu { background: transparent; border: none; padding: 8px; }"
                           "QMenu::item { padding: 8px 40px 8px %dpx; }"
                           "QMenu::separator { height: 11px; }" % self.left)

    def item(self, text, fn=None, icon="", **props):
        action = self.addAction(text)
        action.setProperty("icon_kind", icon)
        for key, value in props.items():
            action.setProperty(key, value)
        if fn:
            action.triggered.connect(lambda _=False: fn())
        return action

    def submenu(self, text, icon):
        sub = AccountMenu(self, icons=False)
        action = self.addMenu(sub)
        action.setText(text)
        action.setProperty("icon_kind", icon)
        return sub

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        accent = accent_color()
        back = QLinearGradient(0, 0, self.width(), self.height())
        back.setColorAt(0, accent_shade("#2f323d", .24))
        back.setColorAt(1, accent_shade("#292c36", .18))
        p.setPen(QPen(accent_shade("#4b5060", .45), 1))
        p.setBrush(back)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 12, 12)
        for action in self.actions():
            r = QRectF(self.actionGeometry(action))
            if action.isSeparator():
                p.setPen(QPen(accent_shade("#444957", .28), 1))
                p.drawLine(QPointF(r.left() + 8, r.center().y()), QPointF(r.right() - 8, r.center().y()))
                continue
            primary, danger = action.property("primary"), action.property("danger")
            active = action is self.activeAction()
            if primary or active:
                p.setPen(QPen(accent_shade("#596072", .60), 1) if primary else Qt.NoPen)
                p.setBrush(accent_shade("#373b48", .50 if active else .32))
                p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), 8, 8)
            color = QColor("#ff6b78" if danger else "#eef0f7" if primary or active else "#c9cedd")
            icon = action.property("icon_kind")
            if icon:
                draw_menu_icon(p, icon, r.left() + 13, r.center().y() - 9,
                               color if danger else QColor(mix(accent, "#ffffff", .55)))
            p.setPen(color)
            p.drawText(r.adjusted(self.left, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, action.text())
            badge = action.property("badge")
            if badge:
                width = p.fontMetrics().horizontalAdvance(badge) + 16
                box = QRectF(r.right() - width - 28, r.center().y() - 11, width, 22)
                p.setPen(Qt.NoPen)
                p.setBrush(accent_shade("#424755", .28))
                p.drawRoundedRect(box, 6, 6)
                p.setPen(QColor("#d0d3de"))
                p.drawText(box, Qt.AlignCenter, badge)
            if primary or action.menu():
                p.setPen(QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                x, y = r.right() - 16, r.center().y()
                p.drawPolyline([QPointF(x, y - 4.5), QPointF(x + 4.5, y), QPointF(x, y + 4.5)])


class TileIcon(QWidget):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.setFixedSize(32, 32)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        back = QColor(accent_color())
        back.setAlpha(55)
        p.setPen(Qt.NoPen)
        p.setBrush(back)
        p.drawRoundedRect(self.rect(), 9, 9)
        draw_glyph(p, self.kind, 7, 7, 18, QColor(mix(accent_color(), "#ffffff", 0.45)))


# Explanations shown under checkboxes that have no tooltip of their own
HINTS = {
    "Ask for administrator rights when the app starts": "One Windows prompt at start instead of prompts later.",
    "Keep multi-instance active after this app is closed": "A small hidden process keeps multi-instance working.",
    "Close the account's old window before launching": "Never runs the same account twice.",
    "Refresh cookie before launching (signs out other devices)": "Gets a fresh login cookie before each launch.",
    "Show online / in-game status": "Colored status for every account.",
    "Check all saved logins when the app starts": "Tells you which accounts Roblox signed out.",
    "Relaunch if it left the game (needs auto relaunch)": "Catches windows that stay open after a disconnect.",
    "Stop after several failed relaunches": "Stops relaunching an account that keeps dying.",
    "Block your input while Anti-AFK works": "Keyboard and mouse are locked for that short moment.",
    "Close button hides to tray": "The app keeps running next to the clock.",
    "Anti-AFK": "Prevents the 20 minute idle kick.",
    "Trim running programs (working sets)": "Programs give back memory they are not using.",
    "Apply automatically after launch": "New clients get the selected priority.",
    "Keep all Roblox clients light": "Also covers clients started later.",
    "Start without sound": "Restart running clients to apply.",
    "Remove grass": "No grass in games that have it.",
    "Plain grey sky": "Replaces the sky with a flat grey one.",
}

# longer texts for the "i" popups, keyed by checkbox label
DETAILS = {
    "Start without sound": "Sets Roblox master volume to 0, handy when many clients run at once. Clients that are already open keep their sound until you restart them. Turn it off to get your previous volume back.",
    "Remove grass": "Sets the grass draw distance to 0. It only matters in games with terrain grass and lowers GPU load there. Restart running clients to apply.",
    "Plain grey sky": "Draws a flat grey sky instead of the game's skybox, which saves some GPU and memory. Restart running clients to apply.",
    "Lowest detail for distant union parts": "Union (CSG) parts switch to their simplest shape at any distance. Less GPU work, but some buildings may look rough.",
    "Mesh detail": "Forces how detailed meshes are, using the Mesh level below: 1 is the lowest, 5 is the Roblox default.",
    "FRM quality override": "Forces the internal render quality to the FRM level below (1 to 21), ignoring the in-game quality slider. Lower is lighter.",
    "Preserve rendering quality with display scaling": "Turns off Roblox DPI scaling, for screens where Windows scaling is above 100%. Restart running clients to apply.",
    "Ask for administrator rights when the app starts": "Windows asks once when the app opens. After that, features that need administrator rights, such as some memory cleaning, work without more prompts.",
    "Keep multi-instance active after this app is closed": "A small hidden process stays running, so you can still open several Roblox clients after closing the manager.",
    "Close the account's old window before launching": "If this account already has a window opened by the manager, it is closed first, so the account never runs twice.",
    "Refresh cookie before launching (signs out other devices)": "Requests a new login cookie before every launch. It helps against expired logins, but signs the account out in your browser and on other devices.",
    "Show online / in-game status": "Periodically asks Roblox whether each account is offline, online or in a game and colors it in the list.",
    "Check all saved logins when the app starts": "Tests every saved cookie at startup and marks the accounts that need you to log in again.",
    "Relaunch if it left the game (needs auto relaunch)": "If the window is open but Roblox reports the account is not in a game on two checks in a row, the client is closed and launched again.",
    "Stop after several failed relaunches": "Gives up on an account once it reaches the number of attempts set below, instead of relaunching it forever.",
    "Block your input while Anti-AFK works": "Locks keyboard and mouse for the short moment the manager switches windows, so your typing does not land in Roblox.",
    "Close button hides to tray": "The X button only hides the window. The app keeps running next to the clock, so auto relaunch and Anti-AFK continue.",
    "Anti-AFK": "Regularly sends a small action to every Roblox window so you are not kicked after 20 idle minutes. The interval and the action can be changed.",
    "Efficiency mode for all Roblox clients": "Like Efficiency mode in Task Manager: Roblox runs on efficient cores with low CPU and memory priority. Good for background accounts, the game may feel slower.",
    "Auto-clean when RAM is high": "Runs memory cleaning by itself when usage goes above the limit set below, at most once a minute.",
    "Trim running programs (working sets)": "Asks running programs to release memory they are not using right now. They may take a moment to load it back.",
    "Empty the system file cache": "Drops files Windows keeps in RAM for faster reuse. Needs administrator rights.",
    "Flush modified pages": "Writes changed memory pages to disk so that RAM can be reused. Needs administrator rights.",
    "Apply automatically after launch": "Every client you launch gets the Process priority chosen above. Clients already running are changed with the button below.",
    "Keep all Roblox clients light": "Keeps applying low-load limits to every client, including the CPU cap below. Meant for AFK farming, the games will run slower.",
    "Enable Discord webhook": "Sends messages about the events you pick below to your Discord channel through a webhook link.",
    "Attach screenshots to the report": "Adds pictures of the Roblox windows to each timed report. Minimized windows cannot be captured.",
    "Listen for commands": "A Discord bot reads commands from your channel. Only the user IDs you list can control the manager.",
}

# Accent color cached here: delegates must not read the settings file on every repaint
LOOK = {}


def accent_color():
    if "accent" not in LOOK:
        LOOK["accent"] = load_settings().get("accent", "#8b5cf6")
    return LOOK["accent"]


# Live recolor without app.setStyleSheet (restyling the whole app takes 0.5+ sec and freezes it).
# Only visible widgets get their own small style sheet; hidden ones are updated when shown (Skin.eventFilter).
SKIN_TYPES = (QPushButton, QCheckBox, QRadioButton, QLineEdit, QComboBox, QSpinBox, QTabBar, QListWidget,
              QPlainTextEdit, QMenu, QLabel,
              QToolButton, QScrollBar, QProgressBar, QHeaderView, QTableWidget, QDialog)
SKIN_LABELS = ("section", "chip", "logo", "info")


@functools.lru_cache(maxsize=8)
def cached_theme(accent, opacity):
    return theme(accent)


@functools.lru_cache(maxsize=256)
def skin_sheet(accent, kind, opacity):
    rules = []
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", cached_theme(accent, opacity), flags=re.S)):
        keep = [x.strip() for x in selectors.split(",") if kind in re.findall(r"(?<![#\w-])Q\w+", x)]
        if keep:
            rules.append("%s {%s}" % (", ".join(keep), body))
    if kind in ("QLineEdit", "QPlainTextEdit"):
        rules.append("%s { selection-background-color: %s; }" % (kind, mix(accent, "#000000", 0.14)))
    return "\n".join(rules)


# frame name: (base color, share of accent, corner radius)
CARDS = {"panel": ("#11151E", .05, 16), "statcard": ("#171D28", .09, 13),
         "card": ("#171D28", .09, 13), "tile": ("#171D28", .09, 13)}


def paint_card(w):
    base, amount, radius = CARDS[w.objectName()]
    accent = accent_color()
    hover = w.objectName() in ("card", "statcard") and w.underMouse()
    edge = QColor(mix("#171b24", accent, 0.30) if hover else accent)
    if not hover:
        edge.setAlpha(75 if w.objectName() == "panel" else 65)
    area = w.rect()
    if w.objectName() == "card":
        # close the frame at the edge of a scrolled page, so a cut card still looks whole
        seen = w.visibleRegion().boundingRect()
        if not seen.isEmpty():
            area = QRect(area.left(), seen.top(), area.width(), seen.height())
    p = QPainter(w)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(edge, 1))
    p.setBrush(glass(mix(base, accent, amount)))
    p.drawRoundedRect(QRectF(area).adjusted(.5, .5, -.5, -.5), radius, radius)
    p.end()


def paint_titlebar(w):
    # the native Windows caption in the accent color (Windows 11; Windows 10 only gets the dark caption)
    if not (w.isWindow() and w.windowType() in (Qt.Window, Qt.Dialog)):
        return
    try:
        hwnd = wintypes.HWND(int(w.winId()))
        accent = accent_color()

        def put(attribute, value):
            data = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data))

        def ref(color):    # COLORREF is 0x00BBGGRR
            r, g, b = _rgb(color)
            return r | g << 8 | b << 16

        put(20, 1)                                        # dark caption
        put(35, ref(mix("#0B0D13", accent, 0.22)))        # caption background
        put(36, ref("#F4F4F8"))                           # title text
        put(34, ref(mix("#0B0D13", accent, 0.45)))        # window border
    except (AttributeError, OSError):
        pass


class ComboDelegate(QStyledItemDelegate):
    # every row keeps the same indent; the current one is highlighted and ticked
    def __init__(self, combo):
        super().__init__(combo)
        self.combo = combo

    def sizeHint(self, option, index):
        if index.data(Qt.AccessibleDescriptionRole) == "separator":
            return QSize(0, 9)
        text = str(index.data(Qt.DisplayRole) or "")
        icon = 24 if index.data(Qt.DecorationRole) else 0
        return QSize(option.fontMetrics.horizontalAdvance(text) + icon + 60, 36)

    def paint(self, p, option, index):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        rect = option.rect.adjusted(1, 1, -1, -1)
        if index.data(Qt.AccessibleDescriptionRole) == "separator":
            p.setPen(QColor(255, 255, 255, 30))
            p.drawLine(rect.left() + 8, rect.center().y(), rect.right() - 8, rect.center().y())
            p.restore()
            return
        accent = accent_color()
        current = index.row() == self.combo.currentIndex()
        hovered = bool(option.state & QStyle.State_Selected)
        if current or hovered:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(mix("#171C27", accent, 0.32 if current else 0.18)))
            p.drawRoundedRect(QRectF(rect), 7, 7)
        left = rect.left() + 11
        icon = index.data(Qt.DecorationRole)
        if isinstance(icon, QIcon):
            icon.paint(p, left, rect.center().y() - 8, 16, 16)
            left += 24
        font = QFont(option.font)
        font.setBold(current)
        p.setFont(font)
        p.setPen(QColor("#E8EAF2" if option.state & QStyle.State_Enabled else "#5E6677"))
        width = max(0, rect.right() - left - 30)
        text = p.fontMetrics().elidedText(str(index.data(Qt.DisplayRole) or ""), Qt.ElideRight, width)
        p.drawText(QRect(left, rect.top(), width, rect.height()), Qt.AlignLeft | Qt.AlignVCenter, text)
        if current:
            x, y = rect.right() - 18, rect.center().y()
            p.setPen(QPen(QColor(mix(accent, "#ffffff", 0.45)), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([QPointF(x, y), QPointF(x + 3, y + 3), QPointF(x + 9, y - 4)])
        p.restore()


def style_combo(combo):
    if combo.property("listed"):
        return
    combo.setProperty("listed", True)
    combo.setItemDelegate(ComboDelegate(combo))
    # a transparent popup window lets the list have rounded corners
    popup = combo.view().window()
    popup.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    popup.setAttribute(Qt.WA_TranslucentBackground)


class Skin(QObject):
    def __init__(self, base):
        super().__init__()
        self.base = base
        self.start = "%s/%s" % (base, LOOK.get("glass"))

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Paint:
            if isinstance(obj, QFrame) and obj.objectName() in CARDS:
                paint_card(obj)
        elif kind == QEvent.Show and isinstance(obj, QWidget):
            if isinstance(obj, QFrame) and obj.objectName() in CARDS:
                obj.setAttribute(Qt.WA_Hover)
            paint_titlebar(obj)
            self.paint(obj)
            if isinstance(obj, QComboBox):
                style_combo(obj)
        return False

    def paint(self, w):
        if isinstance(QWidget.window(w), QColorDialog) or w.property("swatch"):
            return
        # A private style sheet on an inner editor would override the spin box rules
        if isinstance(w, QLineEdit) and isinstance(w.parentWidget(), (QAbstractSpinBox, QComboBox)):
            return
        accent = accent_color()
        light = mix(accent, "#ffffff", 0.45)
        if w.metaObject().className() == "QTipLabel":
            if accent != self.start.split("/")[0]:
                w.setStyleSheet(skin_sheet(accent, "QToolTip", LOOK.get("glass")).replace("QToolTip", "QLabel"))
            return
        kind = next((t for t in SKIN_TYPES if isinstance(w, t)), None)
        own = w.styleSheet() and not w.property("skin")
        if kind is not None and not own and (kind is not QLabel or w.objectName() in SKIN_LABELS):
            key = "%s/%s" % (accent, LOOK.get("glass"))
            if w.property("skin") != key and (key != self.start or w.property("skin")):
                w.setProperty("skin", key)
                w.setStyleSheet(skin_sheet(accent, kind.__name__, LOOK.get("glass")))
            return
        self.recolor(w, "css", w.styleSheet, w.setStyleSheet, accent, light)
        if isinstance(w, QLabel):
            self.recolor(w, "text", w.text, w.setText, accent, light)

    def recolor(self, w, name, get, put, accent, light):
        # Inline colors: remember where the accent was, then fill in the current one.
        value = get()
        if value != w.property(name + "_last"):
            template = value
            for old, token in ((self.base, "@A@"), (mix(self.base, "#ffffff", 0.45), "@L@"), ("#a9c0ff", "@L@")):
                template = re.sub(re.escape(old), token, template, flags=re.I)
            w.setProperty(name + "_tpl", template)
        template = w.property(name + "_tpl") or ""
        if "@A@" not in template and "@L@" not in template:
            return
        new = template.replace("@A@", accent).replace("@L@", light)
        w.setProperty(name + "_last", new)
        if new != value:
            put(new)


class NumBox(QSpinBox):
    # a plain number field without the up/down arrows
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.setButtonSymbols(QAbstractSpinBox.NoButtons)


TIME_SEC = [("sec", 1), ("min", 60), ("h", 3600)]    # value is stored in seconds
TIME_MIN = [("min", 1), ("h", 60)]                   # value is stored in minutes


class UnitBox(QWidget):
    """Number field with its unit; with several units the unit is a dropdown.
    value() and low/high are in the stored unit, factor = stored units in one shown unit."""

    def __init__(self, value, low, high, units, save=None, unit=None, convert=False, on_unit=None):
        super().__init__()
        self.low, self.high, self.units, self.save = low, high, units, save
        self.convert, self.on_unit, self.stored = convert, on_unit, value
        names = [n for n, _ in units]
        if unit not in names:
            # the largest unit that gives a whole number
            whole = [(f, n) for n, f in units if value and abs(value / f - round(value / f)) < 1e-6]
            unit = max(whole)[1] if whole else next(n for n, f in units if f == 1)
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(0)
        self.spin = NumBox()
        self.spin.setObjectName("joined")
        self.spin.setKeyboardTracking(False)
        self.spin.setFixedWidth(90)
        line.addWidget(self.spin)
        # the unit is a tile stuck to the field; with several units a click opens the list
        self.pick = QToolButton(objectName="unit", text=unit)
        self.pick.setFixedWidth(58)
        self.pick.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        if len(units) > 1:
            menu = QMenu(self.pick)
            for name in names:
                menu.addAction(name, lambda n=name: self.change_unit(n))
            self.pick.setMenu(menu)
            self.pick.setPopupMode(QToolButton.InstantPopup)
            self.pick.setCursor(Qt.PointingHandCursor)
        line.addWidget(self.pick)
        line.addStretch(1)
        self.factor = dict(units)[unit]
        self.show_value(value / self.factor)
        self.spin.valueChanged.connect(self.changed)

    def show_value(self, number):
        low = math.ceil(self.low / self.factor - 1e-6)
        high = max(low, math.floor(self.high / self.factor + 1e-6))
        self.spin.blockSignals(True)
        self.spin.setRange(low, high)
        self.spin.setValue(round(number))
        self.spin.blockSignals(False)

    def change_unit(self, name):
        # time keeps the typed number (10 min -> 10 sec), RAM converts it (80 % -> GB)
        if name == self.pick.text():
            return
        self.pick.setText(name)
        number = self.stored / dict(self.units)[name] if self.convert else self.spin.value()
        self.factor = dict(self.units)[name]
        self.show_value(number)
        if self.on_unit:
            self.on_unit(name)
        if not self.convert:
            self.changed()

    def changed(self, *_):
        value = self.spin.value() * self.factor
        value = int(round(value)) if abs(value - round(value)) < 1e-6 else value
        self.stored = min(self.high, max(self.low, value))
        if self.save:
            self.save(self.stored)

    def value(self):
        return self.stored


def add_hints(root):
    def place(layout, box, label):
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if item.widget() is box:
                if isinstance(layout, QFormLayout):
                    row, _role = layout.getWidgetPosition(box)
                    layout.insertRow(row + 1, label)
                    return True
                if isinstance(layout, QVBoxLayout):
                    layout.insertWidget(i + 1, label)
                    return True
                return False
            if item.layout() and place(item.layout(), box, label):
                return True
        return False

    for box in root.findChildren(QCheckBox):
        hint = box.toolTip() or HINTS.get(box.text())
        parent = box.parentWidget()
        if not hint or parent is None or parent.layout() is None:
            continue
        label = QLabel(hint, wordWrap=True)
        label.setObjectName("hint")
        if not place(parent.layout(), box, label):
            label.deleteLater()



def compact(root):
    # buttons, dropdowns and fields keep their own width instead of stretching across the tab
    for layout in root.findChildren(QLayout):
        if isinstance(layout, QFormLayout):
            layout.setFieldGrowthPolicy(QFormLayout.FieldsStayAtSizeHint)
        found = spring = False
        for i in range(layout.count()):
            item = layout.itemAt(i)
            w = item.widget()
            if item.spacerItem() and item.expandingDirections() & Qt.Horizontal:
                spring = True
            if not isinstance(w, (QPushButton, QComboBox, QLineEdit, QSpinBox)) or w.property("wide"):
                continue
            if isinstance(layout, QFormLayout) and isinstance(w, QComboBox):
                layout.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
                w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                w.setMinimumContentsLength(10)
                w.setMinimumWidth(130)
                w.setMaximumWidth(520)
                continue
            found = True
            if w.maximumWidth() == 16777215:    # widgets with their own width limit stay as they are
                if isinstance(w, (QComboBox, QLineEdit)):
                    w.setFixedWidth(300)
                else:
                    w.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            if isinstance(layout, QHBoxLayout):
                layout.setStretch(i, 0)
            layout.setAlignment(w, Qt.AlignLeft | Qt.AlignVCenter)
        if isinstance(layout, QHBoxLayout) and found and not spring:
            layout.addStretch(1)


SUBTITLES = {
    "Monitor": "Every Roblox window this app sees, live - CPU and memory over time, with a preview and quick controls.",
    "Presets": "Save your whole setup - accounts, games, window layout and settings - and start it again with one click.",
    "Performance": "Keep many Roblox clients light: memory, frame rate, graphics and priority.",
    "Webhook": "Send what happens to a Discord channel and, if you want, control the manager from there.",
    "Settings": "",
    "Appearance": "Theme, background and transparency.",
    "Help": "How everything in Account Manager works.",
}


# Header and section icons on a 24x24 grid, separated by ";":
# L = polyline, R = rounded rect (x y w h radius), E = ellipse (x y w h)
ICONS = {
    "home": "L 3 11 12 3 21 11;L 5 10 5 21 19 21 19 10;R 10 14 4 7 1",
    "rocket": "L 8 14 9 9 14 4 20 4 20 10 15 15 10 16 8 14;E 13 7 4 4;L 8 14 4 12 7 9 10 9;L 10 16 12 20 15 17 15 14;L 6 17 3 21",
    "monitor": "R 3 4 18 13 2;L 12 17 12 21;L 8 21 16 21",
    "grid": "R 4 4 7 7 1;R 13 4 7 7 1;R 4 13 7 7 1;R 13 13 7 7 1",
    "pulse": "L 2 12 7 12 9 5 14 19 16 12 22 12",
    "eye": "L 2 12 6 7 12 5 18 7 22 12 18 17 12 19 6 17 2 12;E 9 9 6 6",
    "bookmark": "L 6 3 18 3 18 21 12 16 6 21 6 3",
    "bolt": "L 13 2 5 14 11 14 10 22 19 9 13 9 13 2",
    "leaf": "L 5 19 5 11 10 6 20 4 18 14 13 19 5 19;L 3 21 14 10",
    "chip": "R 6 6 12 12 2;R 10 10 4 4 0;L 9 2 9 6;L 15 2 15 6;L 9 18 9 22;L 15 18 15 22;L 2 9 6 9;L 2 15 6 15;L 18 9 22 9;L 18 15 22 15",
    "memory": "R 3 7 18 10 1;L 7 10 7 14;L 12 10 12 14;L 17 10 17 14;L 6 17 6 20;L 12 17 12 20;L 18 17 18 20",
    "cube": "L 12 2 21 7 21 17 12 22 3 17 3 7 12 2;L 3 7 12 12 21 7;L 12 12 12 22",
    "flag": "L 5 22 5 3;L 5 4 18 4 15 9 18 14 5 14",
    "send": "L 3 11 21 3 14 21 11 13 3 11;L 11 13 21 3",
    "link": "R 2 9 12 6 3;R 10 9 12 6 3",
    "bell": "L 5 17 7 14 7 9 9 5 12 4 15 5 17 9 17 14 19 17 5 17;L 10 20 14 20",
    "chart": "L 3 3 3 21 21 21;L 8 17 8 12;L 13 17 13 7;L 18 17 18 10",
    "gamepad": "R 2 7 20 11 5;L 6 12 10 12;L 8 10 8 14;E 15 10 1 1;E 17 13 1 1",
    "gear": "E 6 6 12 12;E 10 10 4 4;L 12 2 12 6;L 12 18 12 22;L 2 12 6 12;L 18 12 22 12;L 5 5 8 8;L 16 16 19 19;L 5 19 8 16;L 16 8 19 5",
    "user": "E 8 3 8 8;L 4 21 5 17 8 14 16 14 19 17 20 21",
    "repeat": "L 4 12 4 7 19 7;L 16 4 19 7 16 10;L 20 12 20 17 5 17;L 8 14 5 17 8 20",
    "window": "R 3 4 18 16 2;L 3 9 21 9",
    "palette": "E 3 3 18 18;E 7 8 2 2;E 11 6 2 2;E 15 8 2 2;E 13 14 4 4",
    "drop": "L 12 3 18 11 19 15 16 20 12 21 8 20 5 15 6 11 12 3",
    "image": "R 3 4 18 16 2;E 7 8 3 3;L 4 18 10 13 14 16 17 12 21 16",
    "help": "E 3 3 18 18;L 9 9 10 7 12 6 14 7 15 9 12 12 12 14;L 12 17 12 18",
    "download": "L 12 3 12 15;L 7 10 12 15 17 10;L 4 20 20 20",
    "play": "L 7 4 20 12 7 20 7 4",
    "record": "E 4 4 16 16;E 9 9 6 6",
    "keyboard": "R 2 6 20 12 2;L 6 10 7 10;L 11 10 13 10;L 17 10 18 10;L 8 14 16 14",
}

# Page or section title -> icon
ICON_NAMES = {
    "Home": "home", "Launch": "rocket", "Windows & Layout": "monitor", "Monitor": "pulse",
    "Presets": "bookmark", "Performance": "bolt", "Webhook": "send", "Settings": "gear",
    "Appearance": "palette", "Help": "help",
    "Preview": "eye", "Screen": "monitor", "Grid": "grid", "Automation": "repeat",
    "Ready to launch": "rocket",
    "Roblox": "cube", "Launching": "rocket", "Accounts": "user", "Window": "window", "Updates": "download",
    "Save what is running now": "download", "Your presets": "bookmark", "Options": "gear",
    "Anti-AFK": "repeat", "Efficiency mode": "leaf", "Memory (RAM)": "memory", "CPU priority": "chip",
    "Low-load mode (AFK farming)": "leaf", "Roblox graphics": "image", "Custom FastFlags": "flag",
    "Connection": "link", "Tell me when...": "bell", "Status report": "chart",
    "Control from Discord (optional)": "gamepad",
    "Theme": "palette", "Custom color": "drop", "Background": "image",
    "Playback": "play", "Recording": "record", "Hotkeys (work in other windows)": "keyboard",
    "Quick start": "flag", "Accounts list": "user", "Launch tab": "rocket", "Layout tab": "grid",
    "Monitor tab": "pulse", "Presets tab": "bookmark", "Performance tab": "bolt", "Webhook tab": "send",
    "Macro recorder": "record", "Problems": "help",
}


class PageIcon(QWidget):
    # painted in code, so it follows the accent color and needs no image files
    def __init__(self, title, size):
        super().__init__()
        self.kind = ICON_NAMES.get(title, "grid")
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        side, accent = self.width(), accent_color()
        big = side > 30
        fill = QLinearGradient(0, 0, side, side)
        top, bottom = QColor(accent), QColor(accent)
        top.setAlpha(255 if big else 70)
        bottom.setAlpha(110 if big else 35)
        fill.setColorAt(0, top)
        fill.setColorAt(1, bottom)
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(0, 0, side, side), side * 0.28, side * 0.28)
        glyph = side * 0.62
        p.translate((side - glyph) / 2, (side - glyph) / 2)
        p.scale(glyph / 24, glyph / 24)
        color = QColor("#ffffff" if big else mix(accent, "#ffffff", 0.55))
        p.setPen(QPen(color, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        for part in ICONS[self.kind].split(";"):
            shape, *nums = part.split()
            v = [float(n) for n in nums]
            if shape == "L":
                p.drawPolyline([QPointF(x, y) for x, y in zip(v[::2], v[1::2])])
            elif shape == "R":
                p.drawRoundedRect(QRectF(*v[:4]), v[4], v[4])
            else:
                p.drawEllipse(QRectF(*v))


def section_widget(text):
    box = QWidget()
    box.setProperty("section_head", True)
    line = QHBoxLayout(box)
    line.setContentsMargins(0, 14, 6, 6)
    line.setSpacing(10)
    rule = QFrame(objectName="rule")
    rule.setFixedHeight(1)
    rule.setStyleSheet("background: #262c39")
    line.addWidget(PageIcon(text, 24), 0, Qt.AlignVCenter)
    line.addWidget(QLabel(text, objectName="sectiontext"))
    line.addWidget(rule, 1, Qt.AlignVCenter)
    return box


def make_sections(page):
    for label in page.findChildren(QLabel):
        match = re.fullmatch(r"<b style='color:#a9c0ff'>(.*)</b>", label.text())
        if not match and label.objectName() != "section":
            continue
        parent = label.parentWidget()
        if parent.layout() is None:
            continue
        title = match.group(1) if match else label.text()
        if parent.layout().replaceWidget(label, section_widget(title)) is not None:
            label.hide()
            label.deleteLater()


class SectionCards(QObject):
    # paints a rounded card behind every section of a vertical page, widgets are not moved
    def __init__(self, page, heads):
        super().__init__(page)
        self.page, self.heads = page, heads
        for head in heads:
            head.layout().setContentsMargins(0, 22, 0, 6)
            rule = head.findChild(QFrame, "rule")
            rule.hide()
            head.layout().addStretch(1)
        margins = page.layout().contentsMargins()
        page.layout().setContentsMargins(24, margins.top(), 24, 20)
        form = page.layout()
        if isinstance(form, QFormLayout):
            form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            form.setVerticalSpacing(10)
        page.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.LayoutRequest:
            obj.update()
        elif event.type() == QEvent.Paint:
            self.paint()
        return False

    def paint(self):
        heads = sorted((h for h in self.heads if h.isVisibleTo(self.page)), key=lambda h: h.y())
        if not heads:
            return
        shown = [w.geometry().bottom() for w in self.page.findChildren(QWidget, options=Qt.FindDirectChildrenOnly)
                 if w.isVisibleTo(self.page) and not w.isWindow()]
        # cards are closed at the edges of the scrolled view, so a cut card still looks whole
        seen = self.page.visibleRegion().boundingRect()
        accent = accent_color()
        p = QPainter(self.page)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(mix("#293242", accent, 0.35)), 1))
        p.setBrush(glass(mix("#171D28", accent, 0.07)))
        for n, head in enumerate(heads):
            top = head.y() + 10
            bottom = heads[n + 1].y() - 2 if n + 1 < len(heads) else max(shown) + 14
            if not seen.isEmpty():
                top, bottom = max(top, seen.top()), min(bottom, seen.bottom())
            if bottom > top:
                p.drawRoundedRect(QRectF(8.5, top + 0.5, self.page.width() - 17, bottom - top), 13, 13)
        p.end()


def card_sections(page):
    layout = page.layout()
    if not isinstance(layout, (QFormLayout, QVBoxLayout)):
        return
    heads = [w for w in page.findChildren(QWidget, options=Qt.FindDirectChildrenOnly)
             if w.property("section_head") and layout.indexOf(w) >= 0]
    if heads:
        SectionCards(page, heads)


class FlowLayout(QLayout):    # widgets go left to right and wrap to the next line when the tab is narrow
    def __init__(self, parent=None, spacing=8):
        super().__init__(parent)
        self.items = []
        self.setSpacing(spacing)

    def addItem(self, item):
        self.items.append(item)

    def count(self):
        return len(self.items)

    def itemAt(self, i):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self.arrange(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self.arrange(rect, True)

    def sizeHint(self):
        shown = [i for i in self.items if not i.isEmpty()]
        m = self.contentsMargins()
        width = sum(i.sizeHint().width() for i in shown) + self.spacing() * max(0, len(shown) - 1)
        height = max((i.sizeHint().height() for i in shown), default=0)
        return QSize(width + m.left() + m.right(), height + m.top() + m.bottom())

    def minimumSize(self):
        size = QSize()
        for item in self.items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def arrange(self, rect, apply):
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line = area.x(), area.y(), 0
        for item in self.items:
            if item.isEmpty():
                continue
            size = item.sizeHint()
            if line and x + size.width() > area.x() + area.width():
                x, y, line = area.x(), y + line + self.spacing(), 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), size))
            x += size.width() + self.spacing()
            line = max(line, size.height())
        return y + line - rect.y() + m.bottom()


def join_button_rows(page):
    # consecutive single buttons of a form become one horizontal row
    form = page.layout()
    if not isinstance(form, QFormLayout):
        return
    row = 0
    while row < form.rowCount():
        run = []
        while row + len(run) < form.rowCount():
            item = form.itemAt(row + len(run), QFormLayout.SpanningRole)
            if item is None or not isinstance(item.widget(), QPushButton):
                break
            run.append(item.widget())
        if len(run) > 1:
            holder = QWidget()
            line = FlowLayout(holder, 10)
            line.setContentsMargins(0, 2, 0, 2)
            for button in run:
                form.takeRow(row)
                line.addWidget(button)
            form.insertRow(row, holder)
        row += 1


class TipBox(QLabel):
    # a style sheet background is not painted on a translucent window, so draw it here
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#414858"), 1))
        p.setBrush(QColor("#2B303B"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 9, 9)
        p.end()
        super().paintEvent(event)


class InfoDot(QWidget):
    # painted "i" (exactly centered) with its own popup, shown on hover or click
    def __init__(self, tip):
        super().__init__()
        self.tip, self.popup = tip, None
        self.setFixedSize(14, 14)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = QColor(mix(accent_color(), "#ffffff", 0.55) if self.underMouse() else "#8a91a6")
        p.setPen(QPen(color, 1))
        p.drawEllipse(QRectF(0.5, 0.5, 13, 13))
        p.setPen(QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap))
        p.drawPoint(QPointF(7, 4.3))
        p.drawLine(QPointF(7, 6.6), QPointF(7, 10))

    def open_tip(self):
        if self.popup is None:
            self.popup = TipBox(self.tip, self)
            self.popup.setTextFormat(Qt.PlainText)
            self.popup.setWindowFlags(Qt.ToolTip | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
            # the transparent window keeps the rounded corners clean
            self.popup.setAttribute(Qt.WA_TranslucentBackground)
            self.popup.setProperty("swatch", True)
            self.popup.setStyleSheet("background: transparent; color: #F4F4F8; border: none; padding: 8px 12px;")
        self.popup.ensurePolished()
        width = self.popup.fontMetrics().horizontalAdvance(self.tip) + 30
        self.popup.setWordWrap(width > 300)
        width = min(300, width)
        self.popup.setFixedWidth(width)
        self.popup.setFixedHeight(self.popup.heightForWidth(width) if width == 300 else self.popup.sizeHint().height())
        pos = self.mapToGlobal(QPoint(0, self.height() + 6))
        screen = self.screen().availableGeometry()
        x = max(screen.left(), min(pos.x(), screen.right() - width))
        y = pos.y()
        if y + self.popup.height() > screen.bottom():
            y = self.mapToGlobal(QPoint(0, 0)).y() - self.popup.height() - 6
        self.popup.move(x, y)
        self.popup.show()

    def close_tip(self):
        if self.popup is not None:
            self.popup.hide()

    def enterEvent(self, _event):
        self.update()
        self.open_tip()

    def leaveEvent(self, _event):
        self.update()
        self.close_tip()

    def mousePressEvent(self, _event):
        self.open_tip()

    def hideEvent(self, _event):
        self.close_tip()


def align_labels(root):
    # QFormLayout keeps labels at the top of a row: give each label the height of its field
    for form in root.findChildren(QFormLayout):
        for row in range(form.rowCount()):
            label = form.itemAt(row, QFormLayout.LabelRole)
            field = form.itemAt(row, QFormLayout.FieldRole)
            if not label or not field or not isinstance(label.widget(), QLabel) or not field.widget():
                continue
            if isinstance(field.widget(), QPlainTextEdit):
                continue
            field.widget().ensurePolished()
            for child in field.widget().findChildren(QWidget):
                child.ensurePolished()
            label.widget().setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            label.widget().setMinimumHeight(max(40, field.widget().sizeHint().height()))


def add_info_icons(page):
    for box in page.findChildren(QCheckBox):
        tip = box.toolTip() or HINTS.get(box.text())
        parent = box.parentWidget()
        if not tip or parent.layout() is None:
            continue
        holder = QWidget()
        if parent.layout().replaceWidget(box, holder) is None:
            holder.deleteLater()
            continue
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(10)
        icon = InfoDot(DETAILS.get(box.text(), tip))
        line.addWidget(box)
        line.addWidget(icon)
        line.addStretch(1)


def page_header(title, subtitle, inset=10):
    head = QWidget()
    head.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    col = QVBoxLayout(head)
    col.setContentsMargins(inset, 6, inset, 0)
    col.addWidget(QLabel(title, objectName="title"))
    bar = QFrame()
    bar.setFixedSize(36, 3)
    bar.setStyleSheet("background: %s; border-radius: 1px" % accent_color())
    col.addWidget(bar, 0, Qt.AlignLeft)    # aligned, so the short bar does not limit the header width
    if subtitle:
        col.addWidget(QLabel(subtitle, objectName="subtitle", wordWrap=True))
    return head


def decorate(tabs):
    for i in range(tabs.count()):
        scroll, name = tabs.widget(i), tabs.tabText(i)
        page = scroll.widget() if isinstance(scroll, QScrollArea) else None
        if page is None:
            continue
        join_button_rows(page)
        make_sections(page)
        add_info_icons(page)
        card_sections(page)
        if name not in SUBTITLES:
            continue
        if name == "Help":
            for label in page.findChildren(QLabel):
                if label.textFormat() == Qt.PlainText:
                    label.setMaximumWidth(660)
        if name == "Monitor":
            for label in page.findChildren(QLabel):
                if label.text().startswith("Every Roblox window"):
                    label.hide()
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        tabs.removeTab(i)
        col.addWidget(page_header(name, SUBTITLES[name]))
        col.addWidget(scroll, 1)
        scroll.show()
        tabs.insertTab(i, box, name)


class WheelGuard(QObject):
    # the wheel scrolls the page and never changes a number or a dropdown under the mouse
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel and isinstance(obj, (QAbstractSpinBox, QComboBox)):
            event.ignore()
            return True
        return False


class WrapGuard(QObject):
    # Qt scroll areas ignore heightForWidth, so wrapped labels get cut off in a narrow window
    def eventFilter(self, obj, event):
        kind = event.type()
        if not isinstance(obj, QLabel) or kind not in (QEvent.Resize, QEvent.Paint, QEvent.StyleChange):
            return False
        if not obj.wordWrap() or obj.maximumHeight() < 16777215:
            return False
        key = "%d|%s|%s" % (obj.width(), obj.font().key(), obj.text())
        if kind == QEvent.StyleChange or obj.property("wrapkey") != key:
            obj.setProperty("wrapkey", key)
            obj.setMinimumHeight(0)
            obj.setMinimumHeight(max(0, obj.heightForWidth(obj.width())))
        return False


class TabStrip(QWidget):
    # replaces the native tab bar: only whole tabs are shown and the arrows move one tab at a time
    HEIGHT, ARROW, GAP = 38, 24, 4

    def __init__(self, tabs):
        super().__init__()
        self.tabs, self.first = tabs, 0
        self.setFixedHeight(self.HEIGHT)
        self.buttons = []
        for i in range(tabs.count()):
            button = QToolButton(self, objectName="navtab")
            button.setText(tabs.tabText(i))
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(functools.partial(self.pick, i))
            self.buttons.append(button)
        self.left = QToolButton(self, objectName="navarrow")
        self.right = QToolButton(self, objectName="navarrow")
        for arrow, kind, step in ((self.left, Qt.LeftArrow, -1), (self.right, Qt.RightArrow, 1)):
            arrow.setArrowType(kind)
            arrow.setFixedSize(self.ARROW, self.HEIGHT)
            arrow.clicked.connect(functools.partial(self.step, step))
        tabs.tabBar().hide()
        tabs.currentChanged.connect(lambda _: self.reveal())
        self.reveal()

    def pick(self, index, *_):
        self.tabs.setCurrentIndex(index)
        self.reveal()

    def widths(self):
        for button in self.buttons:
            button.ensurePolished()
        return [button.sizeHint().width() for button in self.buttons]

    def room(self, widths):
        total = sum(widths) + self.GAP * (len(widths) - 1)
        if total <= self.width():
            return self.width(), False
        return self.width() - 2 * (self.ARROW + self.GAP), True

    def last_first(self, widths, room):
        # the largest useful scroll position: the final tab is fully visible
        used, index = 0, len(widths)
        while index > 0 and used + widths[index - 1] <= room:
            used += widths[index - 1] + self.GAP
            index -= 1
        return min(index, len(widths) - 1)

    def step(self, delta, *_):
        self.first += delta
        self.arrange()

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.angleDelta().x()
        if delta:
            self.step(-1 if delta > 0 else 1)
        event.accept()

    def reveal(self):
        current = self.tabs.currentIndex()
        widths = self.widths()
        room = self.room(widths)[0]
        for i, button in enumerate(self.buttons):
            button.setChecked(i == current)
        if 0 <= current < len(widths):
            self.first = min(self.first, current)
            while self.first < current and sum(widths[self.first:current + 1]) + self.GAP * (current - self.first) > room:
                self.first += 1
        self.arrange()

    def arrange(self):
        widths = self.widths()
        room, scrolling = self.room(widths)
        top = self.last_first(widths, room) if scrolling else 0
        self.first = max(0, min(self.first, top))
        start = self.ARROW + self.GAP if scrolling else 0
        x, full = start, False
        for i, (button, width) in enumerate(zip(self.buttons, widths)):
            full = full or (i > self.first and x + width > start + room)
            shown = i >= self.first and not full
            button.setVisible(shown)
            if shown:
                button.setGeometry(x, 0, width, self.HEIGHT)
                x += width + self.GAP
        self.left.setVisible(scrolling)
        self.right.setVisible(scrolling)
        self.left.move(0, 0)
        self.right.move(self.width() - self.ARROW, 0)
        self.left.setEnabled(self.first > 0)
        self.right.setEnabled(self.first < top)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reveal()

    def showEvent(self, event):
        super().showEvent(event)
        self.reveal()


class Bus(QObject):
    run = Signal(object)    # background threads hand a function to the window thread


class RowDelegate(QStyledItemDelegate):
    COLORS = {"Online": "#6ea8ff", "In game": "#35c46f", "Running": "#35c46f", "In studio": "#a9c0ff",
              "Invalid cookie": "#f07a82", "Offline": "#8a91a6"}

    def sizeHint(self, option, index):
        return QSize(200, am_row_height())

    def paint(self, p, option, index):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        def blend(a, b, t):
            return QColor(mix(a, b, t))
        def box(r, radius, fill, edge=None):
            p.setBrush(fill)
            p.setPen(QPen(edge, 1) if edge else Qt.NoPen)
            p.drawRoundedRect(r, radius, radius)
        def text(x, cy, value, color, font, width):
            p.setFont(font)
            p.setPen(color)
            value = p.fontMetrics().elidedText(value, Qt.ElideRight, max(0, int(width)))
            p.drawText(QRect(int(x), int(cy) - 10, max(0, int(width)), 20), Qt.AlignVCenter, value)
            return p.fontMetrics().horizontalAdvance(value)

        accent = accent_color()
        light = mix(accent, "#ffffff", 0.45)
        base = mix("#171b24", accent, 0.12)
        line = mix("#262c39", accent, 0.30)
        under = mix("#11141b", accent, 0.10)
        r = option.rect
        sel = bool(option.state & QStyle.State_Selected)
        hov = bool(option.state & QStyle.State_MouseOver)
        card = r.adjusted(4, 6, -4, -7)
        full = QRect(card)
        seen = option.widget.viewport().rect() if option.widget else r
        card.setTop(max(card.top(), seen.top()))
        card.setBottom(min(card.bottom(), seen.bottom()))
        r = r.intersected(seen.adjusted(0, 0, 0, 2))
        if card.height() < 4:
            p.restore()
            return
        if sel:
            box(r.adjusted(0, 0, 0, -2), 17, blend(under, accent, 0.18))
            box(r.adjusted(2, 2, -2, -4), 15, blend(under, accent, 0.30))
        else:
            box(card.adjusted(1, 3, -1, 3), 13, glass(mix(under, "#000000", 0.5)))
        fill = mix(base, accent, 0.22) if sel else mix(base, accent, 0.09) if hov else base
        edge = QColor(accent) if sel else blend(line, accent, 0.45) if hov else QColor(line)
        box(card, 13, glass(fill), edge)
        p.setPen(blend(fill, light, 0.12))
        p.drawLine(card.left() + 14, card.top() + 1, card.right() - 14, card.top() + 1)
        p.setClipRect(card.adjusted(0, 1, 0, -1))    # content stays inside the closed frame
        card = full
        if sel:
            box(QRect(card.left() + 1, card.top() + 14, 4, card.height() - 28), 2, QColor(light))

        status = index.data(Qt.UserRole + 2) or ""
        ring, ink, tint = {"Invalid cookie": ("#f07a82",) * 3, "Running": ("#35c46f",) * 3,
                           "In game": ("#35c46f",) * 3, "In studio": ("#35c46f",) * 3,
                           "Online": ("#6ea8ff",) * 3}.get(
            status, (mix("#596176", accent, 0.55), mix("#a4abbd", accent, 0.30), mix("#8b92a6", accent, 0.45))
                    if status else (line, "#8a91a6", "#8b92a6"))
        mid = card.center().y() + 1
        face = QRect(card.left() + 23, mid - 20, 40, 40)
        icon = index.data(Qt.DecorationRole)
        if icon:
            clip = QPainterPath()
            clip.addEllipse(face)
            p.save()
            p.setClipPath(clip, Qt.IntersectClip)
            icon.paint(p, face)
            p.restore()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(ring), 2))
        p.drawEllipse(face.adjusted(-3, -3, 3, 3))

        x = face.right() + 20
        right = card.right() - 14
        pill_left = right
        small = QFont("Segoe UI", 8)
        if status:
            semi = QFont("Segoe UI Semibold", 8)
            p.setFont(semi)
            w = p.fontMetrics().horizontalAdvance(status) + 37
            pill_left = right - w
            box(QRect(pill_left, mid - 12, w, 24), 12, blend(fill, tint, 0.16), blend(fill, tint, 0.42))
            p.setBrush(QColor(tint))
            p.setPen(Qt.NoPen)
            p.drawEllipse(pill_left + 12, mid - 3, 6, 6)
            text(pill_left + 25, mid, status, QColor(ink), semi, w - 25)
        # three lines next to the avatar, the status pill is centered on the right
        room = pill_left - x - 16
        text(x, mid - 19, index.data(Qt.DisplayRole), QColor("#e9ecf3"), QFont("Segoe UI", 9, QFont.Bold), room)
        name, _, rest = index.data(Qt.UserRole + 1).partition("   ")
        text(x, mid, name, QColor("#8a91a6"), small, room)
        parts = [x.strip() for x in rest.split("   ") if x.strip()]
        parts = [v[0].upper() + v[1:] if v.startswith(("used ", "never ")) else v for v in parts]
        text(x, mid + 18, "  \u00b7  ".join(parts), blend("#8a91a6", fill, 0.35), small, room)
        p.restore()


def am_row_height():
    return 92


class Chart(QFrame):
    # vertical bars (labels + values) or horizontal bars (list of (name, seconds))
    def __init__(self, title, subtitle, color, horizontal=False, label_every=None, icon=""):
        super().__init__(objectName="card")
        self.icon = icon
        self.title, self.subtitle, self.base = title, subtitle, color
        self.horizontal, self.label_every = horizontal, label_every
        self.labels, self.values, self.hi, self.hits = [], [], None, []
        self.hover = -1
        self.setMinimumHeight(240)
        self.setMouseTracking(True)

    @property
    def color(self):
        return QColor(accent_color() if self.base is None else self.base)

    def set_data(self, labels, values, hi=None):
        self.labels, self.values, self.hi = labels, values, hi
        self.update()

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        self.set_hover(next((i for i, rect in enumerate(self.hits) if rect.contains(pos)), -1))

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.set_hover(-1)

    def set_hover(self, index):
        if index != self.hover:
            self.hover = index
            self.update()

    def bar_brush(self, rect, index):
        color = self.color
        if index == self.hover:
            color = color.darker(165)
        elif index == self.hi and not self.horizontal:
            color = QColor(mix(color.name(), "#ffffff", 0.25))
        end = rect.topRight() if self.horizontal else rect.bottomLeft()
        grad = QLinearGradient(QPointF(rect.topLeft()), QPointF(end))
        light, dark = color.lighter(130), color.darker(135)
        grad.setColorAt(0, dark if self.horizontal else light)
        grad.setColorAt(1, light if self.horizontal else dark)
        return QBrush(grad)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self.hits = []
        bold = QFont(self.font())
        bold.setBold(True)
        small = QFont(self.font())
        small.setPointSize(8)
        p.setFont(bold)
        p.setPen(QColor("#e9ecf3"))
        if self.icon:
            draw_glyph(p, self.icon, 14, 10, 18, QColor(mix(self.color.name(), "#ffffff", 0.25)))
        p.drawText(38 if self.icon else 14, 24, self.title)
        p.setFont(small)
        p.setPen(QColor("#8a91a6"))
        area = self.rect().adjusted(14, 32, -14, -10)
        p.drawText(QRect(area.left(), area.top(), area.width(), 34), Qt.TextWordWrap, self.subtitle)
        area.setTop(area.top() + 40)
        if not any(self.values):
            p.drawText(area, Qt.AlignCenter | Qt.TextWordWrap,
                       "No data yet - it appears once an account is in a game.")
        elif self.horizontal:
            top = max(self.values) or 1
            for i, (name, value) in enumerate(zip(self.labels[:7], self.values[:7])):
                y = area.top() + i * 24
                room = int(area.width() * 0.38)
                p.setPen(QColor("#e9ecf3"))
                p.drawText(QRect(area.left(), y, room, 20), Qt.AlignVCenter,
                           p.fontMetrics().elidedText(name, Qt.ElideRight, room - 6))
                length = max(3, int((area.width() - room - 60) * value / top))
                self.hits.append(QRect(area.left(), y, area.width(), 24))
                bar = QRect(area.left() + room, y + 4, length, 12)
                p.setPen(Qt.NoPen)
                p.setBrush(self.bar_brush(bar, i))
                p.drawRoundedRect(bar, 5, 5)
                p.setPen(QColor("#8a91a6"))
                p.drawText(QRect(area.left() + room + length + 6, y, 60, 20), Qt.AlignVCenter, fmt_dur(value))
        else:
            step, ymax = _nice_axis(max(self.values))
            plot = area.adjusted(36, 4, 0, -18)
            for k in range(int(ymax // step) + 1):
                y = plot.bottom() - int(plot.height() * k * step / ymax)
                p.setPen(QColor("#262c39"))
                p.drawLine(plot.left(), y, plot.right(), y)
                p.setPen(QColor("#8a91a6"))
                p.drawText(QRect(area.left(), y - 8, 30, 16), Qt.AlignRight | Qt.AlignVCenter, fmt_axis(k * step))
            count = len(self.values)
            slot = plot.width() / count
            every = self.label_every or max(1, int(count * 36 / max(plot.width(), 1)) + 1)
            tip = None
            for i, (label, value) in enumerate(zip(self.labels, self.values)):
                x = plot.left() + slot * i
                height = int(plot.height() * value / ymax)
                bar = QRect(int(x + slot * 0.16), plot.bottom() - height, max(2, int(slot * 0.68)), height)
                p.setPen(Qt.NoPen)
                if height:
                    p.setBrush(self.bar_brush(bar, i))
                    p.drawRoundedRect(bar, 3, 3)
                self.hits.append(QRect(int(x), plot.top(), int(slot) + 1, plot.height()))
                if i == self.hover:
                    tip = (bar.center().x(), bar.top(), "%s   %s" % (label, fmt_dur(value) if value else "0m"))
                if (i if self.label_every else count - 1 - i) % every == 0:
                    p.setPen(QColor("#8a91a6"))
                    p.drawText(QRect(int(x + slot / 2) - 24, plot.bottom() + 3, 48, 14), Qt.AlignCenter, label)
            if tip:    # drawn last so it stays above the neighbouring bars
                cx, top, text = tip
                wide = p.fontMetrics().horizontalAdvance(text) + 18
                left = max(4, min(cx - wide // 2, self.width() - wide - 4))
                box = QRect(left, max(plot.top(), top - 28), wide, 22)
                p.setPen(QPen(self.color, 1))
                p.setBrush(QColor("#11141b"))
                p.drawRoundedRect(box, 7, 7)
                p.setPen(QColor("#ffffff"))
                p.drawText(box, Qt.AlignCenter, text)


class Spark(QWidget):
    def __init__(self, color, kind):
        super().__init__()
        self.color, self.kind, self.values = QColor(color), kind, []
        self.setFixedHeight(22)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setPen(QColor("#262c39"))
        p.setBrush(QColor("#11141b"))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        if len(self.values) < 2:
            return
        p.setRenderHint(QPainter.Antialiasing)
        low, high = min(self.values), max(self.values)
        if self.kind == "cpu":
            low, high = 0.0, max(high * 1.2, 5.0)
        else:
            span, mid = max(high - low, 64.0), (high + low) / 2
            low, high = mid - span / 2, mid + span / 2
        step = (self.width() - 4) / (MON_HIST - 1)
        path = QPainterPath()
        for i, v in enumerate(self.values):
            x = self.width() - 2 - (len(self.values) - 1 - i) * step
            y = self.height() - 2 - (v - low) / (high - low) * (self.height() - 4)
            path.lineTo(x, y) if i else path.moveTo(x, y)
        p.setPen(QPen(self.color, 1.6))
        p.drawPath(path)


class Area(Spark):
    # smooth filled CPU chart for the monitor cards
    def __init__(self):
        super().__init__(accent_color(), "cpu")

    def paintEvent(self, _event):
        if len(self.values) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        values = self.values[-45:]
        high = max(max(values) * 1.2, 5.0)
        step, h = self.width() / (len(values) - 1), self.height()
        pts = [QPointF(i * step, h - 3 - v / high * (h - 8)) for i, v in enumerate(values)]
        line = QPainterPath(pts[0])
        for a, b in zip(pts, pts[1:]):
            mid = (a.x() + b.x()) / 2
            line.cubicTo(QPointF(mid, a.y()), QPointF(mid, b.y()), b)
        fill = QPainterPath(line)
        fill.lineTo(self.width(), h)
        fill.lineTo(0, h)
        color = QColor(accent_color())
        shade = QLinearGradient(0, 0, 0, h)
        color.setAlpha(110)
        shade.setColorAt(0, color)
        color.setAlpha(10)
        shade.setColorAt(1, color)
        p.fillPath(fill, shade)
        color.setAlpha(255)
        p.setPen(QPen(color, 2))
        p.drawPath(line)


class Shot(QWidget):
    # rounded window preview with a status chip in the corner
    def __init__(self):
        super().__init__()
        self.picture, self.chip = None, ""
        self.setMinimumSize(120, 120)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 10, 10)
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor("#0b0d13"))
        if self.picture:
            size = self.picture.size().scaled(self.size(), Qt.KeepAspectRatio)
            target = QRect(QPoint(0, 0), size)
            target.moveCenter(self.rect().center())
            p.drawPixmap(target, self.picture)
        else:
            p.setPen(QColor("#8a91a6"))
            p.drawText(self.rect(), Qt.AlignCenter, "Offline" if self.chip.startswith("Offline") else "Waiting for window...")
        chip = QRect(8, self.height() - 32, p.fontMetrics().horizontalAdvance(self.chip) + 20, 24)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(10, 12, 18, 215))
        p.drawRoundedRect(chip, 7, 7)
        p.setPen(QColor("#e9ecf3"))
        p.drawText(chip, Qt.AlignCenter, self.chip)


class MonCard(QFrame):
    # one account: a big card with a preview (grid) or a single row without it (list)
    def __init__(self, window, key, grid):
        super().__init__(objectName="monCard")
        self.pid, self.shot, self.face_key = None, None, None
        self.face = QLabel(alignment=Qt.AlignCenter)
        self.face.setFixedSize(46, 46)
        self.name = QLabel(objectName="monName")
        self.badge = QLabel(alignment=Qt.AlignCenter)
        self.badge.setFixedHeight(22)
        self.note = QLabel(objectName="monDim")
        self.cpu, self.ram = QLabel(), QLabel()
        self.chart = Area()
        more = QPushButton("\u22ef", objectName="monTool")
        more.setProperty("swatch", True)
        more.clicked.connect(lambda _=False: window.monitor_menu(key, more))
        head = QHBoxLayout()
        head.setSpacing(10)
        for w in (self.face, self.name, self.badge):
            head.addWidget(w, 0, Qt.AlignVCenter)
        head.addStretch(1)
        if grid:
            head.addWidget(more)
            col = QVBoxLayout(self)
            col.setContentsMargins(14, 12, 14, 14)
            col.setSpacing(12)
            col.addLayout(head)
            body = QHBoxLayout()
            body.setSpacing(16)
            self.shot = Shot()
            body.addWidget(self.shot, 1)
            side = QVBoxLayout()
            side.addWidget(self.cpu)
            side.addWidget(self.ram)
            self.chart.setFixedSize(130, 48)
            side.addWidget(self.chart)
            body.addLayout(side)
            col.addLayout(body)
        else:
            head.setContentsMargins(14, 8, 14, 8)
            for w, width in ((self.note, 170), (self.cpu, 80), (self.ram, 90)):
                w.setFixedWidth(width)
                head.addWidget(w)
            self.chart.setFixedSize(120, 34)
            head.addWidget(self.chart)
            head.addWidget(more)
            self.setLayout(head)
        self.grid = grid
        self.name.setMinimumWidth(50)
        self.setMinimumWidth(280)    # may get narrower than its content: resizeEvent hides the extras

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = event.size().width()
        if self.grid:
            self.chart.setVisible(width >= 400)
        else:
            for widget, need in ((self.chart, 760), (self.note, 620), (self.ram, 480)):
                widget.setVisible(width >= need)

    def show_data(self, name, state, note, cpu, mem, history, icon):
        self.name.setText(name)
        color = {"In game": "#35c46f", "Running": "#35c46f"}.get(state, "#8a91a6")
        self.badge.setText("\u25cf " + state)
        self.badge.setStyleSheet("color: %s; background: %s; border-radius: 11px; padding: 0 10px; font-size: 8pt;"
                                 % (color, mix("#171b24", color, 0.18)))
        face_key = (icon.cacheKey() if icon else name, color)
        if face_key != self.face_key:
            self.face_key = face_key
            if icon:
                self.face.setPixmap(round_pixmap(icon.pixmap(48, 48), 40, 20, self.devicePixelRatioF()))
            else:
                self.face.setText(name[:1].upper())
            self.face.setStyleSheet("border: 2px solid %s; border-radius: 23px;" % color)
        for label, title, value in ((self.cpu, "CPU", "-" if cpu is None else "%.1f%%" % cpu),
                                    (self.ram, "RAM", "-" if mem is None else "%.2f GB" % (mem / 1024.0))):
            label.setText("<span style='color:#8a91a6'>%s</span><br><b style='font-size:11pt'>%s</b>"
                          % (title, value))
        self.chart.values = history
        self.chart.update()
        self.note.setText(note)
        if self.shot:
            self.shot.chip = note
            if self.pid is None:
                self.shot.picture = None
            self.shot.update()


TILE_ROLE = Qt.UserRole        # the game / server dict (picked item data)
PIX_ROLE = Qt.UserRole + 1     # rounded QPixmap of the icon, or None while it loads
LETTER_ROLE = Qt.UserRole + 2  # first letter shown instead of a missing icon


def round_pixmap(source, size, radius, dpr=1.0):
    # square copy of source with rounded corners (radius >= size / 2 makes a circle)
    px = max(1, int(size * dpr))
    scaled = source.scaled(px, px, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    scaled = scaled.copy((scaled.width() - px) // 2, (scaled.height() - px) // 2, px, px)
    out = QPixmap(px, px)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QBrush(scaled))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(0, 0, px, px), radius * dpr, radius * dpr)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


def tile_pixmap(data, size, radius, widget):
    source = QPixmap()
    if not source.loadFromData(data):
        return None
    return round_pixmap(source, size, radius, widget.devicePixelRatioF())


def wrap_lines(text, fm, maxw, maxlines=2):
    lines, cur = [], ""
    for word in text.split():
        joined = (cur + " " + word).strip()
        if fm.horizontalAdvance(joined) <= maxw:
            cur = joined
        else:
            if cur:
                lines.append(cur)
            cur = word
    lines.append(cur)
    cut = len(lines) > maxlines
    lines = lines[:maxlines]
    for i, line in enumerate(lines):
        if (cut and i == len(lines) - 1) or fm.horizontalAdvance(line) > maxw:
            while line and fm.horizontalAdvance(line + "\u2026") > maxw:
                line = line[:-1]
            lines[i] = line + "\u2026"
    return lines


class TileDelegate(QStyledItemDelegate):
    # one result card (game or server); the card sits in the middle of its grid cell
    CARD = QSize(170, 252)
    ICON = 150

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.bold = QFont("Segoe UI", 9, QFont.Bold)
        self.small = QFont("Segoe UI", 8)

    def sizeHint(self, option, index):
        return self.view.gridSize()

    def frame(self, p, option):
        accent = accent_color()
        sel = bool(option.state & QStyle.State_Selected)
        hov = bool(option.state & QStyle.State_MouseOver)
        card = QRect(QPoint(0, 0), self.CARD)
        card.moveCenter(option.rect.center())
        fill = mix("#171b24", accent, 0.14) if sel else mix("#171b24", "#ffffff", 0.05) if hov else "#171b24"
        edge = accent if sel else mix("#262c39", accent, 0.5) if hov else "#262c39"
        p.setBrush(glass(fill))
        p.setPen(QPen(QColor(edge), 1))
        p.drawRoundedRect(QRectF(card).adjusted(0.5, 0.5, -0.5, -0.5), 16, 16)
        return card

    def picture(self, p, rect, pix, letter, letter_pt):
        if pix is not None and not pix.isNull():
            p.drawPixmap(rect, pix)
            return
        p.setBrush(QColor("#11141b"))
        p.setPen(QColor("#262c39"))
        p.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), 13, 13)
        p.setPen(QColor("#8a91a6"))
        p.setFont(QFont("Segoe UI", letter_pt, QFont.Bold))
        p.drawText(rect, Qt.AlignCenter, letter)


class GameDelegate(TileDelegate):
    def paint(self, p, option, index):
        game = index.data(TILE_ROLE) or {}
        name = game.get("name") or ""
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        card = self.frame(p, option)
        face = QRect(card.left() + (card.width() - self.ICON) // 2, card.top() + 10, self.ICON, self.ICON)
        self.picture(p, face, index.data(PIX_ROLE), (name[:1] or "?").upper(), 28)
        p.setFont(self.bold)
        p.setPen(QColor("#e9ecf3"))
        y = face.top() + self.ICON + 8
        for line in wrap_lines(name, p.fontMetrics(), card.width() - 24):
            p.drawText(QRect(card.left() + 12, y, card.width() - 24, 16), Qt.AlignLeft | Qt.AlignVCenter, line)
            y += 16
        p.setFont(self.small)
        sy = card.top() + self.CARD.height() - 34
        players = game.get("players")
        if isinstance(players, int):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#35c46f"))
            p.drawEllipse(QPointF(card.left() + 16, sy), 3, 3)
            p.setPen(QColor("#8a91a6"))
            p.drawText(QRect(card.left() + 25, sy - 9, card.width() - 80, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       "{:,} playing".format(players))
        up, down = game.get("up") or 0, game.get("down") or 0
        if up + down > 0:
            pct = int(round(100.0 * up / (up + down)))
            p.setPen(QColor("#35c46f" if pct >= 80 else "#e9ecf3" if pct >= 60 else "#f07a82"))
            p.drawText(QRect(card.right() - 62, sy - 9, 50, 18), Qt.AlignRight | Qt.AlignVCenter, "%d%%" % pct)
        p.setPen(QColor("#8a91a6"))
        p.drawText(QRect(card.left() + 12, card.top() + self.CARD.height() - 25, card.width() - 24, 18),
                   Qt.AlignLeft | Qt.AlignVCenter, "ID  " + str(game.get("place", "")))
        p.restore()


class ServerDelegate(TileDelegate):
    CARD = QSize(268, 112)
    ICON = 56

    def paint(self, p, option, index):
        server = index.data(TILE_ROLE) or {}
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        card = self.frame(p, option)
        face = QRect(card.left() + 12, card.top() + 12, self.ICON, self.ICON)
        self.picture(p, face, index.data(PIX_ROLE), index.data(LETTER_ROLE) or "?", 20)
        tx = face.left() + self.ICON + 12
        right = card.left() + self.CARD.width() - 12
        playing, cap = server.get("playing"), server.get("maxPlayers")
        p.setFont(QFont("Segoe UI", 13, QFont.Bold))
        p.setPen(QColor("#e9ecf3"))
        p.drawText(QRect(tx, card.top() + 11, right - tx, 24), Qt.AlignLeft | Qt.AlignVCenter,
                   "%s / %s" % (playing if playing is not None else "?", cap or "?"))
        p.setFont(self.small)
        p.setPen(QColor("#8a91a6"))
        p.drawText(QRect(tx, card.top() + 13, right - tx, 18), Qt.AlignRight | Qt.AlignVCenter, "players")
        bar = QRectF(tx, card.top() + 42, right - tx, 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#11141b"))
        p.drawRoundedRect(bar, 3, 3)
        if isinstance(playing, int) and cap:
            frac = max(0.0, min(1.0, playing / float(cap)))
            if frac > 0:
                p.setBrush(QColor("#35c46f" if frac < 0.6 else "#f0b84a" if frac < 0.9 else "#f07a82"))
                p.drawRoundedRect(QRectF(tx, bar.top(), max(6.0, bar.width() * frac), 6), 3, 3)
        bits = []
        ping, fps = server.get("ping"), server.get("fps")
        if isinstance(ping, (int, float)):
            bits.append("%d ms" % ping)
        if isinstance(fps, (int, float)) and fps:
            bits.append("%d FPS" % fps)
        p.setPen(QColor("#8a91a6"))
        p.drawText(QRect(tx, card.top() + 56, right - tx, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   "   \u2022   ".join(bits) or "no stats")
        p.setPen(QColor("#262c39"))
        p.drawLine(card.left() + 12, card.top() + 82, right, card.top() + 82)
        job = str(server.get("id", ""))
        p.setPen(QColor("#8a91a6"))
        p.drawText(QRect(card.left() + 12, card.top() + self.CARD.height() - 24, card.width() - 24, 18),
                   Qt.AlignLeft | Qt.AlignVCenter, "Job  " + (job[:22] + "\u2026" if len(job) > 22 else job))
        p.restore()


class TileGrid(QListWidget):
    # cards flow into as many columns as fit and share the free width
    GAP = 10

    def __init__(self, delegate):
        super().__init__()
        self.card = delegate.CARD
        self.setViewMode(QListWidget.IconMode)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        self.setMouseTracking(True)
        self.setStyleSheet("QListWidget { background: transparent; border: none; padding: 0; }")
        self.setItemDelegate(delegate(self))
        self.fit()

    def fit(self):
        width = max(1, self.width() - 2 * self.frameWidth() - self.verticalScrollBar().sizeHint().width() - 4)
        cols = max(1, width // (self.card.width() + self.GAP))
        self.setGridSize(QSize(width // cols, self.card.height() + self.GAP))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class LayoutPreview(QWidget):
    # the monitor with one cell per Roblox window: the account avatar inside, drag a cell to move it,
    # the other cells glide aside. Call sync() after anything that changes windows or layout settings.
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.geo = QRectF()
        self.acts, self.slots, self.pos, self.tgt, self.faces = [], [], {}, {}, {}
        self.drag = None
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.step)
        self.setFixedHeight(260)
        self.setCursor(Qt.OpenHandCursor)

    def sync(self, snap=False):
        win, cfg = self.window, self.window.lay_cfg
        monitors = list_monitors()
        self.acts = [pid for pid in win.lay_order if pid not in win.lay_excluded]
        self.slots, self.geo = [], QRectF()
        if monitors and self.width() > 60:
            mon = monitors[min(cfg["monitor"], len(monitors) - 1)]
            left, top, right, bottom = mon["rect"]
            scale = min((self.width() - 24) / float(right - left), (self.height() - 24) / float(bottom - top))
            ox = (self.width() - (right - left) * scale) / 2.0
            oy = (self.height() - (bottom - top) * scale) / 2.0
            self.geo = QRectF(ox, oy, (right - left) * scale, (bottom - top) * scale)
            area = mon["rect"] if cfg["full_monitor"] else mon["work"]
            for x, y, w, h in (compute_layout(len(self.acts), area, cfg) if self.acts else []):
                x1, y1 = ox + (x - left) * scale, oy + (y - top) * scale
                self.slots.append((x1, y1, x1 + w * scale, y1 + h * scale))
        if self.drag and len(self.drag["prov"]) != len(self.acts):
            self.drag = None
        self.retarget(self.drag["prov"] if self.drag else list(range(len(self.acts))))
        for pid in list(self.pos):
            if pid not in self.tgt:
                del self.pos[pid]
        for pid, rect in self.tgt.items():
            self.pos.setdefault(pid, rect)    # a new window appears in place, the others glide
        if snap:
            self.pos = dict(self.tgt)
        self.animate()
        self.update()

    def retarget(self, order):
        # order[slot] = index in self.acts of the window that sits in that slot
        self.tgt = {self.acts[a]: self.slots[s] for s, a in enumerate(order) if s < len(self.slots)}

    def animate(self):
        if not self.timer.isActive():
            self.timer.start()

    def step(self):
        busy = False
        for pid, tgt in self.tgt.items():
            if self.drag and self.drag["pid"] == pid:
                continue    # the lifted cell follows the mouse
            cur = self.pos.get(pid, tgt)
            new = tuple(c + (t - c) * 0.34 for c, t in zip(cur, tgt))
            if max(abs(t - c) for c, t in zip(new, tgt)) < 0.6:
                new = tgt
            else:
                busy = True
            self.pos[pid] = new
        self.update()
        if not busy:
            self.timer.stop()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        height = max(180, min(480, int(self.width() * 0.42)))
        if height != self.height():
            self.setFixedHeight(height)
        self.sync(snap=True)

    def face(self, pid, side):
        icon = self.window.icons.get(self.window.pid_uid(pid))
        if icon is None:
            return None
        key = (pid, icon.cacheKey(), side)
        if key not in self.faces:
            if len(self.faces) > 300:
                self.faces.clear()
            source = icon.pixmap(QSize(side * 2, side * 2))
            self.faces[key] = round_pixmap(source, side, side / 2.0, self.devicePixelRatioF()) \
                if not source.isNull() else None
        return self.faces[key]

    def paintEvent(self, _event):
        if self.geo.isEmpty():
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        self.backdrop(p)
        self.empty_grid(p)
        d = self.drag
        order = d["prov"] if d else list(range(len(self.acts)))
        number = {self.acts[a]: s + 1 for s, a in enumerate(order) if a < len(self.acts)}
        if d and self.slots:
            x1, y1, x2, y2 = self.slots[d["prov"].index(d["src"])]
            p.setBrush(QColor(mix("#0b0d12", accent_color(), 0.14)))
            p.setPen(QPen(QColor(accent_color()), 2, Qt.DashLine))
            p.drawRoundedRect(QRectF(x1 + 1, y1 + 1, x2 - x1 - 2, y2 - y1 - 2), 7, 7)
        lifted = None
        for pid in self.acts:
            rect = self.pos.get(pid)
            if rect is None:
                continue
            if d and d["pid"] == pid:
                lifted = (pid, rect)
                continue
            self.cell(p, pid, rect, number.get(pid, 0), False)
        if lifted:
            self.cell(p, lifted[0], lifted[1], number.get(lifted[0], 0), True)
        if not self.acts:
            card = QRectF(0, 0, 310, 92)
            card.moveCenter(QRectF(self.rect()).center())
            fill = QColor(mix("#15171b", accent_color(), 0.10))
            fill.setAlpha(235)
            p.setBrush(fill)
            p.setPen(QColor(mix("#15171b", accent_color(), 0.45)))
            p.drawRoundedRect(card, 10, 10)
            # small monitor above the text
            x, y = card.center().x(), card.top() + 12
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(mix(accent_color(), "#ffffff", 0.25)), 2, Qt.SolidLine, Qt.RoundCap))
            p.drawRoundedRect(QRectF(x - 11, y, 22, 15), 2, 2)
            p.drawLine(QPointF(x, y + 16), QPointF(x, y + 20))
            p.drawLine(QPointF(x - 6, y + 20), QPointF(x + 6, y + 20))
            p.setPen(QColor("#f2f3f5"))
            p.setFont(QFont("Segoe UI Semibold", 10))
            p.drawText(QRectF(card.left(), card.top() + 39, card.width(), 24), Qt.AlignCenter,
                       "No Roblox windows found")
            p.setPen(QColor("#a9adb8"))
            p.setFont(QFont("Segoe UI", 8))
            p.drawText(QRectF(card.left(), card.top() + 63, card.width(), 20), Qt.AlignCenter,
                       "Launch an account and its window appears here.")

    def backdrop(self, p):
        # dark panel with soft waves in the accent color
        accent = accent_color()
        frame = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shape = QPainterPath()
        shape.addRoundedRect(frame, 12, 12)
        p.save()
        p.setClipPath(shape)
        p.fillPath(shape, QColor(0, 0, 0, 70))
        w, h = float(self.width()), float(self.height())

        def tint(alpha):
            color = QColor(accent)
            color.setAlpha(alpha)
            return color

        # height at the left edge, two curve points, height at the right edge, strength
        for y0, c1, c2, y1, alpha in ((0.45, 0.15, 1.05, 0.80, 75), (0.70, 0.35, 1.10, 0.92, 55),
                                      (1.05, 1.15, 0.30, 0.40, 45)):
            top = QPainterPath(QPointF(0, h * y0))
            top.cubicTo(w * 0.25, h * c1, w * 0.60, h * c2, w, h * y1)
            body = QPainterPath(top)
            body.lineTo(w, h)
            body.lineTo(0, h)
            body.closeSubpath()
            fade = QLinearGradient(0, h * 0.3, 0, h)
            fade.setColorAt(0, tint(alpha))
            fade.setColorAt(1, tint(0))
            p.fillPath(body, fade)
            edge = QLinearGradient(0, 0, w, 0)
            edge.setColorAt(0, tint(0))
            edge.setColorAt(0.2, tint(alpha * 2))
            edge.setColorAt(0.55, tint(alpha // 3))
            edge.setColorAt(0.85, tint(alpha * 2))
            edge.setColorAt(1, tint(0))
            p.strokePath(top, QPen(QBrush(edge), 1.2))
        p.restore()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(tint(90), 1))
        p.drawPath(shape)

    def empty_grid(self, p):
        # dashed places of the grid, shown while there are no windows (as in the original)
        cfg, monitors, g = self.window.lay_cfg, list_monitors(), self.geo
        mon = monitors[min(cfg["monitor"], len(monitors) - 1)]
        # the original's own grid maths, so both programs draw the same cells
        state = SimpleNamespace(settings={"layout": cfg}, lay_cur_mon=lambda: mon, lay_acts=self.acts,
                                lay_geo=(g.left(), g.top(), g.right(), g.bottom()))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(mix("#0b0d12", accent_color(), 0.65)), 1, Qt.DashLine))
        for x1, y1, x2, y2 in lay_grid_rects(state):
            p.drawRoundedRect(QRectF(x1 + 1, y1 + 1, x2 - x1 - 2, y2 - y1 - 2), 6, 6)

    def cell(self, p, pid, rect, num, lifted):
        x1, y1, x2, y2 = rect
        accent = accent_color()
        if lifted:
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            hw, hh = (x2 - x1) / 2.0 * 1.12, (y2 - y1) / 2.0 * 1.12
            x1, y1, x2, y2 = cx - hw, cy - hh, cx + hw, cy + hh
            p.setBrush(QColor("#040508"))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(x1 + 5, y1 + 7, x2 - x1, y2 - y1), 8, 8)
        cw, ch = x2 - x1, y2 - y1
        radius = max(1.0, min(7.0, cw / 3.0, ch / 3.0))
        p.setBrush(QColor(mix("#171b24", accent, 0.42 if lifted else 0.26)))
        p.setPen(QPen(QColor("#ffffff" if lifted else accent), 2 if lifted else 1))
        p.drawRoundedRect(QRectF(x1 + 2, y1 + 2, max(1.0, cw - 4), max(1.0, ch - 4)), radius, radius)
        side = int(max(12, min(96, min(cw, ch) - 8)))
        pix = self.face(pid, side) if min(cw, ch) >= 20 else None
        if pix is not None:
            face = QRectF((x1 + x2) / 2.0 - side / 2.0, (y1 + y2) / 2.0 - side / 2.0, side, side)
            p.drawPixmap(face.toRect(), pix)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(mix(accent, "#ffffff", 0.35)), 1.5))
            p.drawEllipse(face)
            if min(cw, ch) >= 46:
                p.setFont(QFont("Segoe UI", 8, QFont.Bold))
                p.setPen(QColor("#ffffff"))
                p.drawText(QRectF(x1 + 6, y1 + 3, 24, 14), Qt.AlignLeft | Qt.AlignVCenter, str(num))
        elif cw > 22 and ch > 14:
            p.setFont(QFont("Segoe UI", 8, QFont.Bold))
            p.setPen(QColor("#ffffff"))
            text = p.fontMetrics().elidedText("%d %s" % (num, self.window.pid_name(pid) if self.window.pid_uid(pid) else "Roblox"), Qt.ElideRight,
                                              max(10, int(cw) - 8))
            p.drawText(QRectF(x1, y1, cw, ch), Qt.AlignCenter, text)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        pt = event.position()
        for i, pid in enumerate(self.acts):
            r = self.pos.get(pid)
            if r and r[0] <= pt.x() <= r[2] and r[1] <= pt.y() <= r[3]:
                self.drag = {"pid": pid, "src": i, "prov": list(range(len(self.acts))), "moved": False,
                             "dx": pt.x() - (r[0] + r[2]) / 2.0, "dy": pt.y() - (r[1] + r[3]) / 2.0}
                self.setCursor(Qt.ClosedHandCursor)
                self.update()
                return

    def mouseMoveEvent(self, event):
        d = self.drag
        if not d or d["pid"] not in self.pos:
            return
        pt = event.position()
        x1, y1, x2, y2 = self.pos[d["pid"]]
        hw, hh = (x2 - x1) / 2.0, (y2 - y1) / 2.0
        cx, cy = pt.x() - d["dx"], pt.y() - d["dy"]
        self.pos[d["pid"]] = (cx - hw, cy - hh, cx + hw, cy + hh)
        d["moved"] = True
        if self.slots:
            best = min(range(len(self.slots)), key=lambda i: (
                (self.slots[i][0] + self.slots[i][2]) / 2.0 - pt.x()) ** 2 + (
                (self.slots[i][1] + self.slots[i][3]) / 2.0 - pt.y()) ** 2)
            if best != d["prov"].index(d["src"]):
                d["prov"].remove(d["src"])
                d["prov"].insert(best, d["src"])
                self.retarget(d["prov"])
                self.animate()
        self.update()

    def mouseReleaseEvent(self, event):
        d, self.drag = self.drag, None
        self.setCursor(Qt.OpenHandCursor)
        if not d:
            return
        n = len(self.acts)
        if d["moved"] and d["prov"] != list(range(n)) and len(d["prov"]) == n:
            self.window.reorder_cells([self.acts[a] for a in d["prov"]])
        else:
            self.retarget(list(range(n)))
        self.animate()
        self.update()


class PresetList(QListWidget):
    # one shared backdrop behind all preset cards, the same waves as the Layout preview
    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self.fit_buttons)    # after the cards got their new width

    def fit_buttons(self):
        self.doItemsLayout()
        for n in range(self.count()):
            item = self.item(n)
            widget = self.itemWidget(item)
            if widget:
                widget.setGeometry(self.visualItemRect(item))

    def paintEvent(self, event):
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        LayoutPreview.backdrop(self.viewport(), p)
        p.end()
        super().paintEvent(event)

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.viewport().update()


class PresetDelegate(QStyledItemDelegate):
    def __init__(self, window):
        super().__init__(window)
        self.window = window

    def sizeHint(self, option, index):
        return QSize(200, 104)

    def updateEditorGeometry(self, editor, option, index):
        editor.setGeometry(option.rect)    # the buttons stay inside the card when it gets narrower

    def paint(self, p, option, index):
        preset = index.data(Qt.UserRole)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        card = option.rect.adjusted(3, 3, -3, -3)
        picked = bool(option.state & QStyle.State_Selected)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#07080c"))
        p.drawRoundedRect(card.translated(0, 3), 14, 14)
        p.setBrush(glass(mix("#11121a", accent_color(), 0.28 if picked else 0.13)))
        hover = bool(option.state & QStyle.State_MouseOver)
        p.setPen(QColor(accent_color() if picked or hover else mix("#262c39", accent_color(), 0.5)))
        p.drawRoundedRect(card, 14, 14)

        thumb = QRect(card.left() + 14, card.top() + 16, 64, 64)
        clip = QPainterPath()
        clip.addRoundedRect(thumb, 14, 14)
        p.fillPath(clip, QColor(mix("#171b24", accent_color(), 0.15)))
        picture = self.window.preset_picture(preset.get("image"))
        if picture is not None:
            p.save()
            p.setClipPath(clip)
            p.drawPixmap(thumb, picture)
            p.restore()
        else:
            p.setPen(QColor(mix(accent_color(), "#ffffff", 0.45)))
            p.drawText(thumb, Qt.AlignCenter, preset["name"][:1].upper())

        ids = preset.get("accounts") or []
        left = thumb.right() + 16
        bold = QFont(option.font)
        bold.setBold(True)
        p.setFont(bold)
        p.setPen(QColor("#e9ecf3"))
        wide = card.width() >= 660    # a narrow card drops the middle column
        room = max(60, card.right() - left - (440 - 94 if wide else 250))
        p.drawText(QRect(left, card.top() + 10, room, 24), Qt.AlignVCenter,
                   p.fontMetrics().elidedText(preset["name"], Qt.ElideRight, room))
        p.setFont(option.font)
        if wide:
            info = QRect(card.right() - 420, card.top() + 24, 190, 24)
            p.setFont(bold)
            p.setPen(QColor("#e9ecf3"))
            p.drawText(info, Qt.AlignRight | Qt.AlignVCenter,
                       "%d account(s)" % len(ids) if ids else "selected accounts")
            p.setFont(option.font)
            p.setPen(QColor("#a2a9bd"))
            saved = preset.get("saved")
            date = time.strftime("%Y-%m-%d %H:%M", time.localtime(saved)) if saved else "-"
            line = info.translated(0, 28)
            p.drawText(line, Qt.AlignRight | Qt.AlignVCenter, date)
            cal = QRect(line.right() - p.fontMetrics().horizontalAdvance(date) - 20, line.center().y() - 6, 12, 12)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(cal, 2, 2)
            p.drawLine(cal.left(), cal.top() + 4, cal.right(), cal.top() + 4)
            for dx in (3, 9):
                p.drawLine(cal.left() + dx, cal.top() - 2, cal.left() + dx, cal.top() + 1)

        names = {a["id"]: a["name"] for a in self.window.accounts}
        fit = max(1, (card.right() - left - (470 if wide else 300)) // 20)
        for k, uid in enumerate(ids[:fit]):
            face = QRect(left + k * 20, card.top() + 56, 28, 28)
            circle = QPainterPath()
            circle.addEllipse(face)
            p.fillPath(circle, QColor("#0b0d12"))
            icon = self.window.icons.get(uid)
            if icon:
                p.save()
                p.setClipPath(circle)
                icon.paint(p, face)
                p.restore()
            else:
                p.setPen(QColor("#8a91a6"))
                p.drawText(face, Qt.AlignCenter, names.get(uid, "?")[:1].upper())
            p.setPen(QColor("#596176"))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(face)
        if len(ids) > fit:
            p.setPen(QColor(mix(accent_color(), "#ffffff", 0.45)))
            p.drawText(QRect(left + fit * 20 + 12, card.top() + 56, 40, 28), Qt.AlignVCenter, "+%d" % (len(ids) - fit))
        p.restore()


class HubApp:
    # what DiscordHub expects from the old App class
    def __init__(self, window):
        self.window = window
        self.settings = {"webhook": dict(WEBHOOK_DEFAULTS, **(window.settings.get("webhook") or {}))}
        self.q = WindowQueue(window)
        self.own_pres = {}

    procs = property(lambda self: self.window.procs)
    accounts = property(lambda self: self.window.accounts)
    multi = property(lambda self: self.window.multi)
    presence = property(lambda self: self.window.presence)
    invalid = property(lambda self: self.window.invalid)
    sess_open = property(lambda self: self.window.sess_open)
    stats = property(lambda self: self.window.last_stats)
    stopping = property(lambda self: self.window.closing.is_set())

    @property
    def started(self):
        times = self.window.started_at
        return {uid: times[p.pid] for uid, p in list(self.procs.items()) if p.pid in times}

    def log(self, text):
        self.window.log(text)

    def find(self, uid):
        return next((a for a in self.accounts if a["id"] == uid), None)

    def stop_uid(self, uid):
        self.window.stop_account(uid)

    def remote_launch(self, ids, place=None):
        answer, done = [], threading.Event()

        def run():    # widgets may only be read on the window thread
            try:
                answer.append(self.window.remote_launch(ids, place))
            finally:
                done.set()
        self.window.bus.run.emit(run)
        done.wait(15)
        return answer[0] if answer else "The launch could not be started."


class WindowQueue:
    def __init__(self, window):
        self.window = window

    def put(self, fn):
        self.window.bus.run.emit(fn)


HELP = (
    ("Quick start",
     "1. Press Add and log in to your Roblox account. More > Add by cookie adds one from a .ROBLOSECURITY cookie.\n"
     "2. Select accounts in the list (Ctrl+click or Shift+click for several).\n"
     "3. On the Launch tab choose where they should go and press Launch selected.\n"
     "Start Roblox only from this app. The top right must say Multi-instance: ACTIVE. If it does not, use "
     "Settings > Close all Roblox."),
    ("Accounts list",
     "Edit changes group and description. Check tests saved logins. Drag rows or use Up / Down to set the launch "
     "order. Right-click for copying, sorting, groups and re-login."),
    ("Launch tab",
     "Join a game, a specific server (Job ID), a private server link or follow a player. Keep the delay at 8+ "
     "seconds for many accounts."),
    ("Layout tab",
     "Arranges all Roblox windows in a grid. Ctrl+Alt+F9 arranges; F11 on a Roblox window cycles full screen, "
     "smaller and layout; F12 is blocked in Roblox."),
    ("Monitor tab", "Live CPU, memory and preview for every running client, with quick buttons."),
    ("Presets tab",
     "A preset remembers accounts, game, window layout and launch settings. Run starts it all again. Rejoining "
     "exact servers works only while they still exist."),
    ("Performance tab",
     "Anti-AFK, efficiency mode, memory cleaning, CPU priority and limit, graphics and FastFlags. FPS and graphics "
     "apply to clients started afterwards. A FPS limit of 10-30 is plenty for AFK."),
    ("Webhook tab", "Discord notifications, status reports and optional bot commands."),
    ("Macro recorder", "Records your mouse and keyboard and plays them back. The hotkeys also work in games."),
    ("Problems",
     "Login window does not open: pip install pywebview. Previews need: pip install pillow. A client does not "
     "start: check that Multi-instance is ACTIVE and read the activity log."),
)


class LayoutKeeper:
    # auto-arrange, keeping sizes and hiding covered windows; the logic is taken from the old App class
    def lay_hide_loop(self):
        # minimizes Roblox windows that other windows fully cover; a window the user brings back is left alone
        # until it has been visible once (exempt is cleared then), after that it can be minimized again.
        # The cell of a minimized window stays reserved (self.lay_home).
        covered_prev, iconic_prev, exempt = set(), set(), set()
        hidden = {}    # hwnd we minimized -> (its rect, the windows that covered it)
        while not self.stopping:
            time.sleep(1)
            try:
                cfg = dict(LAYOUT_DEFAULTS, **(self.settings.get("layout") or {}))
                if not cfg.get("hide_covered"):
                    covered_prev, exempt = set(), set()
                    hidden.clear()
                    continue
                if alt_tab_active():
                    covered_prev = set()          # switching windows: change nothing
                    continue
                roblox_pids = list_roblox_pids()
                if not (AFK_STATE["busy"] or time.time() - AFK_STATE["done"] < 4):
                    for hwnd, (rect, covers) in list(hidden.items()):
                        if not _WU.IsWindow(hwnd) or not _WU.IsIconic(hwnd):
                            del hidden[hwnd]          # closed, or the user opened it
                            continue
                        fg = _WU.GetForegroundWindow()
                        if fg and fg != hwnd and is_fullscreen_app(fg, roblox_pids):
                            covers.add(fg)            # another app may now be the one in front
                        if not rect_is_hidden(rect, covers):
                            show_again(hwnd)
                            del hidden[hwnd]
                            iconic_prev.discard(hwnd)
                            self.log("Restored a Roblox window that is no longer covered.")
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
                    covered = window_covers(hwnd, roblox_pids, ignore=live)
                    if hwnd in exempt and not covered:
                        # the window was visible after the user restored it: auto-hide applies to it again
                        exempt.discard(hwnd)
                    if hwnd in exempt or hwnd in self.lay_big:
                        continue
                    if covered:
                        now_covered.add(hwnd)
                        if hwnd in covered_prev:
                            hidden[hwnd] = covered
                rects = {w["hwnd"]: w["rect"] for w in wins}
                for hwnd in now_covered & covered_prev:
                    self.lay_home[hwnd] = rects[hwnd]
                    _WU.ShowWindow(hwnd, 7)   # SW_SHOWMINNOACTIVE
                    if _WU.IsIconic(hwnd):
                        iconic.add(hwnd)
                        self.log("Minimized a covered Roblox window (hwnd %s)." % hwnd)
                    else:
                        self.lay_home.pop(hwnd, None)
                        hidden.pop(hwnd, None)
                        self.log("Could not minimize a covered Roblox window - run this app as administrator.")
                iconic_prev = iconic
                covered_prev = now_covered - iconic
            except Exception as e:
                self.log("Hide-covered error: %s" % e)
                time.sleep(10)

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


    def __init__(self, window):
        self.window, self.lay_home, self.lay_cells = window, {}, {}

    settings = property(lambda self: {"layout": self.window.lay_cfg})
    stopping = property(lambda self: self.window.closing.is_set())
    launching = property(lambda self: self.window.launching)
    lay_big = property(lambda self: self.window.lay_big)
    lay_excl = property(lambda self: self.window.lay_excluded)
    lay_lock = property(lambda self: self.window.lay_lock)
    lay_orig = property(lambda self: self.window.lay_orig)

    def log(self, text):
        self.window.log(text)

    q = property(lambda self: WindowQueue(self.window))

    def lay_gather(self):
        # windows in grid order, without the excluded ones
        wins = [{"pid": pid, "hwnd": hwnd, "key": self.window.layout_key(pid), "rect": self.window.window_rect(hwnd),
                 "iconic": bool(_WU.IsIconic(hwnd))}
                for pid, hwnd in self.window.windows()]
        return wins, 0

    def lay_cur_mon(self):
        monitors = list_monitors()
        return monitors[min(self.settings["layout"]["monitor"], len(monitors) - 1)]

    def lay_refresh(self):
        self.window.windows()
        self.window.show_window_list()

    def lay_away(self, w, area):
        # minimized, maximized or full screen: where the window is now says nothing about its cell
        x, y, width, height = w["rect"]
        full = width >= (area[2] - area[0]) * 0.97 and height >= (area[3] - area[1]) * 0.97
        return bool(w["iconic"] or w["hwnd"] in self.lay_big or _WU.IsZoomed(w["hwnd"]) or full)

    def lay_busy(self, wins, area):
        # the places taken by these windows; a window that is away still holds its own cell
        busy = []
        for w in wins:
            hwnd, cell = w["hwnd"], self.lay_cells.get(w["hwnd"])
            if self.lay_away(w, area):
                cell = cell or self.lay_home.get(hwnd) or self.lay_big.get(hwnd, {}).get("rect")
            else:
                # remember a window the user dragged; a wrong size means Roblox moved it by itself
                if cell is None or (abs(cell[2] - w["rect"][2]) <= 2 and abs(cell[3] - w["rect"][3]) <= 2):
                    self.lay_cells[hwnd] = w["rect"]
                cell = w["rect"]
            if cell:
                busy.append(cell)
        return busy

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
                busy = self.lay_busy([w for w in wins if w["hwnd"] not in only], area)
                targets = list(zip(new, pick_free_cells(area, cfg, busy, len(new))))
            bad, errs = [], set()
            placed = 0
            for w, r in targets:
                placed += 1
                self.lay_cells[w["hwnd"]] = r
                st = self.lay_big.get(w["hwnd"])
                if st:
                    st["rect"] = r        # an F11 window keeps its size; F11 will bring it back to this cell
                    continue
                old = only is not None and w["hwnd"] not in only
                if old and _WU.IsZoomed(w["hwnd"]):
                    continue
                hidden = w["hwnd"] in self.lay_home and w["iconic"]
                if hidden:
                    self.lay_home[w["hwnd"]] = r      # it comes back into this cell when it is restored
                got, err = place_window(w["hwnd"], r, cfg, self.lay_orig, keep_min or hidden or (old and w["iconic"]))
                if err:
                    errs.add(err)
                if got:
                    bad.append((r[2], r[3], got[0], got[1]))
            return placed, (bad, errs)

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
                        if w["iconic"] or hwnd in self.lay_big or _WU.IsZoomed(hwnd) or (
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
                        busy = self.lay_busy([w for w in wins if w["hwnd"] not in off], area)
                        cells = pick_free_cells(area, cfg, busy, len(due))
                        due = [(w, c) for (w, _r), c in zip(due, cells)]
                    for w, r in due:
                        self.lay_cells[w["hwnd"]] = r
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


class Cleaner:
    # memory cleaning and its administrator helper are taken from the old App class
    def ensure_helper(self):
        with _HELPER_LOCK:
            return self._ensure_helper()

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


    def __init__(self, window):
        self.window, self.q = window, WindowQueue(window)
        self.helper, self.helper_denied, self.cleaning, self.last = None, False, False, None

    def log(self, text):
        self.window.log(text)

    def bg(self, work):
        self.window.background(work)

    def set_last_clean(self, when, freed):
        self.last = (when, freed)


class MacroDialog(QDialog):
    # UI only: recording and playback come from MacroEngine
    def __init__(self, window):
        super().__init__(window)
        self.window, self.engine, self.hk, self.alive = window, MacroEngine(), None, True
        cfg = window.settings.get("macro") or {}
        self.setWindowTitle("Macro recorder - Ready")
        col = QVBoxLayout(self)
        col.setSizeConstraint(QLayout.SetFixedSize)

        def note(layout, text):
            label = QLabel(text, wordWrap=True)
            label.setFixedWidth(360)
            label.setStyleSheet("color: #8a91a6")
            layout.addWidget(label)
            return label

        note(col, "Record your mouse and keyboard and play it back, like TinyTask. "
                  "The hotkeys also work while a game has the focus.")
        bar = QHBoxLayout()
        col.addLayout(bar)
        buttons = []
        for text, slot in (("Open...", self.open_file), ("Save...", self.save_file),
                           ("Record", lambda: self.toggle_record(True)), ("Play", self.toggle_play),
                           ("Small", self.toggle_small)):
            b = QPushButton(text, autoDefault=False, objectName="danger" if text == "Record" else "")
            b.clicked.connect(lambda _=False, f=slot: f())
            bar.addWidget(b)
            buttons.append(b)
        self.rec_btn, self.play_btn, self.small_btn = buttons[2:]
        self.hint = note(col, "")
        self.body = QWidget()
        form = QFormLayout(self.body)
        form.setContentsMargins(0, 0, 0, 0)
        col.addWidget(self.body)

        def heading(text):
            form.addRow(QLabel("<b style='color:#a9c0ff'>%s</b>" % text))

        def field(title, key, default, tip):
            edit = QLineEdit(str(cfg.get(key, default)))
            edit.setToolTip(tip)
            edit.textChanged.connect(lambda _: self.save_cfg())
            form.addRow(title, edit)
            return edit

        def check(title, key, default, tip):
            box = QCheckBox(title)
            box.setChecked(bool(cfg.get(key, default)))
            box.setToolTip(tip)
            box.toggled.connect(lambda _: self.save_cfg())
            form.addRow(box)
            return box

        def combo(title, key, default):
            box = QComboBox()
            box.addItems(MACRO_HOTKEYS)
            box.setCurrentText(cfg.get(key, default))
            box.currentTextChanged.connect(lambda _: self.rebind())
            form.addRow(title, box)
            return box

        heading("Playback")
        self.speed = field("Playback speed (x)", "speed", "1.00",
                           "1 = real speed, 2 = twice as fast, 0.5 = half speed.")
        self.times = field("Play (times)", "times", "1", "How many times the recording is played.")
        self.forever = check("Repeat until stopped", "forever", False, "Ignores the number of times.")
        self.pause = field("Pause between (ms)", "pause", "0", "Wait between two repeats (milliseconds).")
        heading("Recording")
        self.moves = check("Record mouse movement", "moves", True,
                           "Off = only clicks, scrolling and keys are recorded.")
        self.hires = check("High-resolution mouse movement", "hires", True,
                           "Records every single mouse movement (smoother, bigger files).")
        heading("Hotkeys (work in other windows)")
        self.rec_key = combo("Record hotkey", "rec_key", MACRO_HOTKEYS[0])
        self.play_key = combo("Play hotkey", "play_key", MACRO_HOTKEYS[1])
        self.top = check("Stay on top", "top", False, "Keeps this small window above other windows.")
        self.top.toggled.connect(self.on_top)
        self.hide_busy = check("Hide this window while recording or playing", "hide", False,
                               "Out of the way while it runs - stop with the hotkey.")
        self.finished.connect(lambda _: self.shutdown())
        self.on_top(self.top.isChecked())
        self.rebind()

    def save_cfg(self):
        self.window.save_value(None, "macro", {
            "speed": self.speed.text(), "times": self.times.text(), "forever": self.forever.isChecked(),
            "pause": self.pause.text(), "moves": self.moves.isChecked(), "hires": self.hires.isChecked(),
            "rec_key": self.rec_key.currentText(), "play_key": self.play_key.currentText(),
            "top": self.top.isChecked(), "hide": self.hide_busy.isChecked()})

    def on_top(self, on):
        shown = self.isVisible()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        if shown:
            self.show()

    def stop_hotkeys(self):
        if self.hk:
            self.hk.stop()
            self.hk.join(1.5)
            self.hk = None

    def rebind(self):
        self.stop_hotkeys()
        keys = {}
        for n, (title, box, slot) in enumerate((("Record", self.rec_key, self.toggle_record),
                                                ("Play", self.play_key, self.toggle_play)), 1):
            mods, vk = parse_hotkey(box.currentText())
            keys[n] = (mods, vk, lambda f=slot: self.window.bus.run.emit(f),
                       "%s: %s" % (title, box.currentText()))
        self.hk = HotkeyThread(keys, self.window.log)
        self.hk.start()
        self.hint.setText("Press Record or %s to start recording, or open a saved macro."
                          % self.rec_key.currentText())
        self.save_cfg()

    def set_status(self, text):
        self.setWindowTitle("Macro recorder - " + text)

    def ready(self):
        self.set_status("Ready (%d events)" % len(self.engine.events))

    def refresh_buttons(self):
        self.rec_btn.setText("Stop" if self.engine.recording else "Record")
        self.play_btn.setText("Stop" if self.engine.playing else "Play")

    def toggle_record(self, from_button=False):
        if not self.alive or self.engine.playing:
            return
        if self.engine.recording:
            vks = [parse_hotkey(box.currentText())[1] for box in (self.rec_key, self.play_key)]
            self.engine.stop_record(vks, from_button)
            self.show()
            self.ready()
        elif not self.engine.start_record(self.moves.isChecked(), self.hires.isChecked()):
            return self.set_status("Could not start recording")
        else:
            self.set_status("Recording...")
            if self.hide_busy.isChecked():
                self.hide()
        self.refresh_buttons()

    def toggle_play(self):
        if not self.alive or self.engine.recording:
            return
        if self.engine.playing:
            return self.engine.stop_evt.set()
        if not self.engine.events:
            return self.set_status("Nothing recorded yet")
        try:
            speed = max(0.05, min(100.0, float(self.speed.text().replace(",", "."))))
        except ValueError:
            speed = 1.0
        times = _int(self.times.text(), 1, 1, 1000000)
        pause = _int(self.pause.text(), 0, 0, 3600000)
        if self.engine.play(speed, times, self.forever.isChecked(), pause,
                            lambda: self.window.bus.run.emit(self.on_play_done)):
            self.set_status("Playing...")
            self.refresh_buttons()
            if self.hide_busy.isChecked():
                self.hide()

    def on_play_done(self):
        if self.alive:
            self.show()
            self.ready()
            self.refresh_buttons()

    def toggle_small(self):
        small = not self.body.isHidden()
        self.body.setVisible(not small)
        self.hint.setVisible(not small)
        self.small_btn.setText("Full" if small else "Small")

    def open_file(self):
        if self.engine.recording or self.engine.playing:
            return
        os.makedirs(MACRO_DIR, exist_ok=True)
        path, _ = QFileDialog.getOpenFileName(self, "Open macro", MACRO_DIR,
                                              "Macro (*.json);;All files (*.*)")
        if not path:
            return
        try:
            self.engine.events = load_macro_file(path)
        except (OSError, ValueError) as e:
            return QMessageBox.critical(self, "Macro recorder", "Cannot open macro: %s" % e)
        self.ready()

    def save_file(self):
        if not self.engine.events:
            return QMessageBox.information(self, "Macro recorder",
                                           "Nothing to save yet. Record something first.")
        os.makedirs(MACRO_DIR, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(self, "Save macro", MACRO_DIR, "Macro (*.json)")
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "events": self.engine.events}, f)
        except OSError as e:
            QMessageBox.critical(self, "Macro recorder", "Cannot save macro: %s" % e)

    def shutdown(self):
        if not self.alive:
            return
        self.alive = False
        self.engine.stop_evt.set()
        if self.engine.recording:
            self.engine.stop_record([])
        self.stop_hotkeys()


class ResizeWatch(QWidget):
    resized = Signal(int)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit(event.size().width())


class ModeCard(QAbstractButton):
    # Selectable destination card, behaves like a radio button
    def __init__(self, title, hint):
        super().__init__()
        self.title, self.hint = title, hint
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(title)

    def sizeHint(self):
        return QSize(150, 64)

    def minimumSizeHint(self):
        return QSize(110, 64)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        accent = QColor(accent_color())
        fill = QColor(accent) if self.isChecked() else QColor(255, 255, 255)
        fill.setAlpha(55 if self.isChecked() else 18 if self.underMouse() else 8)
        edge = accent if self.isChecked() or self.hasFocus() else QColor(255, 255, 255, 32)
        p.setPen(QPen(edge, 2))
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 12, 12)
        width = self.width() - 20
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSizeF(9.5)
        p.setFont(font)
        p.setPen(QColor("#f1eefb"))
        p.drawText(QRect(12, 6, width, 32), Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap, self.title)
        font.setBold(False)
        font.setPointSizeF(8)
        p.setFont(font)
        p.setPen(QColor("#aaa3c2"))
        p.drawText(QRect(12, 38, width, 24), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, self.hint)


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Account Manager " + APP_VERSION)
        self.setObjectName("root")
        self.setAttribute(Qt.WA_StyledBackground)
        self.resize(1360, 840)
        self.setMinimumSize(980, 620)
        self.accounts, self.invalid = load_accounts(), set()
        self.bus = Bus()
        self.wheel_guard = WheelGuard(self)
        QApplication.instance().installEventFilter(self.wheel_guard)
        self.wrap_guard = WrapGuard(self)
        QApplication.instance().installEventFilter(self.wrap_guard)
        self.bus.run.connect(lambda fn: fn())
        self.icons, self.presence, self.wanted, self.tries, self.away = {}, {}, {}, {}, {}
        self.closing = threading.Event()
        self.launched = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(14)

        def panel():
            frame = QFrame(objectName="panel")
            frame.setAttribute(Qt.WA_StyledBackground)
            return frame

        def label(text, name="", style=""):
            w = QLabel(text, objectName=name)
            w.setStyleSheet(style)
            return w

        head = QWidget()
        outer.addWidget(head)
        top = QHBoxLayout(head)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(12)
        brand = QFrame(objectName="card")
        brand_line = QHBoxLayout(brand)
        brand_line.setContentsMargins(14, 10, 18, 10)
        brand_line.setSpacing(12)
        brand_line.addWidget(LayersLogo())
        divider = QFrame()
        divider.setFixedSize(1, 38)
        divider.setStyleSheet("background: rgba(255, 255, 255, 45);")
        brand_line.addWidget(divider)
        brand_line.addWidget(label("<span style='font:14pt \"Segoe UI Semibold\"'>Account Manager</span><br>"
                            "<span style='font-size:8pt;color:#a9c0ff'>by fi6ka</span>"))
        top.addWidget(brand)
        self.stats, self.stat_cards = {}, []
        for key, title, mark in (("run", "Running", ""), ("cpu", "Roblox CPU", ""), ("mem", "Roblox memory", "")):
            card = QFrame(objectName="statcard")
            line = QHBoxLayout(card)
            line.setContentsMargins(10, 8, 10, 8)
            chip = StatIcon(key)
            line.addWidget(chip)
            value = QLabel("<span style='color:#8a91a6'>%s</span><br><b style='font-size:13pt'>-</b>" % title)
            value.title = title
            line.addWidget(value, 1)
            self.stats[key] = value
            self.stat_cards.append(card)
            top.addWidget(card, 1)
        self.badge = StatusPill()
        status_card = QFrame(objectName="card")
        status = QVBoxLayout(status_card)
        status.setContentsMargins(8, 6, 8, 6)
        status.setSpacing(4)
        status.addWidget(self.badge)
        status.addWidget(label("Launch Roblox only from this app.", "dim"), 0, Qt.AlignHCenter)
        top.addWidget(status_card)
        self.macro = None
        split = QSplitter(Qt.Horizontal, childrenCollapsible=False)
        split.setHandleWidth(10)
        outer.addWidget(split, 1)
        left, right = panel(), panel()
        split.addWidget(left)
        split.addWidget(right)
        root = QVBoxLayout(left)
        root.setContentsMargins(10, 12, 10, 12)

        def card_dock():
            frame = QFrame(objectName="card")
            lines = QVBoxLayout(frame)
            lines.setContentsMargins(8, 8, 8, 8)
            lines.setSpacing(8)
            holder = QHBoxLayout()    # side margins line the card up with the account rows
            holder.setContentsMargins(4, 0, 4, 0)
            holder.addWidget(frame)
            return holder, lines

        def bar(widget):
            widget.setProperty("bar", True)
            return widget

        def bar_button(text, slot, name=""):
            b = bar(QPushButton(text, objectName=name))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False: slot())
            return b

        top_holder, top_lines = card_dock()
        actions = QHBoxLayout()
        actions.setSpacing(6)
        for text, slot, name in (("Add", self.add_login, "accent"), ("Edit", self.edit, ""),
                                 ("Check", self.check, ""), ("More", lambda: self.show_menu(QCursor.pos()), ""),
                                 ("Remove", self.remove, "danger")):
            actions.addWidget(bar_button(text, slot, name))
        actions.addStretch(1)
        top_lines.addLayout(actions)

        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.search = bar(QLineEdit(placeholderText="Search accounts..."))
        self.search.setMinimumWidth(110)
        self.search.addAction(search_icon(), QLineEdit.LeadingPosition)
        self.group = bar(QComboBox())
        self.group.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.group.setMinimumWidth(112)
        self.group.setMaximumWidth(170)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.group)
        filters.addWidget(bar_button("List", self.refresh, "accent"))
        top_lines.addLayout(filters)
        root.addLayout(top_holder)
        self.list = QListWidget(objectName="accounts")
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.setItemDelegate(RowDelegate(self.list))
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.model().rowsMoved.connect(lambda *_: QTimer.singleShot(0, self.save_order))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(lambda pos: self.show_menu(self.list.viewport().mapToGlobal(pos)))
        QShortcut(QKeySequence.Copy, self.list, lambda: self.copy_info("name"), context=Qt.WidgetShortcut)
        root.addWidget(self.list, 1)
        bottom_holder, bottom_lines = card_dock()
        launch = QHBoxLayout()
        launch.setSpacing(6)
        for text, slot, name in (("Launch selected", lambda: self.start_launch(self.selected()), "accent"),
                                 ("Launch all", lambda: self.start_launch(list(self.accounts)), ""),
                                 ("Stop all", self.stop_all, "danger"),
                                 ("Up", lambda: self.move_selected(-1), ""),
                                 ("Down", lambda: self.move_selected(1), "")):
            launch.addWidget(bar_button(text, slot, name))
        launch.addStretch(1)
        bottom_lines.addLayout(launch)
        root.addLayout(bottom_holder)

        def fit_rows(_low=0, high=0):
            right = 4 + (self.list.verticalScrollBar().sizeHint().width() if high > 0 else 0)
            top_holder.setContentsMargins(4, 0, right, 0)
            bottom_holder.setContentsMargins(4, 0, right, 0)

        self.list.verticalScrollBar().rangeChanged.connect(fit_rows)
        self.list.verticalScrollBar().valueChanged.connect(lambda _: self.list.viewport().update())

        side = QVBoxLayout(right)
        side.setContentsMargins(18, 16, 18, 16)
        tabs = QTabWidget()
        tabs.setTabPosition(QTabWidget.North)
        tabs.setDocumentMode(True)
        tabs.setMovable(False)
        tabs.tabBar().setExpanding(False)
        side.addWidget(tabs, 1)
        side.addSpacing(8)
        dock = QFrame(objectName="card")    # the log sits in its own card, apart from the scrolling page
        dock_line = QVBoxLayout(dock)
        dock_line.setContentsMargins(8, 6, 8, 6)
        dock_line.setSpacing(4)
        log_toggle = QToolButton(objectName="logtoggle", checkable=True)
        log_toggle.setText("Activity log (everything the app does is written here)")
        log_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        log_toggle.setCursor(Qt.PointingHandCursor)
        dock_line.addWidget(log_toggle)
        self.logbox = QPlainTextEdit(readOnly=True)
        self.logbox.setObjectName("log")
        self.logbox.setFixedHeight(82)
        self.logbox.setMaximumBlockCount(500)
        dock_line.addWidget(self.logbox)
        dock_row = QHBoxLayout()
        dock_row.addWidget(dock)
        side.addLayout(dock_row)

        def fit_dock():
            # the log card takes the same left and right edges as the cards of the open page
            page = tabs.currentWidget()
            scroll = page if isinstance(page, QScrollArea) else page and page.findChild(QScrollArea)
            body = scroll.widget() if scroll else None
            spans = [(c.mapTo(right, QPoint(0, 0)).x(), c.width())
                     for c in body.findChildren(QFrame, "card") if c.isVisible()] if body else []
            if body and body.findChild(SectionCards):    # painted 8 px inside the page
                spans.append((body.mapTo(right, QPoint(0, 0)).x() + 8, body.width() - 16))
            if spans:
                edge = side.contentsMargins()
                dock_row.setContentsMargins(
                    min(x for x, _ in spans) - edge.left(), 0,
                    right.width() - edge.right() - max(x + width for x, width in spans), 0)

        QTimer(self, interval=200, timeout=fit_dock).start()

        def show_log(visible):
            log_toggle.setArrowType(Qt.DownArrow if visible else Qt.RightArrow)
            self.logbox.setVisible(visible)

        log_open = bool(load_settings().get("log_open", True))
        log_toggle.setChecked(log_open)
        show_log(log_open)
        log_toggle.toggled.connect(show_log)
        log_toggle.toggled.connect(lambda visible: self.save_value(None, "log_open", visible))
        split.setSizes([390, 930])
        split.setStretchFactor(1, 1)
        self.build_launch(tabs)

        self.search.textChanged.connect(lambda _: self.refresh())
        self.group.currentIndexChanged.connect(lambda _: self.refresh())
        self.build_layout_tab(tabs)
        self.build_monitor_tab(tabs)
        self.build_presets_tab(tabs)
        self.build_extra_tab(tabs)
        self.build_webhook_tab(tabs)
        self.build_settings_tab(tabs)
        self.build_appearance_tab(tabs)
        self.build_help_tab(tabs)
        threading.Thread(target=self.throttle_loop, daemon=True).start()
        threading.Thread(target=self.afk_loop, daemon=True).start()
        self.build_home_tab(tabs)
        for scroll in tabs.findChildren(QScrollArea):
            if scroll.widget():    # card frames follow the visible part, so repaint them on scroll
                scroll.verticalScrollBar().valueChanged.connect(lambda _, body=scroll.widget(): body.update())
        add_hints(tabs)
        compact(tabs)
        decorate(tabs)
        align_labels(tabs)
        tabs.addTab(QWidget(), "Macro")
        previous = [0]

        def switched(i):
            if tabs.tabText(i) == "Macro":
                tabs.setCurrentIndex(previous[0])
                self.open_macro()
            else:
                previous[0] = i
        tabs.currentChanged.connect(switched)
        tabs.setCurrentIndex(next(i for i in range(tabs.count()) if tabs.tabText(i) == "Launch"))
        side.insertWidget(0, TabStrip(tabs))
        self.build_tray()
        self.hub.start()
        if self.options()["check_logins"]:
            self.background(self.startup_check)
        self.notify("ev_startup", "Account Manager started.")
        self.refresh()
        self.log("Accounts loaded: %d" % len(self.accounts))
        threading.Thread(target=self.live_loop, daemon=True).start()
        threading.Thread(target=self.watch_loop, daemon=True).start()

    def resizeEvent(self, event):
        # Narrow window: hide the counters so the window can shrink further
        narrow = event.size().width() < 1000
        for card in self.stat_cards:
            card.setVisible(not narrow)
        super().resizeEvent(event)

    def minimumSizeHint(self):
        return QSize(980, 620)

    # ----- macro -----
    def open_macro(self):
        if self.macro is None or not self.macro.alive:
            self.macro = MacroDialog(self)
        self.macro.show()
        self.macro.raise_()
        self.macro.activateWindow()

    # ----- launch -----
    def build_launch(self, tabs):
        page = ResizeWatch()
        root = QVBoxLayout(page)
        root.setContentsMargins(10, 6, 10, 10)
        page.setMinimumWidth(300)    # lets the scroll area shrink the page so the layout can reflow
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(page)
        tabs.addTab(scroll, "Launch")
        self.settings = load_settings()
        saved = self.settings.get("launch") or {}
        self.procs, self.stop_flag, self.launching = {}, threading.Event(), False
        self.clients_saved, self.detect_last = None, 0
        QTimer.singleShot(0, self.restore_clients)    # after the whole window is built

        root.addWidget(page_header("Launch", "Choose where to send the selected accounts.", 0))
        root.addSpacing(4)

        body = QBoxLayout(QBoxLayout.LeftToRight)
        body.setSpacing(18)
        root.addLayout(body)
        left = QVBoxLayout()
        left.setSpacing(14)
        body.addLayout(left, 1)

        self.radios = {}
        self.values = {"game": str(saved.get("place", "")), "private": str(saved.get("private", "")),
                       "player": str(saved.get("player", ""))}
        cards = QGridLayout()
        cards.setSpacing(10)
        for key, title, hint in (("game", "Join a game", "Any public server"),
                                 ("server", "Specific server", "By Job ID"),
                                 ("private", "Private server", "VIP server link"),
                                 ("player", "Follow a player", "By username")):
            self.radios[key] = ModeCard(title, hint)
            cards.addWidget(self.radios[key], 0, len(self.radios) - 1)
        left.addLayout(cards)

        form_card = QFrame(objectName="card")
        form = QVBoxLayout(form_card)
        form.setContentsMargins(14, 12, 14, 12)
        form.setSpacing(8)
        form_card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        left.addWidget(form_card)
        left.addStretch(1)

        def field(text, widget, extra=()):
            box = QWidget()
            col = QVBoxLayout(box)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(6)
            col.addWidget(QLabel(text, objectName="dim"))
            line = QHBoxLayout()
            line.setSpacing(10)
            widget.setMaximumWidth(16777214)
            widget.setProperty("wide", True)
            widget.setMinimumHeight(32)
            line.addWidget(widget, 1)
            for title, slot in extra:
                b = QPushButton(title)
                b.setProperty("wide", True)
                b.setMinimumHeight(32)
                b.clicked.connect(lambda _=False, f=slot: f())
                line.addWidget(b)
            col.addLayout(line)
            form.addWidget(box)
            box.setVisible(False)
            return box

        self.place = QComboBox(editable=True, insertPolicy=QComboBox.NoInsert)
        self.place.setMinimumContentsLength(8)
        self.place.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.place.addItems([str(x) for x in self.settings.get("recent_places") or []])
        self.place.setCurrentText(self.values["game"])
        self.place.currentTextChanged.connect(lambda t: self.values.update(game=t))
        self.job = QLineEdit(saved.get("job", ""), placeholderText="Empty = random server")
        private = QLineEdit(self.values["private"])
        private.textChanged.connect(lambda t: self.values.update(private=t))
        player = QLineEdit(self.values["player"])
        player.textChanged.connect(lambda t: self.values.update(player=t))
        boxes = [
            (field("Place ID or link", self.place, (("Search game...", self.search_game),)),
             ("game", "server")),
            (field("Job ID", self.job, (("Random", self.pick_random), ("Pick server...", self.pick_server))),
             ("server",)),
            (field("Private server link", private), ("private",)),
            (field("Username", player), ("player",))]

        summary = QFrame(objectName="card")
        side = QVBoxLayout(summary)
        side.setContentsMargins(14, 12, 14, 12)
        side.setSpacing(8)
        side.addWidget(QLabel("Ready to launch", objectName="section"))

        def info(text):
            line = QHBoxLayout()
            line.addWidget(QLabel(text, objectName="dim"))
            line.addStretch(1)
            value = QLabel()
            line.addWidget(value)
            side.addLayout(line)
            return value

        self.sel_label = info("Accounts")
        self.dest_label = info("Destination")
        self.warn_label = QLabel(wordWrap=True)
        self.warn_label.setTextFormat(Qt.PlainText)
        self.warn_label.setStyleSheet("color: #ffc4c9; background: rgba(240, 70, 100, 40); "
                                      "border: 1px solid #80394c; border-radius: 8px; padding: 10px")
        side.addWidget(self.warn_label)
        self.relogin_button = QPushButton("Log in again")
        self.launch_button = QPushButton(objectName="accent")
        for b, slot, height in ((self.relogin_button, self.relogin, 32),
                                (self.launch_button, lambda: self.start_launch(self.selected()), 36)):
            b.setProperty("wide", True)
            b.setMinimumHeight(height)
            b.clicked.connect(lambda _=False, f=slot: f())
            side.addWidget(b)
        holder = QVBoxLayout()
        holder.addWidget(summary)
        holder.addStretch(1)
        body.addLayout(holder)

        applied = {}

        def arrange(width):
            # Narrow tab: move the summary below the form
            narrow = width < 760
            body.setDirection(QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight)
            summary.setMinimumWidth(0 if narrow else 270)
            summary.setMaximumWidth(16777215 if narrow else 270)
            # Four cards in a row do not fit a small tab: make it 2 x 2
            columns = 2 if width < 600 else 4
            if applied.get("columns") != columns:
                applied["columns"] = columns
                for i, card in enumerate(self.radios.values()):
                    cards.removeWidget(card)
                    cards.addWidget(card, i // columns, i % columns)
                for i in range(4):
                    cards.setColumnStretch(i, 1 if i < columns else 0)
        page.resized.connect(arrange)
        arrange(1000)
        self.list.itemSelectionChanged.connect(self.show_selection)

        def mode_changed(on):
            if not on:
                return
            for box, modes in boxes:
                box.setVisible(self.mode_key() in modes)
            self.show_selection()
        for card_button in self.radios.values():
            card_button.toggled.connect(mode_changed)

        self.radios.get(saved.get("mode"), self.radios["game"]).setChecked(True)
        self.delay = QLineEdit(str(self.settings.get("delay", 8)))    # shown in Settings
        self.delay.setFixedWidth(60)
        self.delay.editingFinished.connect(self.save_delay)
        self.relaunch = QCheckBox("Auto-relaunch if a client closes")    # shown in Settings
        self.relaunch.setChecked(bool(self.options().get("relaunch")))
        self.relaunch.toggled.connect(self.save_relaunch)
        root.addStretch(1)

        # multi-instance, the same way the old program does it
        self.multi = Multi()
        self.multi.start()
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def mode_key(self):
        return next(k for k, r in self.radios.items() if r.isChecked())

    def show_selection(self):
        accs = self.selected()
        bad = [a for a in accs if a["id"] in self.invalid]
        self.sel_label.setText("%d selected" % len(accs))
        self.dest_label.setText({"game": "Public server", "server": "Specific server",
                                 "private": "Private server", "player": "Follow player"}[self.mode_key()])
        names = ", ".join(a["name"] for a in bad[:3]) + ("..." if len(bad) > 3 else "")
        self.warn_label.setText("Invalid cookie: %s. Log in again." % names)
        self.warn_label.setVisible(bool(bad))
        self.relogin_button.setVisible(bool(bad))
        # relogin works with exactly one selected account
        self.relogin_button.setEnabled(len(accs) == 1)
        self.launch_button.setText("Launch %d account%s" % (len(accs), "" if len(accs) == 1 else "s")
                                   if accs else "Select accounts")
        self.launch_button.setEnabled(len(bad) < len(accs))

    # ----- game search and server picker -----
    def use_server(self, server):
        self.job.setText(server["id"])
        self.radios["server"].setChecked(True)
        self.log("Server selected: %s (%s/%s players)" % (server["id"], server.get("playing"), server.get("maxPlayers")))

    def pick_random(self):
        try:
            place = parse_place(self.values["game"])
        except RuntimeError as e:
            return self.log("ERROR: %s" % e)
        self.log("Looking for a random server...")

        def work():
            server = random_server(place)
            self.bus.run.emit(lambda: self.use_server(server))
        self.background(work)

    def picker(self, title, width, delegate, parent=None):
        dlg = QDialog(parent or self)
        dlg.setWindowTitle(title)
        dlg.resize(width, 620)
        dlg.setMinimumSize(440, 380)
        col = QVBoxLayout(dlg)
        col.setContentsMargins(14, 12, 14, 12)
        top = QHBoxLayout()
        status = QLabel(objectName="dim", wordWrap=True)
        status.setContentsMargins(2, 0, 0, 0)
        grid = TileGrid(delegate)
        select = QPushButton("Select", objectName="accent", autoDefault=False)
        select.setMinimumWidth(110)
        select.clicked.connect(lambda _=False: dlg.accept() if grid.currentItem()
                               else status.setText("Click an item first."))
        grid.itemDoubleClicked.connect(lambda _: dlg.accept())
        col.addLayout(top)
        col.addWidget(status)
        col.addWidget(grid, 1)
        col.addWidget(select, 0, Qt.AlignHCenter)
        return dlg, top, status, grid

    @staticmethod
    def add_tile(grid, data):
        item = QListWidgetItem(grid)
        item.setData(TILE_ROLE, data)
        return item

    @staticmethod
    def make_icon(data):
        picture = QPixmap()
        picture.loadFromData(data)
        return QIcon(picture)

    def search_game(self, parent=None, on_pick=None):
        dlg, top, status, grid = self.picker("Search game", 780, GameDelegate, parent)
        query = QLineEdit()
        go = QPushButton("Search", objectName="accent", autoDefault=False)
        top.addWidget(query, 1)
        top.addWidget(go)
        status.setText("Type a game name and press Enter.")
        token = [0]

        def ui(tok, fn):
            # results of an older search or of a closed window are dropped
            self.bus.run.emit(lambda: tok == token[0] and fn())

        def work(text, tok):
            try:
                games = search_games(text)
            except Exception as e:
                return ui(tok, lambda e=e: status.setText("Search failed: %s" % e))
            tiles = {}

            def fill():
                status.setText("%d games - click to select, double-click to pick." % len(games)
                               if games else "No games found.")
                for g in games:
                    tiles[g["place"]] = self.add_tile(grid, g)
                grid.verticalScrollBar().setValue(0)
            ui(tok, fill)
            urls = fetch_game_icons([g.get("universe") for g in games])

            def load_one(g, url):
                if tok != token[0]:
                    return
                try:
                    data = requests.get(url, headers=UA, timeout=15).content
                except Exception:
                    return
                ui(tok, lambda: tiles[g["place"]].setData(
                    PIX_ROLE, tile_pixmap(data, GameDelegate.ICON, 14, grid)))
            with ThreadPoolExecutor(6) as pool:
                for g in games:
                    url = urls.get(str(g.get("universe")))
                    if url:
                        pool.submit(load_one, g, url)

        def search():
            text = query.text().strip()
            if not text:
                return
            token[0] += 1
            grid.clear()
            status.setText("Searching...")
            self.log("Searching games: %s" % text)
            self.background(work, text, token[0])

        query.returnPressed.connect(search)
        go.clicked.connect(lambda _=False: search())
        query.setFocus()
        picked = dlg.exec() and grid.currentItem()
        token[0] += 1
        if picked:
            game = grid.currentItem().data(TILE_ROLE)
        if picked and on_pick:
            on_pick(game["place"])
        elif picked:
            self.place.setCurrentText(game["place"])
            if self.mode_key() not in ("game", "server"):
                self.radios["game"].setChecked(True)
            self.log("Game selected: %s (%s)" % (game["name"], game["place"]))
        dlg.deleteLater()

    def pick_server(self, parent=None, place_text=None, on_pick=None):
        dlg, top, status, grid = self.picker("Pick server", 900, ServerDelegate, parent)
        place_edit = QLineEdit(self.values["game"] if place_text is None else place_text, placeholderText="Place ID or link")
        refresh = QPushButton("Refresh", objectName="accent", autoDefault=False)
        sort = QComboBox()
        sort.addItems(["Most players", "Fewest players", "Best ping"])
        top.addWidget(place_edit, 1)
        top.addWidget(refresh)
        top.addWidget(QLabel("Sort"))
        top.addWidget(sort)
        token = [0]

        def ui(tok, fn):
            self.bus.run.emit(lambda: tok == token[0] and fn())

        def work(place, how, tok):
            try:
                orders = ("Desc", "Asc") if how == "Best ping" else (("Asc",) if how == "Fewest players" else ("Desc",))
                found = {s["id"]: s for order in orders for s in fetch_servers(place, 100, order)}
            except Exception as e:
                return ui(tok, lambda e=e: status.setText("Failed: %s" % e))
            servers = list(found.values())
            if how == "Best ping":
                servers.sort(key=lambda x: x["ping"] if isinstance(x.get("ping"), (int, float)) else 10 ** 6)

            def fill():
                status.setText("%d servers, sorted by: %s. Click to select, double-click to pick."
                               % (len(servers), how.lower()))
                for sv in servers:
                    self.add_tile(grid, sv)
            ui(tok, fill)
            name, url = fetch_place_info(place)
            data = requests.get(url, headers=UA, timeout=15).content if url else None

            def decorate():
                if name:
                    dlg.setWindowTitle("Pick server - " + name)
                pix = tile_pixmap(data, ServerDelegate.ICON, 12, grid) if data else None
                for i in range(grid.count()):
                    grid.item(i).setData(LETTER_ROLE, (name or "?")[:1].upper())
                    grid.item(i).setData(PIX_ROLE, pix)
            ui(tok, decorate)

        def load():
            token[0] += 1
            grid.clear()
            try:
                place = parse_place(place_edit.text())
            except RuntimeError as e:
                return status.setText(str(e))
            status.setText("Loading servers...")
            self.background(work, place, sort.currentText(), token[0])

        place_edit.returnPressed.connect(load)
        refresh.clicked.connect(lambda _=False: load())
        sort.currentTextChanged.connect(lambda _: load())
        load()
        picked = dlg.exec() and grid.currentItem()
        token[0] += 1
        if picked and on_pick:
            on_pick(place_edit.text(), grid.currentItem().data(TILE_ROLE))
        elif picked:
            self.place.setCurrentText(place_edit.text())
            self.use_server(grid.currentItem().data(TILE_ROLE))
        dlg.deleteLater()

    def options(self):
        return dict(OPT_DEFAULTS, **(self.settings.get("opts") or {}))

    # ----- settings and appearance -----
    def build_settings_tab(self, tabs):
        page = QWidget()
        form = QFormLayout(page)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(page)
        tabs.addTab(scroll, "Settings")
        opts = self.options()

        def heading(text):
            form.addRow(QLabel("<b style='color:#a9c0ff'>%s</b>" % text))

        def check(key, title):
            box = QCheckBox(title)
            box.setChecked(bool(opts.get(key)))
            box.toggled.connect(lambda on: self.save_option(key, on))
            form.addRow(box)

        def number(key, title, low, high):
            spin = NumBox(minimum=low, maximum=high, value=int(opts[key]))
            spin.valueChanged.connect(lambda v: self.save_option(key, v))
            form.addRow(title, spin)

        def period(key, title, low, high):
            form.addRow(title, UnitBox(int(opts[key]), low, high, TIME_SEC,
                                       lambda v: self.save_option(key, int(v))))

        def choice(key, title, labels):
            box = QComboBox()
            for value, label in labels.items():
                box.addItem(label, value)
            box.setCurrentIndex(max(0, box.findData(opts[key])))
            box.setMinimumContentsLength(20)
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.currentIndexChanged.connect(lambda _: self.save_option(key, box.currentData()))
            form.addRow(title, box)

        def button(title, slot, name=""):
            b = QPushButton(title, objectName=name)
            b.clicked.connect(lambda _=False: slot())
            form.addRow(b)

        self.build_update_section(form)

        heading("Roblox")
        button("Restart multi", self.restart_multi)
        button("Close all Roblox", self.close_all_roblox, "danger")
        if not is_admin():
            button("Restart as administrator", relaunch_as_admin)

        heading("Launching")
        form.addRow("Delay between accounts, sec", self.delay)
        choice("launch_method", "Launch method", LAUNCH_LABELS)
        check("run_as_admin", "Ask for administrator rights when the app starts")
        check("keep_multi", "Keep multi-instance active after this app is closed")
        check("close_prev", "Close the account's old window before launching")
        number("max_windows", "Max windows (0 = no limit)", 0, 100)
        check("refresh_cookie", "Refresh cookie before launching (signs out other devices)")

        heading("Accounts")
        check("show_status", "Show online / in-game status")
        period("status_every", "Update statuses every", 5, 3600)
        check("check_logins", "Check all saved logins when the app starts")

        heading("Automation")
        form.addRow(self.relaunch)
        period("watch_every", "Check clients every", 5, 3600)
        check("relaunch_left", "Relaunch if it left the game (needs auto relaunch)")
        check("crash_breaker", "Stop after several failed relaunches")
        number("give_up", "Relaunch attempts", 1, 50)
        choice("afk_action", "Anti-AFK action", AFK_LABELS)
        check("afk_lock", "Block your input while Anti-AFK works")

        heading("Window")
        check("qt_tray", "Close button hides to tray")

    def save_option(self, key, value):
        self.save_value("opts", key, value)

    def restart_multi(self):
        self.multi.start()
        self.log("Multi-instance is active." if self.multi.active
                 else "Roblox is still running. Close it or press Close all Roblox.")

    def close_all_roblox(self):
        if QMessageBox.question(self, "Close Roblox", "Close ALL running Roblox clients?") == QMessageBox.Yes:
            self.stop_all()
            QTimer.singleShot(1500, self.restart_multi)

    def build_appearance_tab(self, tabs):
        page = QWidget()
        col = QVBoxLayout(page)
        col.setSpacing(8)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(page)
        tabs.addTab(scroll, "Appearance")
        page.setMinimumWidth(300)    # the page follows the window, no sideways scrolling
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        col.addWidget(QLabel("Theme", objectName="section"))
        grid = FlowLayout(spacing=8)
        self.theme_tiles = []
        for i, (key, title, _accent, colors) in enumerate(THEMES):
            tile = ThemeTile(key, title, colors)
            tile.clicked.connect(lambda _=False, k=key: self.set_theme(k))
            grid.addWidget(tile)
            self.theme_tiles.append(tile)
        col.addLayout(grid)

        col.addWidget(QLabel("Custom color", objectName="section"))
        picker = QHBoxLayout()
        self.sv_area, self.hue_bar = ColorArea(), ColorArea(hue_only=True)
        self.sv_area.changed.connect(lambda *_: self.picked_color())
        self.hue_bar.changed.connect(lambda *_: self.picked_color())
        picker.addWidget(self.sv_area)
        picker.addWidget(self.hue_bar)
        picker.addStretch(1)
        col.addLayout(picker)
        row = QHBoxLayout()
        self.color_dot = QFrame()
        self.color_dot.setFixedSize(30, 30)
        self.hex_field = QLineEdit()
        self.hex_field.setMaximumWidth(110)
        self.hex_field.editingFinished.connect(self.typed_color)
        copy = QPushButton("Copy")
        copy.clicked.connect(lambda _=False: QApplication.clipboard().setText(self.hex_field.text()))
        for w in (self.color_dot, self.hex_field, copy):
            row.addWidget(w)
        row.addStretch(1)
        col.addLayout(row)

        self.look_sliders = {}

        def slider(key, title, low, high):
            line = QHBoxLayout()
            name = QLabel(title)
            name.setFixedWidth(120)
            bar = QSlider(Qt.Horizontal, minimum=low, maximum=high)
            bar.setMinimumWidth(60)
            bar.setMaximumWidth(200)
            value = QLabel()
            bar.valueChanged.connect(lambda v: value.setText("%d%%" % v))
            bar.valueChanged.connect(lambda v: self.change_look(**{key: v}))
            line.addWidget(name)
            line.addWidget(bar, 1)
            line.addWidget(value)
            line.addStretch(0)
            col.addLayout(line)
            self.look_sliders[key] = (bar, value)

        slider("intensity", "Accent intensity", 20, 100)

        col.addWidget(QLabel("Background", objectName="section"))
        self.bg_box = QComboBox()
        self.bg_box.setMaximumWidth(220)
        for key, title in (("theme", "Theme wallpaper"), ("image", "My picture"), ("none", "Solid dark")):
            self.bg_box.addItem(title, key)
        self.bg_box.activated.connect(lambda _: self.pick_background())
        choose = QPushButton("Choose picture...")
        choose.clicked.connect(lambda _=False: self.pick_image())
        row = QHBoxLayout()
        row.addWidget(self.bg_box)
        row.addWidget(choose)
        row.addStretch(1)
        col.addLayout(row)
        slider("glass", "Panel opacity", 25, 100)
        slider("dim", "Background dim", 0, 85)

        reset = QPushButton("Reset look")
        reset.clicked.connect(lambda _=False: self.reset_look())
        col.addWidget(reset, 0, Qt.AlignLeft)
        col.addStretch(1)

        self.look = load_look()
        self.look_timer = QTimer(self, singleShot=True, interval=120)
        self.look_timer.timeout.connect(self.apply_look)
        self.sync_look()

    def sync_look(self):
        # put the saved values into the controls without firing their signals
        for key, (bar, value) in self.look_sliders.items():
            bar.blockSignals(True)
            bar.setValue(int(self.look[key]))
            bar.blockSignals(False)
            value.setText("%d%%" % bar.value())
        self.bg_box.setCurrentIndex(max(0, self.bg_box.findData(self.look["background"])))
        self.sync_color()

    def sync_color(self, move=True):
        c = QColor(self.look["base"])
        if move:
            hue = max(0.0, c.hsvHueF())
            self.hue_bar.y = self.sv_area.hue = hue
            self.sv_area.x, self.sv_area.y = c.hsvSaturationF(), 1 - c.valueF()
        self.sv_area.update()
        self.hue_bar.update()
        self.hex_field.setText(c.name().upper())
        self.color_dot.setStyleSheet("background: %s; border-radius: 15px;" % c.name())
        for tile in self.theme_tiles:
            tile.setChecked(tile.key == self.look["theme"])
            tile.update()

    def change_look(self, **values):
        self.look.update(values)
        self.look_timer.start()

    def apply_look(self):
        look = self.look
        self.save_value(None, "accent", look["base"])
        self.save_value(None, "look", {k: look[k] for k in LOOK_DEFAULTS})
        LOOK.update(look, accent=shade_accent(look["base"], look["intensity"]))
        app = QApplication.instance()
        # no app.setStyleSheet here: it restyles every widget and freezes the window
        self.style_presets()
        self.style_monitor()
        for w in app.topLevelWidgets():
            if w.isVisible():
                paint_titlebar(w)
        for w in app.allWidgets():
            if w.isVisible():
                app.skin.paint(w)
                w.update()

    def set_theme(self, key):
        accent = next(t[2] for t in THEMES if t[0] == key)
        self.change_look(theme=key, base=accent, background="theme")
        self.sync_look()

    def picked_color(self):
        self.sv_area.hue = min(self.hue_bar.y, 0.999)
        color = QColor.fromHsvF(self.sv_area.hue, self.sv_area.x, 1 - self.sv_area.y).name()
        self.change_look(theme="custom", base=color)
        self.sync_color(move=False)

    def typed_color(self):
        text = self.hex_field.text().strip().lstrip("#")
        if re.fullmatch(r"[0-9a-fA-F]{6}", text) and "#" + text.lower() != self.look["base"].lower():
            self.change_look(theme="custom", base="#" + text.lower())
        self.sync_color()

    def pick_background(self):
        key = self.bg_box.currentData()
        if key == "image" and not os.path.exists(self.look["image"]):
            self.pick_image()
        else:
            self.change_look(background=key)

    def pick_image(self):
        path = QFileDialog.getOpenFileName(self, "Background picture", "", "Images (*.png *.jpg *.jpeg *.bmp *.webp)")[0]
        if path and not QPixmap(path).isNull():
            self.change_look(image=path, background="image")
        self.sync_look()

    def reset_look(self):
        self.change_look(**dict(LOOK_DEFAULTS, theme="midnight", base=THEMES[0][2]))
        self.sync_look()

    def paintEvent(self, event):
        mode = LOOK.get("background", "theme")
        if mode == "none":
            return
        key = (self.width(), self.height(), mode, LOOK.get("theme"), LOOK.get("accent"),
               LOOK.get("image"), LOOK.get("dim"), LOOK.get("intensity"))
        if getattr(self, "wall_key", None) != key:
            w, h = self.width(), self.height()
            wall = QPixmap(w, h)
            p = QPainter(wall)
            p.setRenderHint(QPainter.Antialiasing)
            picture = QPixmap(LOOK.get("image", "")) if mode == "image" else QPixmap()
            if picture.isNull():
                colors = wallpaper_colors(LOOK.get("theme"), LOOK.get("accent"))
                paint_wallpaper(p, w, h, [shade_accent(c, LOOK.get("intensity", 100)) for c in colors])
            else:
                picture = picture.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                p.drawPixmap((w - picture.width()) // 2, (h - picture.height()) // 2, picture)
            p.fillRect(0, 0, w, h, QColor(0, 0, 0, round(LOOK.get("dim", 0) * 2.55)))
            p.end()
            self.wall, self.wall_key = wall, key
        QPainter(self).drawPixmap(0, 0, self.wall)

    # ----- help -----
    def build_help_tab(self, tabs):
        page = QWidget()
        col = QVBoxLayout(page)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(page)
        tabs.addTab(scroll, "Help")
        for title, body in HELP:
            col.addWidget(QLabel("<b style='color:#a9c0ff'>%s</b>" % title))
            text = QLabel(body, wordWrap=True)
            text.setTextFormat(Qt.PlainText)
            col.addWidget(text)
        col.addStretch(1)

    def startup_check(self):
        bad = []
        for a in list(self.accounts):
            if self.closing.is_set():
                return
            try:
                get_user_full(load_cookie(a["id"]))
                continue
            except requests.RequestException:
                continue    # no internet right now: say nothing
            except RuntimeError as e:
                if not str(e).startswith(("HTTP 401", "HTTP 403")):
                    continue
            except Exception:
                pass
            bad.append(a["name"])
            self.bus.run.emit(lambda u=a["id"]: (self.invalid.add(u), self.refresh()))
        if bad:
            text = "Roblox signed out %d saved login(s): %s" % (len(bad), ", ".join(bad))
            self.log(text)
            self.notify("ev_signout", text)
        elif self.accounts:
            self.log("All saved logins are still valid.")

    # ----- presets (same format as the old program) -----
    def style_presets(self):
        accent = accent_color()
        self.presets_page.setStyleSheet(
            "QFrame#presetBar { background: %s; border: 1px solid %s; border-radius: 14px; }"
            "QLabel#presetTitle { font-size: 11pt; font-weight: bold; } QLabel#presetDim { color: #8a91a6; }"
            "QLineEdit { border-radius: 9px; padding: 7px 10px; }"
            "QPushButton#presetTool { background: %s; border: 1px solid %s; border-radius: 8px;"
            " padding: 7px 12px; } QPushButton#presetTool:hover { border-color: %s; }"
            "QPushButton#presetRun { background: %s; border: 1px solid %s; border-radius: 8px; color: #ffffff;"
            " font-weight: bold; padding: 7px 16px; } QPushButton#presetRun:hover { background: %s; }"
            % (mix("#11121a", accent, 0.13), mix("#262c39", accent, 0.5),
               mix("#171b24", accent, 0.18), mix("#2d3445", accent, 0.45), accent,
               mix("#171b24", accent, 0.75), accent, accent))

    def build_presets_tab(self, tabs):
        page = ResizeWatch()
        col = QVBoxLayout(page)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(page)
        tabs.addTab(scroll, "Presets")
        page.setMinimumWidth(300)    # the page follows the window, no sideways scrolling
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.preset_pictures = {}

        def heading(text):
            col.addWidget(QLabel("<b style='color:#a9c0ff'>%s</b>" % text))

        def button(text, slot, name="presetTool"):
            b = QPushButton(text, objectName=name)
            b.setProperty("swatch", True)
            b.clicked.connect(lambda _=False, f=slot: f())
            return b

        accent = accent_color()
        self.presets_page = page
        page.setProperty("swatch", True)
        self.style_presets()
        bar = QFrame(objectName="presetBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(14)
        texts = QVBoxLayout()
        texts.addWidget(QLabel("Save what is running now", objectName="presetTitle", wordWrap=True))
        texts.addWidget(QLabel("Save your current setup as a preset.", objectName="presetDim", wordWrap=True))
        row.addLayout(texts)
        self.preset_name = QLineEdit(placeholderText="Preset name...")
        row.addWidget(self.preset_name, 1)
        row.addWidget(button("Save as preset", self.save_preset, "presetRun"))
        col.addWidget(bar)
        # narrow window: the title, the name field and the button go under each other
        page.resized.connect(lambda width, box=row: box.setDirection(
            QBoxLayout.TopToBottom if width < 620 else QBoxLayout.LeftToRight))

        row = QHBoxLayout()
        row.addWidget(QLabel("Your presets", objectName="presetTitle"))
        row.addStretch(1)
        self.preset_search = QLineEdit(placeholderText="Search preset...")
        self.preset_search.setMinimumWidth(100)
        self.preset_search.setMaximumWidth(220)
        self.preset_search.textChanged.connect(lambda _: self.filter_presets())
        row.addWidget(self.preset_search)
        sort = button("Sort", lambda: self.preset_sort_menu(sort))
        row.addWidget(sort)
        row.addWidget(button("+ New", lambda: self.edit_preset(None)))
        col.addLayout(row)

        self.presets = PresetList()
        self.presets.setProperty("swatch", True)
        self.presets.setSpacing(6)
        self.presets.setItemDelegate(PresetDelegate(self))
        self.presets.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.presets.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.presets.setMouseTracking(True)
        self.presets.setStyleSheet("QListWidget { background: transparent; border: none; padding: 0; }")
        self.presets.setMinimumHeight(220)
        self.presets.setResizeMode(QListWidget.Adjust)    # cards follow the window width
        self.presets.itemDoubleClicked.connect(lambda _: self.edit_preset(self.preset_index()))
        col.addWidget(self.presets, 1)    # takes all the free height

        heading("Options")
        opts = self.preset_options()
        for key, text in (("rejoin_exact", "Rejoin the exact same servers (Job ID)"),
                          ("arrange_after", "Arrange the windows after launching"),
                          ("close_first", "Close all running Roblox windows first")):
            box = QCheckBox(text)
            box.setChecked(bool(opts.get(key)))
            box.toggled.connect(lambda on, k=key: self.save_value("preset_opts", k, on))
            col.addWidget(box)
        line = QHBoxLayout()
        line.addWidget(QLabel("Run at startup"))
        self.startup = QComboBox()
        line.addWidget(self.startup, 1)
        col.addLayout(line)
        self.startup.currentIndexChanged.connect(
            lambda i: self.save_value(None, "startup_preset", self.startup.currentText() if i > 0 else ""))
        self.show_presets()
        QTimer.singleShot(3000, self.run_startup_preset)

    def preset_options(self):
        return dict({"arrange_after": True, "close_first": False, "rejoin_exact": False},
                    **(self.settings.get("preset_opts") or {}))

    def load_presets(self):
        return load_settings().get("presets") or []

    def show_presets(self):
        keep = self.preset_index()
        presets = self.load_presets()
        self.presets.clear()
        order = list(range(len(presets)))
        sort = self.settings.get("preset_sort", "saved")
        if sort == "name":
            order.sort(key=lambda i: presets[i]["name"].lower())
        elif sort == "newest":
            order.sort(key=lambda i: -(presets[i].get("saved") or 0))
        for i in order:
            item = QListWidgetItem(self.presets)
            item.setData(Qt.UserRole, presets[i])
            item.setData(Qt.UserRole + 1, i)
            holder = QWidget(objectName="presetHolder")
            holder.setStyleSheet("QWidget#presetHolder { background: transparent; }")
            line = QHBoxLayout(holder)
            line.setContentsMargins(0, 0, 18, 0)
            line.addStretch(1)
            for text, tip, name, action in (("Run", "Start this preset", "presetRun", self.run_preset),
                                            ("Edit", "Change name, picture, destination and accounts", "presetTool",
                                             lambda: self.edit_preset(self.preset_index())),
                                            ("\u22ef", "More", "presetTool", None)):
                b = QPushButton(text, objectName=name)
                b.setToolTip(tip)
                b.setProperty("swatch", True)
                if text == "Run":
                    b.setMinimumWidth(76)
                b.clicked.connect(lambda _=False, it=item, f=action, w=b: self.preset_action(it, f, w))
                line.addWidget(b, 0, Qt.AlignVCenter)
            self.presets.setItemWidget(item, holder)
            if i == keep:
                self.presets.setCurrentItem(item)
        self.filter_presets()
        chosen = load_settings().get("startup_preset") or ""
        self.startup.blockSignals(True)
        self.startup.clear()
        self.startup.addItems(["(none)"] + [x["name"] for x in presets])
        self.startup.setCurrentText(chosen if chosen in [x["name"] for x in presets] else "(none)")
        self.startup.blockSignals(False)

    def store_presets(self, presets):
        self.save_value(None, "presets", presets)
        self.show_presets()

    def preset_picture(self, name):
        if not name:
            return None
        if name not in self.preset_pictures:
            picture = QPixmap(os.path.join(PRESET_IMG_DIR, name))
            self.preset_pictures[name] = None if picture.isNull() else picture
        return self.preset_pictures[name]

    def preset_index(self):
        # place of the selected card in the saved list (the cards can be sorted differently)
        item = self.presets.currentItem()
        return item.data(Qt.UserRole + 1) if item else -1

    def filter_presets(self):
        wanted = self.preset_search.text().strip().lower()
        for n in range(self.presets.count()):
            item = self.presets.item(n)
            item.setHidden(wanted not in item.data(Qt.UserRole)["name"].lower())

    def preset_action(self, item, action, button):
        self.presets.setCurrentItem(item)
        if action:
            return action()
        menu = QMenu(self)
        for text, slot in (("Update with what is running", self.update_preset), ("Rename", self.rename_preset),
                           ("Details", self.preset_details), ("Delete", self.delete_preset)):
            menu.addAction(text).triggered.connect(lambda _=False, f=slot: QTimer.singleShot(0, f))
        menu.exec(button.mapToGlobal(QPoint(0, button.height() + 4)))

    def preset_sort_menu(self, button):
        menu = QMenu(self)
        for key, text in (("saved", "Saved order"), ("newest", "Newest first"), ("name", "By name")):
            a = menu.addAction(text)
            a.setCheckable(True)
            a.setChecked(self.settings.get("preset_sort", "saved") == key)
            a.triggered.connect(lambda _=False, k=key: (self.save_value(None, "preset_sort", k),
                                                        self.show_presets()))
        menu.exec(button.mapToGlobal(QPoint(0, button.height() + 4)))

    def current_preset(self):
        row, presets = self.preset_index(), self.load_presets()
        if 0 <= row < len(presets):
            return row, presets
        self.log("Select a preset first.")
        return None, presets

    def snapshot(self, name):
        running = [u for u, proc in self.procs.items() if proc.poll() is None]
        ids = running or [a["id"] for a in self.selected()]
        if not ids:
            self.log("Nothing to save: start some accounts or select them on the left first.")
            return None
        return {"name": name, "saved": time.time(), "accounts": ids,
                "runs": {u: {"params": self.wanted[u][1], "desc": self.wanted[u][2]}
                         for u in ids if u in self.wanted},
                "mode": self.mode_key(), "place": self.values["game"], "job": self.job.text(),
                "private": self.values["private"], "player": self.values["player"],
                "layout": self.layout_config(), "delay": self.delay.text(),
                "priority": self.settings.get("priority", "Normal"),
                "auto_prio": bool(self.settings.get("auto_priority"))}

    def save_preset(self):
        presets = self.load_presets()
        name = self.preset_name.text().strip() or "Preset %d" % (len(presets) + 1)
        preset = self.snapshot(name)
        if not preset:
            return
        if any(x["name"] == name for x in presets) and QMessageBox.question(
                self, "Preset exists", "Replace '%s'?" % name) != QMessageBox.Yes:
            return
        self.store_presets([x for x in presets if x["name"] != name] + [preset])
        self.log("Preset saved: %s (%d account(s))." % (name, len(preset["accounts"])))

    def update_preset(self):
        row, presets = self.current_preset()
        if row is None or QMessageBox.question(
                self, "Update preset",
                "Replace '%s' with what is running now?" % presets[row]["name"]) != QMessageBox.Yes:
            return
        preset = self.snapshot(presets[row]["name"])
        if preset:
            preset["image"] = presets[row].get("image")
            presets[row] = preset
            self.store_presets(presets)

    def rename_preset(self):
        row, presets = self.current_preset()
        if row is None:
            return
        old = presets[row]["name"]
        name, ok = QInputDialog.getText(self, "Rename preset", "New name:", QLineEdit.Normal, old)
        name = name.strip()
        if not ok or not name or name == old:
            return
        if any(x["name"] == name for x in presets):
            return self.log("A preset called '%s' already exists." % name)
        if load_settings().get("startup_preset") == old:
            self.save_value(None, "startup_preset", name)
        presets[row]["name"] = name
        self.store_presets(presets)

    def delete_preset(self):
        row, presets = self.current_preset()
        if row is None or QMessageBox.question(
                self, "Delete preset", "Delete '%s'?" % presets[row]["name"]) != QMessageBox.Yes:
            return
        del presets[row]
        self.store_presets(presets)

    def preset_details(self):
        row, presets = self.current_preset()
        if row is None:
            return
        preset = presets[row]
        names = {a["id"]: a["name"] for a in self.accounts}
        ids = preset.get("accounts") or []
        runs = preset.get("runs") or {}
        lines = ["Accounts (%d), in launch order:" % len(ids)]
        for n, uid in enumerate(ids, 1):
            run = runs.get(str(uid)) or runs.get(uid)
            lines.append("  %d. %s%s" % (n, names.get(uid, "(deleted account)"), "  -  " + run["desc"] if run else ""))
        lines += ["", "Delay between accounts: %s s" % preset.get("delay", "-"),
                  "Priority: %s" % preset.get("priority", "-")]
        QMessageBox.information(self, "Preset: %s" % preset["name"], "\n".join(lines))

    def edit_preset(self, row):
        presets = self.load_presets()
        if row is not None and not 0 <= row < len(presets):
            return self.log("Select a preset first.")
        old = presets[row] if row is not None else {}
        keys = ("mode", "place", "job", "private", "player")
        current = {"mode": self.mode_key(), "place": self.values["game"], "job": self.job.text(),
                   "private": self.values["private"], "player": self.values["player"]}
        start = {k: str(old.get(k, "") if old else current[k]) for k in keys}
        dlg = QDialog(self)
        dlg.setWindowTitle("Edit preset" if old else "New preset")
        dlg.resize(880, 620)
        dlg.setMinimumSize(760, 560)
        root = QVBoxLayout(dlg)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        def button(text, slot, name=""):
            b = QPushButton(text, objectName=name, autoDefault=False)
            b.setProperty("wide", True)
            b.setMinimumHeight(32)
            b.clicked.connect(lambda _=False, f=slot: f())
            return b

        def card(title):
            frame = QFrame(objectName="card")
            box = QVBoxLayout(frame)
            box.setContentsMargins(14, 12, 14, 12)
            box.setSpacing(10)
            box.addWidget(QLabel(title, objectName="section"))
            return frame, box

        # header: picture and name
        image = [old.get("image")]
        header = QHBoxLayout()
        header.setSpacing(12)
        shown = QLabel(alignment=Qt.AlignCenter)
        shown.setFixedSize(72, 72)

        def preview():
            picture = self.preset_picture(image[0])
            if picture is None:
                shown.setText("No picture")
            else:
                shown.setPixmap(picture.scaled(72, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation))

        def choose():
            path, _ = QFileDialog.getOpenFileName(dlg, "Choose a picture", "",
                                                  "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)")
            if not path:
                return
            picture = QPixmap(path)
            if picture.isNull():
                return QMessageBox.information(dlg, "Picture", "Could not open this picture.")
            side = min(picture.width(), picture.height())
            picture = picture.copy((picture.width() - side) // 2, (picture.height() - side) // 2, side, side)
            os.makedirs(PRESET_IMG_DIR, exist_ok=True)
            image[0] = "%d.png" % time.time_ns()
            picture.scaled(256, 256, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).save(
                os.path.join(PRESET_IMG_DIR, image[0]))
            preview()

        def clear():
            image[0] = None
            preview()

        header.addWidget(shown)
        titles = QVBoxLayout()
        name = QLineEdit(old.get("name", ""), placeholderText="Preset name")
        name.setMinimumHeight(34)
        titles.addWidget(name)
        pictures = QHBoxLayout()
        pictures.addWidget(button("Choose picture...", choose))
        pictures.addWidget(button("Remove picture", clear))
        pictures.addStretch(1)
        titles.addLayout(pictures)
        header.addLayout(titles, 1)
        root.addLayout(header)
        preview()

        body = QHBoxLayout()
        body.setSpacing(12)
        root.addLayout(body, 1)

        # left card: where the accounts go
        left, form = card("Destination")
        body.addWidget(left, 3)
        cards = QGridLayout()
        cards.setSpacing(8)
        modes = {}
        for n, (key, title, hint) in enumerate((("game", "Join a game", "Any public server"),
                                                ("server", "Specific server", "By Job ID"),
                                                ("private", "Private server", "VIP server link"),
                                                ("player", "Follow a player", "By username"))):
            modes[key] = ModeCard(title, hint)
            cards.addWidget(modes[key], n // 2, n % 2)
        form.addLayout(cards)

        def field(text, value, placeholder, extra=()):
            box = QWidget()
            col = QVBoxLayout(box)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(6)
            col.addWidget(QLabel(text, objectName="dim"))
            line = QHBoxLayout()
            edit = QLineEdit(value, placeholderText=placeholder)
            edit.setMinimumHeight(32)
            line.addWidget(edit, 1)
            for title, slot in extra:
                line.addWidget(button(title, slot))
            col.addLayout(line)
            form.addWidget(box)
            return box, edit

        def server_picked(place_text, server):
            place.setText(place_text)
            job.setText(server["id"])

        def random_job():
            try:
                target = parse_place(place.text())
            except RuntimeError as e:
                return QMessageBox.information(dlg, "Preset", str(e))

            def work():
                server = random_server(target)
                self.bus.run.emit(lambda: alive[0] and job.setText(server["id"]))
            self.background(work)

        place_box, place = field("Place ID or link", start["place"], "1234567 or a game link", (
            ("Search game...", lambda: self.search_game(dlg, lambda found: place.setText(found))),))
        job_box, job = field("Job ID", start["job"], "Empty = random server", (
            ("Random", random_job),
            ("Pick server...", lambda: self.pick_server(dlg, place.text(), server_picked))))
        private_box, private = field("Private server link", start["private"],
                                     ".../games/ID?privateServerLinkCode=...")
        player_box, player = field("Username", start["player"], "Player to follow")

        game_card = QFrame(objectName="tile")
        game_line = QHBoxLayout(game_card)
        game_line.setContentsMargins(10, 8, 10, 8)
        game_icon = QLabel(alignment=Qt.AlignCenter)
        game_icon.setFixedSize(52, 52)
        game_title = QLabel(wordWrap=True)
        game_title.setTextFormat(Qt.PlainText)
        game_line.addWidget(game_icon)
        game_line.addWidget(game_title, 1)
        form.addWidget(game_card)

        runs = old.get("runs") or {}
        keep = QCheckBox("Keep each account's own saved server (%d)" % len(runs))
        keep.setChecked(bool(runs))
        keep.setVisible(bool(runs))
        form.addWidget(keep)
        form.addStretch(1)

        alive, token = [True], [0]
        lookup = QTimer(dlg, singleShot=True, interval=500)

        def mode():
            return next(k for k, c in modes.items() if c.isChecked())

        def load_game():
            token[0] += 1
            tok = token[0]
            game_icon.clear()
            try:
                target = parse_place(place.text())
            except RuntimeError:
                return game_title.setText("No game selected")
            game_title.setText("Loading...")

            def work():
                title, url = fetch_place_info(target)
                try:
                    data = requests.get(url, headers=UA, timeout=15).content if url else None
                except requests.RequestException:
                    data = None

                def show():
                    if not alive[0] or tok != token[0]:
                        return
                    game_title.setText(title or "Place %s" % target)
                    if data:
                        game_icon.setPixmap(tile_pixmap(data, 52, 10, game_icon))
                self.bus.run.emit(show)
            self.background(work)

        def show_fields():
            key = mode()
            place_box.setVisible(key in ("game", "server"))
            game_card.setVisible(key in ("game", "server"))
            job_box.setVisible(key == "server")
            private_box.setVisible(key == "private")
            player_box.setVisible(key == "player")

        def touched(*_):
            keep.setChecked(False)

        def mode_changed(on):
            if on:
                touched()
                show_fields()

        modes.get(start["mode"], modes["game"]).setChecked(True)
        for c in modes.values():
            c.toggled.connect(mode_changed)
        for edit in (place, job, private, player):
            edit.textChanged.connect(touched)
        place.textChanged.connect(lambda _: lookup.start())
        lookup.timeout.connect(load_game)
        show_fields()
        load_game()

        # right card: accounts
        right, side = card("Accounts")
        body.addWidget(right, 2)
        search = QLineEdit(placeholderText="Search account...")
        side.addWidget(search)
        accounts = QListWidget()
        old_ids = old.get("accounts") or []
        chosen = old_ids if old else [a["id"] for a in self.selected()]
        # saved accounts come first, so their launch order is kept
        ordered = sorted(self.accounts, key=lambda a: old_ids.index(a["id"]) if a["id"] in old_ids else len(old_ids))
        for a in ordered:
            item = QListWidgetItem("%s   @%s" % (a.get("display") or a["name"], a["name"]), accounts)
            item.setData(Qt.UserRole, a["id"])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if a["id"] in chosen else Qt.Unchecked)
            if a["id"] in self.icons:
                item.setIcon(self.icons[a["id"]])
        side.addWidget(accounts, 1)
        count = QLabel(objectName="dim")

        def picked_ids():
            return [accounts.item(i).data(Qt.UserRole) for i in range(accounts.count())
                    if accounts.item(i).checkState() == Qt.Checked]

        def update_count(*_):
            count.setText("%d selected" % len(picked_ids()))

        def check_all(state):
            for i in range(accounts.count()):
                if not accounts.item(i).isHidden():
                    accounts.item(i).setCheckState(state)

        def filter_accounts(text):
            wanted = text.strip().lower()
            for i in range(accounts.count()):
                accounts.item(i).setHidden(wanted not in accounts.item(i).text().lower())

        accounts.itemChanged.connect(update_count)
        search.textChanged.connect(filter_accounts)
        tools = QHBoxLayout()
        tools.addWidget(count, 1)
        tools.addWidget(button("All", lambda: check_all(Qt.Checked)))
        tools.addWidget(button("None", lambda: check_all(Qt.Unchecked)))
        side.addLayout(tools)
        update_count()

        footer = QHBoxLayout()
        footer.addStretch(1)
        footer.addWidget(button("Cancel", dlg.reject))
        footer.addWidget(button("Save preset", dlg.accept, "accent"))
        root.addLayout(footer)

        def problem(values):
            if values["mode"] in ("game", "server"):
                try:
                    parse_place(values["place"])
                except RuntimeError as e:
                    return str(e)
            link = values["private"]
            if values["mode"] == "private" and not (re.search(r"/games/\d+", link)
                                                    and "privateServerLinkCode=" in link):
                return "Enter a full private server link."
            if values["mode"] == "player" and not values["player"].strip():
                return "Enter a username to follow."
            return None

        while dlg.exec():
            title = name.text().strip()
            ids = picked_ids()
            taken = any(x["name"] == title for i, x in enumerate(presets) if i != row)
            if not title or not ids or taken:
                QMessageBox.information(dlg, "Preset", "Enter a unique name and pick at least one account.")
                continue
            values = {"mode": mode(), "place": place.text().strip(), "job": job.text().strip(),
                      "private": private.text().strip(), "player": player.text().strip()}
            error = None if keep.isChecked() else problem(values)
            if error:
                QMessageBox.information(dlg, "Preset", error)
                continue
            preset = dict(old) if old else {
                "saved": time.time(), "layout": self.layout_config(), "delay": self.delay.text(),
                "priority": self.settings.get("priority", "Normal"),
                "auto_prio": bool(self.settings.get("auto_priority"))}
            preset.update(name=title, accounts=ids, image=image[0])
            if keep.isChecked():
                preset["runs"] = {u: r for u, r in runs.items() if str(u) in {str(i) for i in ids}}
            else:
                changed = bool(runs) or not old or any(values[k] != start[k] for k in keys)
                preset.update(values, runs={}, manual=changed or bool(old.get("manual")))
            if old:
                if load_settings().get("startup_preset") == old["name"]:
                    self.save_value(None, "startup_preset", title)
                presets[row] = preset
            else:
                presets.append(preset)
            self.store_presets(presets)
            break
        alive[0] = False
        dlg.deleteLater()

    def run_preset(self):
        row, presets = self.current_preset()
        if row is not None:
            self.start_preset(presets[row])

    def run_startup_preset(self):
        name = load_settings().get("startup_preset")
        preset = next((x for x in self.load_presets() if x["name"] == name), None)
        if preset:
            self.log("Running the startup preset '%s'" % name)
            self.start_preset(preset, auto=True)

    def start_preset(self, preset, auto=False):
        saved = preset.get("accounts") or []
        by_id = {a["id"]: a for a in self.accounts}
        accs = [by_id[u] for u in saved if u in by_id] if saved else self.selected()
        if len(accs) < len(saved):
            self.log("%d saved account(s) no longer exist and are skipped." % (len(saved) - len(accs)))
        if preset.get("priority") in PRIORITIES:
            self.save_value(None, "priority", preset["priority"])
            self.save_value(None, "auto_priority", bool(preset.get("auto_prio")))
        self.start_launch(accs, preset, auto)

    # ----- tray -----
    def build_tray(self):
        self.quitting = False
        icon = QApplication.windowIcon()
        if icon.isNull():
            icon = self.style().standardIcon(QStyle.SP_ComputerIcon)
        self.tray = QSystemTrayIcon(icon, self)
        menu = QMenu(self)
        menu.addAction("Open", self.showNormal)
        menu.addAction("Exit", self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda why: why == QSystemTrayIcon.Trigger and self.showNormal())
        self.tray.show()

    # ----- auto-update -----
    def build_update_section(self, form):
        self.upd_busy, self.upd_info, self.upd_result, self.upd_told = False, None, None, None
        self.upd_restart, self.banner_closed, self.my_hash, self.version = False, False, None, APP_VERSION
        form.addRow(QLabel("<b style='color:#a9c0ff'>Updates</b>"))
        self.upd_current = QLabel("Current version: %s" % dated(APP_VERSION, APP_DATE))
        self.upd_status = QLabel("Not checked yet.", wordWrap=True)
        self.upd_details = QLabel("", wordWrap=True, textFormat=Qt.PlainText)
        self.upd_details.setStyleSheet("color: #8a91a6")
        for widget in (self.upd_current, self.upd_status, self.upd_details):
            form.addRow(widget)
        for title, slot in (("Check for updates", self.check_updates), ("Update now", self.install_update)):
            b = QPushButton(title)
            b.clicked.connect(lambda _=False, f=slot: f())
            form.addRow(b)
        box = QCheckBox("Auto-update")
        box.setToolTip("When the app starts and a newer version is on GitHub, it is installed and the app restarts.\n"
                       "When off, a bar at the top tells you that your version is outdated.")
        box.setChecked(bool(self.settings.get("auto_update", False)))
        box.toggled.connect(lambda on: self.save_value(None, "auto_update", on))
        form.addRow(box)

    def start_updates(self):
        # called once, after the whole window has been built
        remove_old_exes()
        self.banner = QFrame(objectName="card")
        line = QHBoxLayout(self.banner)
        self.banner_label = QLabel("")
        line.addWidget(self.banner_label, 1)
        update = QPushButton("Update", objectName="accent")
        update.clicked.connect(lambda _=False: self.install_update())
        close = QPushButton("\u2715")
        close.clicked.connect(lambda _=False: self.dismiss_banner())
        line.addWidget(update)
        line.addWidget(close)
        self.layout().insertWidget(0, self.banner)
        self.banner.hide()
        self.upd_timer = QTimer(self, interval=UPDATE_CHECK_EVERY * 1000)
        self.upd_timer.timeout.connect(self.update_tick)
        self.upd_timer.start()
        self.check_updates(startup=True)

    def read_update_state(self):
        # runs in a background thread
        try:
            info = fetch_update_info()
            if self.my_hash is None and getattr(sys, "frozen", False):
                self.my_hash = file_sha256(sys.executable)    # hashed once: this is the running build
            return info, self.my_hash, None
        except Exception as e:
            return None, None, str(e)

    def check_updates(self, startup=False):
        if self.upd_busy:
            return
        self.upd_busy = True
        self.upd_status.setText("Checking GitHub...")

        def work():
            res = self.read_update_state()
            self.bus.run.emit(lambda: self.show_update_result(res, startup))
        self.background(work)

    def update_tick(self):
        # quiet check while the app is open: it never restarts the app by itself
        def done(res):
            if not self.upd_busy and not res[2] and res != self.upd_result:
                self.show_update_result(res, False)

        def work():
            res = self.read_update_state()
            self.bus.run.emit(lambda: done(res))
        if not self.upd_busy:
            self.background(work)

    def show_update_result(self, res, startup):
        info, mine, error = res
        self.upd_busy, self.upd_info, self.upd_result = False, None, res
        if error:
            self.log("Update check failed: %s" % error)
            self.upd_status.setText("Could not check for updates.")
            self.upd_details.setText(error)
            return self.show_banner()
        if mine == info["exe_sha256"]:
            self.version = info.get("version", APP_VERSION)
        elif mine and version_tuple(info.get("version")) > version_tuple(APP_VERSION):
            self.upd_info = info
            if self.upd_told != info.get("version"):
                self.upd_told = info.get("version")
                self.log("Update available: version %s (you have %s)." % (info.get("version"), self.version))
        version = dated(info.get("version", "?"), info.get("date"))
        if mine is None:
            self.upd_status.setText("Latest version: %s. Updating works only in the exe." % version)
        elif self.upd_info:
            self.upd_status.setText("Update available: version %s." % version)
        else:
            self.upd_status.setText("You have the latest version.")
        notes = info.get("changelog") or []
        self.upd_details.setText("What's new:\n" + "\n".join("- %s" % n for n in notes) if notes else "")
        self.upd_current.setText("Current version: %s" % dated(self.version, APP_DATE))
        self.setWindowTitle("Account Manager " + self.version)
        self.show_banner()
        if startup and self.upd_info and self.settings.get("auto_update", False):
            self.install_update(auto=True)

    def show_banner(self):
        if self.upd_info:
            self.banner_label.setText("Outdated version %s  \u2192  %s is available"
                                      % (self.version, dated(self.upd_info.get("version"), self.upd_info.get("date"))))
        self.banner.setVisible(bool(self.upd_info) and not self.banner_closed)

    def dismiss_banner(self):
        self.banner_closed = True
        self.show_banner()

    def set_update_text(self, text):
        self.upd_status.setText(text)
        self.banner_label.setText(text)

    def install_update(self, auto=False):
        info = self.upd_info
        if self.upd_busy:
            return
        if not info:
            return self.check_updates()
        if self.launching and not auto:
            return QMessageBox.information(self, "Update", "Wait until the accounts have launched, then update.")
        if not auto and QMessageBox.question(
                self, "Update", "Version %s is available. Install it now?\n\nThe app will restart. "
                "Your accounts and settings stay." % info.get("version", "?")) != QMessageBox.Yes:
            return
        self.upd_busy = True
        exe = sys.executable
        new = exe + ".new"

        def progress(pct):
            self.bus.run.emit(lambda: self.set_update_text("Downloading update... %d%%" % pct))

        def restart():
            self.upd_busy = True    # the new exe is in place, no further checks
            if self.launching:    # never restart in the middle of a launch
                return QTimer.singleShot(2000, restart)
            self.upd_restart = True
            self.quit_app()

        def done(error):
            self.upd_busy = False
            if error:
                self.upd_status.setText("Update failed.")
                self.upd_details.setText(error)
                self.log("Update failed: %s" % error)
                self.show_banner()
                if not auto:
                    QMessageBox.warning(self, "Update", "Update failed:\n%s" % error)
                return
            restart()

        def work():
            error = None
            try:
                download_update(info["exe_sha256"], new, progress)
                swap_exe(exe, new)
            except Exception as e:
                error = str(e)
                try:
                    os.remove(new)
                except OSError:
                    pass
            self.bus.run.emit(lambda: done(error))
        self.background(work)

    def quit_app(self):
        self.quitting = True
        self.close()
        QApplication.quit()

    # ----- performance: anti-AFK, efficiency, memory, graphics, FastFlags -----
    def build_extra_tab(self, tabs):
        page = QWidget()
        form = QFormLayout(page)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(page)
        tabs.addTab(scroll, "Performance")
        page.setMinimumWidth(300)    # the page follows the window, no sideways scrolling
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        perf = self.perf()
        self.throttle, self.thr_lock = Throttle(), threading.Lock()
        self.mem = Cleaner(self)
        self.gfx, self.gfx_loading = {}, False
        self.gfx_timer = QTimer(self, interval=600, singleShot=True)
        self.gfx_timer.timeout.connect(self.apply_gfx)

        def heading(text):
            form.addRow(QLabel("<b style='color:#a9c0ff'>%s</b>" % text))

        def button(title, slot):
            b = QPushButton(title)
            b.clicked.connect(lambda _=False: slot())
            form.addRow(b)

        def check(title, value, save, tip=""):
            box = QCheckBox(title)
            box.setChecked(bool(value))
            box.setToolTip(tip)
            box.toggled.connect(save)
            form.addRow(box)
            return box

        def number(title, value, low, high, save):
            spin = NumBox(minimum=low, maximum=high, value=int(value))
            spin.valueChanged.connect(save)
            form.addRow(title, spin)
            return spin

        def choice(title, items, value, save):
            box = QComboBox()
            box.addItems(items)
            box.setCurrentText(value)
            box.currentTextChanged.connect(save)
            form.addRow(title, box)
            return box

        def keep(key):
            return lambda v: self.save_value("perf", key, v)

        heading("Anti-AFK")
        check("Anti-AFK", self.settings.get("antiafk"), lambda v: self.save_value(None, "antiafk", v))
        # Roblox kicks after 20 idle minutes, so no hours here
        form.addRow("Anti-AFK every", UnitBox(float(self.settings.get("afk_minutes", 10)), 0.5, 19,
                    [("sec", 1 / 60), ("min", 1)], lambda v: self.save_value(None, "afk_minutes", v)))

        heading("Efficiency mode")
        check("Efficiency mode for all Roblox clients", perf["eff_on"], keep("eff_on"),
              "Like in Task Manager: efficient cores, low CPU and memory priority.")
        button("Check clients", self.check_clients)

        heading("Memory (RAM)")
        self.ram_label = QLabel(wordWrap=True)
        self.ram_bar = QProgressBar(maximum=100, textVisible=False)
        self.ram_bar.setFixedHeight(10)
        form.addRow(self.ram_label)
        form.addRow(self.ram_bar)
        button("Clean memory", self.clean_now)
        check("Auto-clean when RAM is high", perf["mem_auto"], keep("mem_auto"),
              "Checks every second, cleans at most once a minute.")
        total = ram_info()[2]
        form.addRow("Clean when RAM is above", UnitBox(
            int(perf["mem_pct"]), 30, 99, [("%", 1), ("GB", 100 / total)],
            lambda v: self.save_value("perf", "mem_pct", int(round(v))), perf.get("mem_unit", "%"), True,
            lambda u: self.save_value("perf", "mem_unit", u)))
        form.addRow("Also clean every (0 = off)", UnitBox(
            int(perf["mem_every"]), 0, 1440, TIME_MIN, keep("mem_every")))
        check("Trim running programs (working sets)", perf["mem_trim"], keep("mem_trim"))
        check("Empty the system file cache", perf["mem_cache"], keep("mem_cache"), "Needs administrator rights.")
        check("Flush modified pages", perf["mem_modified"], keep("mem_modified"), "Needs administrator rights.")
        self.mem_status = QLabel(wordWrap=True)
        form.addRow(self.mem_status)

        heading("CPU priority")
        choice("Process priority", list(PRIORITIES), self.settings.get("priority", "Normal"),
               lambda v: self.save_value(None, "priority", v))
        check("Apply automatically after launch", self.settings.get("auto_priority"),
              lambda v: self.save_value(None, "auto_priority", v))
        button("Apply to running clients", self.apply_priority)

        heading("Low-load mode (AFK farming)")
        self.thr_box = check("Keep all Roblox clients light", perf["thr_on"], keep("thr_on"))
        self.thr_spin = number("Max CPU for all clients together, %", perf["thr_cpu"], 5, 100, keep("thr_cpu"))
        button("Minimal load", self.minimal_load)

        heading("Roblox graphics")

        def changed(key):
            if self.gfx_loading:
                return
            if key == "preset":
                chosen = GFX_PRESETS.get(self.gfx["preset"].currentText())
                if chosen:
                    self.load_gfx(dict({k: chosen[k] for k in ("gq", "tex", "aa", "grass", "union", "light",
                                                                "sky", "api")},
                                       frm_on=False, mesh_on=False, dpi=False))
            elif key not in ("fps", "mute"):
                self.load_gfx({"preset": P_CUSTOM})
            self.gfx_timer.start()

        def gfx_check(key, title, tip=""):
            self.gfx[key] = check(title, perf[key], lambda _, k=key: changed(k), tip)

        def gfx_number(key, title, low, high):
            self.gfx[key] = number(title, perf[key], low, high, lambda _, k=key: changed(k))

        def gfx_choice(key, title, items):
            self.gfx[key] = choice(title, items, perf[key], lambda _, k=key: changed(k))

        gfx_choice("preset", "Preset", [P_DEFAULT, P_LIGHT, P_LOW, P_LOWEST, P_CUSTOM])
        gfx_number("fps", "FPS limit (0 = off)", 0, 1000)
        gfx_check("mute", "Start without sound")
        gfx_choice("gq", "Graphics quality", GQ_OPTS)
        gfx_choice("tex", "Textures", TEX_OPTS)
        gfx_choice("aa", "Anti-aliasing", AA_OPTS)
        gfx_check("mesh_on", "Mesh detail", "Very low levels can hide meshes.")
        gfx_number("mesh", "Mesh level (1 - 5)", 1, 5)
        gfx_check("frm_on", "FRM quality override")
        gfx_number("frm", "FRM level (1 - 21)", 1, 21)
        gfx_check("grass", "Remove grass")
        gfx_check("union", "Lowest detail for distant union parts")
        gfx_check("sky", "Plain grey sky")
        gfx_check("dpi", "Preserve rendering quality with display scaling")
        gfx_choice("api", "Graphics API", [DEF, "Direct3D 11", "Vulkan", "OpenGL"])
        button("Restore Roblox defaults", self.restore_gfx)

        heading("Custom FastFlags")
        self.flags_box = QPlainTextEdit(self.flags_json(perf.get("custom_flags") or {}))
        self.flags_box.setMinimumHeight(200)
        self.flags_box.setPlaceholderText('{\n    "FFlagDebugSkyGray": "True"\n}')
        form.addRow(self.flags_box)
        self.flags_status = QLabel("Saved as soon as the JSON is valid.", wordWrap=True)
        form.addRow(self.flags_status)
        self.flags_timer = QTimer(self, interval=700, singleShot=True)
        self.flags_timer.timeout.connect(self.save_flags)
        self.flags_box.textChanged.connect(self.flags_timer.start)
        button("Import JSON file...", self.import_flags)
        button("Export JSON file...", self.export_flags)
        button("Flags Roblox currently sets...", self.browse_flags)

        self.ram_timer = QTimer(self, interval=2000)
        self.ram_timer.timeout.connect(self.update_ram)
        self.ram_timer.start()
        threading.Thread(target=self.mem_loop, daemon=True).start()

    def perf(self):
        return dict(PERF_DEFAULTS, **(self.settings.get("perf") or {}))

    def load_gfx(self, values):
        self.gfx_loading = True
        for key, value in values.items():
            widget = self.gfx.get(key)
            if isinstance(widget, QCheckBox):
                widget.setChecked(bool(value))
            elif isinstance(widget, QSpinBox):
                widget.setValue(int(value))
            elif widget is not None:
                widget.setCurrentText(value)
        self.gfx_loading = False

    def apply_gfx(self):
        data = load_settings()
        perf = dict(PERF_DEFAULTS, **(data.get("perf") or {}))
        for key, widget in self.gfx.items():
            perf[key] = (widget.isChecked() if isinstance(widget, QCheckBox) else
                         widget.value() if isinstance(widget, QSpinBox) else widget.currentText())
        written = sorted(perf.get("custom_flags") or {})
        self.save_value(None, "perf", perf)

        def work():
            count = apply_roblox_settings(perf)

            def done():
                self.save_value("perf", "custom_written", written)
                self.log("Roblox settings saved for %d install(s). "
                         "They apply to clients started from now on." % count)
            self.bus.run.emit(done)
        self.background(work)

    def restore_gfx(self):
        keys = list(self.gfx)
        self.load_gfx({k: PERF_DEFAULTS[k] for k in keys})
        self.gfx_timer.start()

    def minimal_load(self):
        self.gfx["fps"].setValue(10)
        self.gfx["preset"].setCurrentText(P_LOWEST)
        self.thr_box.setChecked(True)
        self.thr_spin.setValue(15)
        self.log("Minimal load set. Restart running clients to apply the FPS cap and graphics.")

    @staticmethod
    def flags_json(flags):
        return json.dumps({k: flag_text(v) for k, v in sorted(flags.items())}, indent=4) if flags else ""

    @staticmethod
    def parse_flags(text):
        data = json.loads(text) if text.strip() else {}
        if not isinstance(data, dict):
            raise ValueError('it must be an object like {"Name": "Value"}')
        return flags_clean(data)

    def save_flags(self):
        try:
            flags, bad = self.parse_flags(self.flags_box.toPlainText())
        except ValueError as e:
            self.flags_status.setStyleSheet("color: #f07a82")
            return self.flags_status.setText("Invalid JSON, not saved yet: %s" % e)
        self.save_value("perf", "custom_flags", flags)
        self.flags_status.setStyleSheet("color: #35c46f")
        self.flags_status.setText("%d flag(s) saved.%s" % (len(flags), "  %d skipped." % bad if bad else ""))
        self.gfx_timer.start()

    def add_flags(self, items):
        try:
            current = self.parse_flags(self.flags_box.toPlainText())[0]
        except ValueError as e:
            return QMessageBox.warning(self, "Custom FastFlags", "Fix the JSON in the box first: %s" % e)
        current.update(flags_clean(items)[0])
        self.flags_box.setPlainText(self.flags_json(current))

    def import_flags(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import JSON", "", "JSON (*.json);;All files (*.*)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                items = self.parse_flags(f.read())[0]
        except (OSError, ValueError) as e:
            return QMessageBox.critical(self, "Import JSON", "Cannot import: %s" % e)
        self.add_flags(items)

    def export_flags(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export JSON", "fastflags.json", "JSON (*.json)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.flags_box.toPlainText().strip() or "{}")

    def browse_flags(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Flags Roblox currently sets")
        dlg.resize(820, 560)
        col = QVBoxLayout(dlg)
        search = QLineEdit(placeholderText="Search")
        status = QLabel("Loading...")
        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["Name", "Roblox value", "Allowed", "What it does"])
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.horizontalHeader().setStretchLastSection(True)
        table.setColumnWidth(0, 340)
        add = QPushButton("Add selected", objectName="accent", autoDefault=False)
        for widget in (search, table, status, add):
            col.addWidget(widget)
        flags, alive = {}, [True]

        def fill(*_):
            want = search.text().strip().lower()
            names = [k for k in sorted(flags) if want in k.lower() or want in FLAG_NOTES.get(k, "").lower()]
            table.setRowCount(min(len(names), 3000))
            for row, k in enumerate(names[:3000]):
                for c, text in enumerate((k, flag_text(flags[k]),
                                          "yes" if k in KNOWN_ALLOWED_FLAGS else "?",
                                          FLAG_NOTES.get(k, "no description available"))):
                    table.setItem(row, c, QTableWidgetItem(text))
            status.setText("%d of %d shown" % (table.rowCount(), len(flags)))

        def load():
            try:
                r = requests.get(FLAGS_URL, headers=UA, timeout=20)
                r.raise_for_status()
                js = r.json()
                found = js.get("applicationSettings", js)
            except Exception:
                return self.bus.run.emit(lambda: alive[0] and status.setText("Could not load the list."))
            self.bus.run.emit(lambda: alive[0] and (flags.update(found), fill()))

        def pick():
            items = {table.item(i.row(), 0).text(): flags[table.item(i.row(), 0).text()]
                     for i in table.selectionModel().selectedRows()}
            if items:
                self.add_flags(items)
                status.setText("%d added to the box" % len(items))

        search.textChanged.connect(fill)
        add.clicked.connect(lambda _=False: pick())
        table.itemDoubleClicked.connect(lambda _: pick())
        self.background(load)
        dlg.exec()
        alive[0] = False
        dlg.deleteLater()

    def mem_config(self):
        perf = self.perf()
        return {k: perf["mem_" + k] for k in ("auto", "pct", "every", "trim", "cache", "modified")}

    def clean_now(self):
        if not self.mem.cleaning:
            self.log("Cleaning memory...")
            self.background(self.mem.run_clean, self.mem_config(), False)

    def mem_loop(self):
        last_auto, timer, previous = 0.0, time.time(), None
        while not self.closing.wait(1):
            try:
                cfg, now = self.mem_config(), time.time()
                if cfg != previous:
                    previous, timer = cfg, now
                    if cfg["auto"] or cfg["every"] > 0:
                        self.mem.prewarm_helper()
                if self.mem.cleaning:
                    continue
                if cfg["auto"] and now - last_auto >= 60 and ram_info()[0] >= cfg["pct"]:
                    last_auto = now
                    self.mem.run_clean(cfg, True)
                elif cfg["every"] > 0 and now - timer >= cfg["every"] * 60:
                    timer = now
                    self.mem.run_clean(cfg, True)
            except Exception as e:
                self.log("Memory clean failed: %s" % e)

    def update_ram(self):
        if not self.ram_label.isVisible():
            return
        pct, used, total, _free = ram_info()
        roblox = sum(m for _c, m in self.last_stats.values()) / 1024.0
        self.ram_label.setText("RAM in use: %d%%  (%.2f GB of %.2f GB)  -  Roblox: %.2f GB"
                               % (pct, used, total, roblox))
        self.ram_bar.setValue(int(pct))
        if self.mem.last:
            when, freed = self.mem.last
            self.mem_status.setText("Last clean %s, freed %d MB."
                                    % (time.strftime("%H:%M:%S", time.localtime(when)), freed))

    def check_clients(self):
        def work():
            pids = sorted(list_roblox_pids())
            for line in [client_report(pid) for pid in pids] or ["No Roblox clients are running."]:
                self.log(line)
        self.background(work)

    def apply_priority(self):
        label = self.settings.get("priority", "Normal")

        def work():
            pids = list(list_roblox_pids())
            if not pids:
                return self.log("No Roblox clients are running.")
            count = set_priority(pids, label)
            self.log("Priority '%s' changed on %d of %d client(s)." % (label, count, len(pids)))
        self.background(work)

    def save_value(self, section, key, value):
        data = load_settings()
        if section:
            data[section] = dict(data.get(section) or {}, **{key: value})
        else:
            data[key] = value
        save_settings(data)
        self.settings = data

    def afk_loop(self):
        last = time.time()
        while not self.closing.wait(1):
            minutes = float(self.settings.get("afk_minutes", 10))
            if not self.settings.get("antiafk") or time.time() - last < minutes * 60:
                continue
            last = time.time()
            try:
                opts = self.options()
                count = afk_input(list_roblox_pids() - self.skipped_pids("afk"), opts["afk_action"], lock=opts["afk_lock"], log=self.log)
                if count:
                    self.log("Anti-AFK: %d window(s)" % count)
                    self.bus.run.emit(lambda n=count: self.add_afk(n))
            except Exception as e:
                self.log("Anti-AFK error: %s" % e)

    def notify(self, event, text):
        cfg = self.hub.cfg()
        if cfg["enabled"] and cfg[event] and self.hub.url and self.hub.events.qsize() < 200:
            self.hub.events.put((event[3:], time.strftime("%H:%M:%S"), text))

    # ----- Discord webhook and bot commands -----
    def build_webhook_tab(self, tabs):
        page = QWidget()
        form = QFormLayout(page)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(page)
        tabs.addTab(scroll, "Webhook")
        self.hub = DiscordHub(HubApp(self))
        cfg = self.hub.cfg()
        self.wh_fields = {}
        self.wh_timer = QTimer(self, interval=500, singleShot=True)
        self.wh_timer.timeout.connect(self.wh_save)

        def heading(text):
            form.addRow(QLabel("<b style='color:#a9c0ff'>%s</b>" % text))

        def hint(text):
            label = QLabel(text, wordWrap=True)
            label.setTextFormat(Qt.PlainText)
            label.setStyleSheet("color: #8a91a6")
            form.addRow(label)

        def check(key, text, tip):
            box = QCheckBox(text)
            box.setChecked(bool(cfg[key]))
            box.setToolTip(tip)
            box.toggled.connect(lambda _: self.wh_timer.start())
            self.wh_fields[key] = box.isChecked
            form.addRow(box)

        def entry(title, key, tip, secret=False):
            edit = QLineEdit(dec_text(cfg[key + "_enc"]) if secret else str(cfg[key]))
            edit.setToolTip(tip)
            edit.textChanged.connect(lambda _: self.wh_timer.start())
            self.wh_fields[key] = edit.text
            if not secret:
                return form.addRow(title, edit)
            edit.setEchoMode(QLineEdit.Password)
            show = QCheckBox("Show")
            show.toggled.connect(lambda on: edit.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
            line = QHBoxLayout()
            line.addWidget(edit, 1)
            line.addWidget(show)
            form.addRow(title, line)

        def number(title, key, tip):
            low, high = WH_INTS[key]
            spin = NumBox(minimum=low, maximum=high, value=int(cfg[key]))
            spin.setToolTip(tip)
            spin.valueChanged.connect(lambda _: self.wh_timer.start())
            self.wh_fields[key] = spin.value
            form.addRow(title, spin)

        def period(title, key, tip, units):
            low, high = WH_INTS[key]
            box = UnitBox(int(cfg[key]), low, high, units, lambda _: self.wh_timer.start())
            box.setToolTip(tip)
            self.wh_fields[key] = lambda: int(box.value())
            form.addRow(title, box)

        def button(title, fn):
            b = QPushButton(title)
            b.clicked.connect(lambda _=False: self.wh_run(fn))
            form.addRow(b)

        heading("Connection")
        check("enabled", "Enable Discord webhook",
              "Master switch. When it is off nothing is sent and Discord commands are ignored.")
        entry("Webhook link", "url", "Channel settings > Integrations > Webhooks. Stored encrypted.", True)
        entry("Name shown in Discord", "username", "The sender name of the messages.")
        entry("Ping this user on errors", "mention", "Your Discord user ID. Leave empty for no ping.")
        button("Send test", self.hub.test)
        button("Send status now", lambda: self.hub.send_report(False))
        button("Send screenshots now", lambda: self.hub.send_report(True))

        heading("Tell me when...")
        check("ev_launch", "an account was launched", "One line per account that started.")
        check("ev_stop", "an account was closed", "You stopped it, or its window disappeared.")
        check("ev_relaunch", "an account is relaunched (or given up)", "Needs auto relaunch to be on.")
        check("ev_error", "something went wrong", "Launch errors. Pings you if a user ID is set.")
        check("ev_signout", "a saved login stopped working", "Found by the Check button.")
        check("ev_startup", "the manager started", "Handy to notice that the PC restarted.")

        heading("Status report")
        check("rep_on", "Send a status report on a timer", "A message with the status below.")
        period("Every", "rep_min", "From 1 minute to 24 hours.", TIME_MIN)
        check("rep_shot", "Attach screenshots to the report", "Minimized windows cannot be captured.")
        number("Max screenshots per report", "shot_max", "From 1 to 10.")
        hint("What the status shows:")
        for key, text in (("rep_summary", "How many accounts are running"), ("rep_multi", "Multi-instance state"),
                          ("rep_system", "CPU and RAM of the whole PC"),
                          ("rep_accounts", "A line for every running account"), ("rep_game", "    the game it is in"),
                          ("rep_uptime", "    how long the client runs"),
                          ("rep_res", "    CPU and memory of the client"),
                          ("rep_stopped", "    also the accounts that are not running")):
            check(key, text, "")

        heading("Control from Discord (optional)")
        hint("A webhook can only send. To read commands the manager needs a bot:\n"
             "1) discord.com/developers > New Application > Bot > Reset Token, paste it below.\n"
             "2) On the Bot page turn on Message Content Intent.\n"
             "3) OAuth2 > URL Generator: scope bot, permissions View Channels and Read Message History. "
             "Open the link and add the bot to your server.\n"
             "4) Enter the channel ID and your own user ID. Only listed users can give commands.")
        check("cmd_on", "Listen for commands", "Off by default.")
        entry("Bot token", "token", "Stored encrypted. Never share it.", True)
        entry("Channel ID", "channel", "The channel where the bot reads commands.")
        entry("Allowed user IDs", "allowed", "Separated by spaces or commas. Empty = all commands are ignored.")
        entry("Command prefix", "prefix", "Messages must start with this, e.g. !status")
        period("Check every", "poll", "Lower = faster answers.", [("sec", 1)])
        check("cmd_status", "Allow !status and !accounts", "Read-only.")
        check("cmd_shot", "Allow !shot", "Anyone allowed can see your game windows.")
        check("cmd_launch", "Allow !launch", "Starts Roblox on this PC.")
        check("cmd_stop", "Allow !stop", "Closes accounts.")
        button("Check bot connection", self.hub.check_bot)
        hint(WH_HELP.format(p=cfg["prefix"] or "!").replace("`", ""))

    def wh_save(self):
        self.wh_timer.stop()
        cfg = self.hub.cfg()
        for key, read in self.wh_fields.items():
            if key in ("url", "token"):
                text = read().strip()
                if key == "token" and text.startswith("Bot "):
                    text = text[4:].strip()
                cfg[key + "_enc"] = enc_text(text)
            elif key == "prefix":
                cfg[key] = read().strip()[:3] or "!"
            else:
                cfg[key] = read()
        self.save_value(None, "webhook", dict(cfg))
        self.hub.refresh()

    def wh_run(self, fn):
        self.wh_save()

        def work():
            result = fn()
            if isinstance(result, str):
                self.log("Webhook: " + result)
        self.background(work)

    def stop_account(self, uid):
        self.wanted.pop(uid, None)
        proc = self.procs.pop(uid, None)
        if proc is not None and proc.poll() is None:
            proc.terminate()
            name = next((a["name"] for a in self.accounts if a["id"] == uid), uid)
            self.log("[%s] client closed" % name)
            self.notify("ev_stop", "[%s] client closed" % name)
        self.sess_close(uid)

    def remote_launch(self, ids, place=None):
        if self.launching:
            return "A launch is already in progress."
        if not self.multi.active:
            return "Multi-instance is not active, new clients would close the old ones."
        accs = [a for a in self.accounts if a["id"] in ids]
        fields = (self.mode_key(), self.values["game"], self.job.text(), self.values["private"],
                  self.values["player"])
        if place:
            fields = ("game", place, "", "", "")
        elif fields[0] in ("game", "server"):
            try:
                parse_place(fields[1])
            except RuntimeError:
                return "The Launch tab has no Place ID, so add one to the command."
        try:
            delay = max(0.0, float(self.delay.text()))
        except ValueError:
            delay = 8.0
        self.launching = True
        self.stop_flag = threading.Event()
        self.background(self.launch_worker, accs, fields, delay, self.stop_flag)
        return "Launching %d account(s): %s." % (len(accs), ", ".join(a["name"] for a in accs))

    # ----- CPU limit and efficiency mode -----
    def throttle_loop(self):
        active = False
        while True:
            perf = self.perf()
            stopping = self.closing.wait(1 if perf["eff_on"] or perf["thr_on"] else 3)
            try:
                with self.thr_lock:
                    if (perf["eff_on"] or perf["thr_on"]) and not stopping:
                        skipped = self.skipped_pids("light")
                        restore_clients(self.throttle, skipped, self.settings.get("priority", "Normal"))
                        self.throttle.apply(list_roblox_pids() - skipped, {
                            "cpu": int(perf["thr_cpu"]) if perf["thr_on"] else 100,
                            "eco": True, "idle": True, "mem": True, "prio": "Idle"})
                        active = True
                    elif active:    # switched off (or closing): give the clients back to Windows
                        self.throttle.uncap()
                        restore_clients(self.throttle, list_roblox_pids(),
                                           self.settings.get("priority", "Normal"))
                        active = False
            except Exception as e:
                self.log("CPU limit error: %s" % e)
            if stopping:
                return

    def save_delay(self):
        try:
            self.save_value(None, "delay", max(0.0, float(self.delay.text())))
        except ValueError:
            pass

    def save_relaunch(self, on):
        self.settings = load_settings()
        self.settings["opts"] = dict(self.settings.get("opts") or {}, relaunch=on)
        save_settings(self.settings)

    # ----- statuses, avatars, auto relaunch -----
    def live_loop(self):
        tried = set()
        while not self.closing.is_set():
            opts = self.options()
            try:
                self.load_live(tried, opts.get("show_status", True))
            except Exception:
                pass    # no connection: try again next time
            self.closing.wait(max(5, opts.get("status_every", 30)))

    def load_live(self, tried, show_status):
        ids = [a["id"] for a in self.accounts]
        missing = [i for i in ids if i not in tried]
        if missing:
            for uid, url in fetch_avatar_urls(missing).items():
                data = requests.get(url, timeout=15).content

                def set_icon(uid=uid, data=data):
                    picture = QPixmap()
                    if picture.loadFromData(data):
                        self.icons[uid] = QIcon(picture)
                        self.refresh()
                self.bus.run.emit(set_icon)
            tried.update(missing)
        for uid, proc in list(self.procs.items()):
            if proc.poll() is not None:
                continue
            try:
                own = fetch_presence_full(load_cookie(uid), [uid])
            except Exception:
                continue
            if own:
                info, pid = own.get(uid) or {}, proc.pid
                self.bus.run.emit(lambda u=uid, i=info, n=pid: self.set_ingame(u, n, i))
        if show_status and ids:
            found = {}
            for uid in [u for u in ids if u not in self.invalid][:3]:
                try:
                    found = fetch_presence(load_cookie(uid), ids)
                except Exception:
                    continue
                if found:
                    break

            def apply():
                if found and found != self.presence:
                    self.presence = found
                    self.refresh()
            self.bus.run.emit(apply)

    def watch_loop(self):
        while not self.closing.wait(self.options().get("watch_every", 60)):
            try:
                self.watch_once()
            except Exception as e:
                self.log("Auto relaunch error: %s" % e)

    def watch_once(self):
        opts = self.options()
        if not opts.get("relaunch") or self.launching:
            return
        stop = self.stop_flag
        for uid, (a, params, desc) in list(self.wanted.items()):
            if stop.is_set() or uid not in self.wanted or self.is_skipped("relaunch", uid):
                continue
            proc = self.procs.get(uid)
            alive = proc is not None and proc.poll() is None
            if alive and opts.get("relaunch_left"):
                self.away[uid] = self.away.get(uid, 0) + 1 if client_disconnected(proc.pid) else 0
            age = time.time() - self.launched.get(uid, 0)
            # a loading client gets 120 s; the crash breaker resets only after 5 minutes alive
            if alive and (self.away.get(uid, 0) < 2 or age < 120):
                if age > 300:
                    self.tries.pop(uid, None)
                continue
            count = self.tries.get(uid, 0)
            if opts.get("crash_breaker") and count >= opts.get("give_up", 3):
                self.wanted.pop(uid, None)
                self.log("[%s] %d relaunches in a row failed, giving up." % (a["name"], count))
                self.notify("ev_relaunch", "Gave up relaunching %s after %d attempts" % (a["name"], count))
                continue
            self.tries[uid], self.away[uid] = count + 1, 0
            self.log("[%s] relaunching (attempt %d)" % (a["name"], count + 1))
            self.notify("ev_relaunch", "Relaunch: %s (attempt %d)" % (a["name"], count + 1))
            self.launching = True
            try:
                if alive:
                    proc.terminate()
                    time.sleep(2)
                self.launch_one(a, params, desc, stop)
            finally:
                self.launching = False
            stop.wait(5)

    def restore_clients(self):
        # clients that were already running before this start of the manager
        try:
            with open(CLIENTS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
        except (OSError, ValueError):
            saved = {}
        for pid in list_roblox_pids():
            rec = saved.get(str(pid))
            born = process_born(pid)
            if not rec or born is None or abs(born - rec["born"]) > 2:
                continue                              # the PID now belongs to another process
            a = next((a for a in self.accounts if a["id"] == rec["uid"]), None)
            if a:
                self.adopt_client(a, pid, born)
                if rec.get("params"):
                    self.wanted[a["id"]] = (a, rec["params"], rec.get("desc", ""))
        self.clients_saved = {}
        self.refresh()

    def adopt_client(self, a, pid, born):
        self.procs[a["id"]] = PidProc(pid)
        self.launched[a["id"]] = born

    def save_clients(self):
        if self.clients_saved is None:
            return                                    # not restored yet: do not overwrite the file
        data = {}
        for uid, proc in list(self.procs.items()):
            born = process_born(proc.pid)
            if born is not None:
                run = self.wanted.get(uid)
                data[str(proc.pid)] = {"uid": uid, "born": born, "params": run[1] if run else None,
                                       "desc": run[2] if run else ""}
        if data == self.clients_saved:
            return
        try:
            os.makedirs(APP_DIR, exist_ok=True)
            with open(CLIENTS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f)
            self.clients_saved = data
        except OSError as e:
            self.log("Could not save the client list: %s" % e)

    def detect_clients(self):
        known = {p.pid for p in list(self.procs.values())}
        born = {pid: process_born(pid) for pid in list_roblox_pids()}
        born = {pid: b for pid, b in born.items() if b is not None}
        found = {pid: uid for pid, uid in accounts_from_logs(born).items() if pid not in known}

        def apply():
            for pid, uid in found.items():
                a = next((a for a in self.accounts if a["id"] == uid), None)
                if a and uid not in self.procs and not self.launching:
                    self.adopt_client(a, pid, born[pid])
                    self.log("[%s] recognized an already running client" % a["name"])
                    self.refresh()
        if found:
            self.bus.run.emit(apply)

    def tick(self):
        self.sess_beat()
        self.save_clients()
        if not self.launching and time.time() - self.detect_last > 10:
            self.detect_last = time.time()
            self.background(self.detect_clients)
        self.update_home()
        if not self.multi.active and not self.launching and not list_roblox_pids():
            if self.multi.start():
                self.log("Multi-instance enabled.")

    def start_launch(self, accs, preset=None, auto=False):
        if self.launching:
            return self.log("A launch is already running.")
        if not accs:
            return self.log("Select accounts first.")
        close_first = bool(preset) and self.preset_options()["close_first"]
        if not auto and not close_first and not self.multi.active and QMessageBox.question(
                self, "Multi-instance is not active",
                "New clients will close the old ones. Launch anyway?") != QMessageBox.Yes:
            return
        try:
            delay = max(0.0, float(self.delay.text()))
        except ValueError:
            delay = 8.0
        key = self.mode_key()
        fields = (key, str(self.values["game"]), self.job.text(), str(self.values["private"]),
                  str(self.values["player"]))
        if preset:
            fields = tuple(str(preset.get(k, "")) for k in ("mode", "place", "job", "private", "player"))
            try:
                delay = max(0.0, float(preset.get("delay", delay)))
            except ValueError:
                pass
        self.settings = load_settings()
        if not preset:
            self.settings["launch"] = dict(zip(("mode", "place", "job", "private", "player"), fields))
            self.settings["delay"] = delay
            if key in ("game", "server"):
                try:
                    place = parse_place(fields[1])
                    old = [x for x in self.settings.get("recent_places") or [] if str(x) != place]
                    self.settings["recent_places"] = ([place] + old)[:10]
                except RuntimeError:
                    pass
            save_settings(self.settings)
        self.launching = True
        self.stop_flag = threading.Event()
        if close_first:
            kill_roblox()
            self.procs.clear()
            self.wanted.clear()
        self.background(self.launch_worker, accs, fields, delay, self.stop_flag, preset)

    def launch_worker(self, accs, fields, delay, stop, preset=None):
        try:
            try:
                apply_roblox_settings(self.settings.get("perf"))
            except Exception:
                pass
            runs = (preset or {}).get("runs") or {}
            opts = self.preset_options()
            if preset and opts["close_first"]:
                if stop.wait(2):
                    return
                self.bus.run.emit(lambda: (self.multi.stop(), self.multi.start()))
                stop.wait(1.5)
            # a saved server id is only used with "Rejoin the exact same servers"
            exact = not preset or opts["rejoin_exact"] or preset.get("manual")
            if not exact and fields[0] == "server":
                fields = ("game",) + fields[1:]
            common = None
            for n, a in enumerate(accs):
                if stop.is_set():
                    break
                try:
                    run = runs.get(str(a["id"])) or runs.get(a["id"])    # keys become text in the file
                    if run:
                        params, desc = run["params"], run["desc"]
                    else:
                        if common is None:
                            common = resolve_launch(*fields)
                            game = game_name(common[2]) if common[2] else None
                            if game:
                                self.log("Game selected: %s (%s)." % (game, common[2]))
                        params, desc = common[0], common[1]
                    if not exact and params.get("request") == "RequestGameJob":
                        params = {"request": "RequestGame", "placeId": params["placeId"]}
                        desc = "place %s" % params["placeId"]
                    self.tries.pop(a["id"], None)
                    self.launch_one(a, params, desc, stop)
                except Exception as e:
                    self.log("[%s] error: %s" % (a["name"], e))
                    self.notify("ev_error", "Launch failed %s: %s" % (a["name"], e))
                if n < len(accs) - 1 and stop.wait(delay):
                    break
            if preset and preset.get("layout") and opts["arrange_after"] and not stop.wait(8):
                self.arrange_worker(dict(LAYOUT_DEFAULTS, **preset["layout"]))
        finally:
            self.launching = False
            self.log("Launch cancelled." if stop.is_set() else "Launch finished.")

    def launch_one(self, a, params, desc, stop):
        opts = self.options()
        uid, name = a["id"], a["name"]
        old = self.procs.get(uid)
        if opts.get("close_prev") and old is not None and old.poll() is None:
            old.terminate()
            time.sleep(2)
        cap = int(opts.get("max_windows") or 0)
        if cap and len(list_roblox_pids()) >= cap:
            return self.log("[%s] not launched: window limit %d" % (name, cap))
        cookie = load_cookie(uid)
        if opts.get("refresh_cookie"):
            try:
                cookie = refresh_cookie(cookie)
                save_cookie(uid, cookie)
            except Exception as e:
                self.log("[%s] cookie not refreshed: %s" % (name, e))
        if stop.is_set():
            return
        self.log("[%s] launching..." % name)
        known = list_roblox_pids()
        prio = self.settings.get("priority", "Normal") if self.settings.get("auto_priority") else None
        _method, proc = launch_account(cookie, params, opts.get("launch_method", "exe"),
                                          launch_prio_flags(self, prio))
        end = time.time() + 45
        while proc is None and time.time() < end and not stop.is_set():
            new = list_roblox_pids() - known - {p.pid for p in list(self.procs.values())}
            proc = PidProc(min(new)) if new else None
            stop.wait(1)
        if proc is not None and stop.is_set():
            proc.terminate()
            return

        def apply():
            if proc is not None and not stop.is_set():
                self.procs[uid] = proc
                self.launched[uid] = time.time()
                self.wanted[uid] = (a, params, desc)
            a["last_used"] = time.time()
            save_accounts(self.accounts)
        self.bus.run.emit(apply)
        self.log("[%s] Roblox is starting (%s)" % (name, desc))
        self.notify("ev_launch", "Launched: %s (%s)" % (name, desc))
        if proc is not None and self.settings.get("auto_priority"):
            set_priority([proc.pid], self.settings.get("priority", "Normal"))

    def stop_all(self):
        self.stop_flag.set()
        kill_roblox()
        self.procs.clear()
        self.wanted.clear()
        self.log("All Roblox clients closed.")
        self.notify("ev_stop", "All Roblox clients closed.")

    # ----- window layout -----
    def build_layout_tab(self, tabs):
        page = QWidget()
        col = QVBoxLayout(page)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(page)
        tabs.addTab(scroll, "Layout")
        page.setMinimumWidth(300)    # the page follows the window, no sideways scrolling
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        cfg = self.lay_cfg = dict(LAYOUT_DEFAULTS, **(self.settings.get("layout") or {}))
        self.lay_orig, self.lay_order, self.lay_excluded, self.lay_big = {}, [], set(), {}
        self.lay_lock, self.hotkeys = threading.RLock(), []

        col.setSpacing(6)
        accent = accent_color()

        def text(value, name="dim"):
            label = QLabel(value, objectName=name, wordWrap=True)
            col.addWidget(label)
            return label

        def heading(value):
            col.addWidget(section_widget(value))

        def info(tip):
            return InfoDot(tip)

        def line(*widgets):    # controls keep their own width, the free space stays on the right
            row = QHBoxLayout()
            for w in widgets:
                row.addWidget(w)
            row.addStretch(1)
            col.addLayout(row)
            return row

        def spin(key, low, high):
            w = self.spins[key] = NumBox(minimum=low, maximum=high, value=int(cfg[key]))
            w.setButtonSymbols(QAbstractSpinBox.NoButtons)
            w.setFocusPolicy(Qt.StrongFocus)
            w.setFixedWidth(70)
            return w

        def check(key, title, tip, note):
            box = self.checks[key] = QCheckBox(title)
            box.setChecked(bool(cfg[key]))
            line(box, info(tip))
            text(note).setContentsMargins(22, 0, 0, 2)

        col.addWidget(page_header("Windows & Layout", "Spread your Roblox windows over the screen.", 0))

        heading("Preview")
        self.preview = LayoutPreview(self)
        col.addWidget(self.preview)
        self.lay_caption = text("")
        text("Drag a cell onto another one to swap those two accounts.")
        self.spins, self.checks = {}, {}
        heading("Screen")
        self.monitor = QComboBox()
        for n, m in enumerate(list_monitors()):
            self.monitor.addItem("Monitor %d - %d \u00d7 %d" % (n + 1, m["w"], m["h"]))
        self.monitor.setCurrentIndex(min(cfg["monitor"], self.monitor.count() - 1))
        self.monitor.setMinimumWidth(160)
        self.monitor.setMaximumWidth(290)
        self.monitor.setFocusPolicy(Qt.StrongFocus)
        line(QLabel("Monitor"), self.monitor, info("The screen the windows are spread over."))
        check("full_monitor", "Cover the taskbar (use the whole monitor)",
              "Off: windows never go under the taskbar. On: the whole monitor is used.",
              "Off by default - the taskbar stays visible.")

        heading("Grid")
        check("live_apply", "Apply changes immediately", "Every change below re-arranges the windows.",
              "Windows follow the settings as you change them.")
        line(QLabel("Columns"), spin("cols", 0, 60), info("How many windows per row. 0 = automatic."))
        text("0 = automatic.")
        line(QLabel("Gap between windows (px)"), spin("gap", 0, 200), info("Space between windows."))
        line(QLabel("Margin around the grid (px)"), spin("margin", 0, 1000),
             info("Space between the grid and the screen edge."))
        col.addSpacing(8)
        col.addWidget(QLabel("Window size"))
        fit = QRadioButton("Fit to the grid (windows fill the screen)")
        self.custom = QRadioButton("Custom size")
        (self.custom if cfg["size_mode"] == "custom" else fit).setChecked(True)
        line(fit)
        line(self.custom, spin("w", 100, 7680), QLabel("\u00d7"), spin("h", 100, 4320), QLabel("px"),
             info("The wanted window size. If the windows do not fit, they overlap evenly."))
        check("snap_size", "Adjust the size to fill the screen",
              "Only with \u2018Custom size\u2019. Off: windows get exactly the typed size.",
              "Makes windows slightly bigger or smaller so no empty space is left.")
        text("Tip: with a custom size and columns = 0 the app fits as many windows per row as possible. "
             "Width and height unlock only with \u2018Custom size\u2019.")
        check("stretch_last", "Stretch the last row to the full width",
              "Only in \u2018Fit to the grid\u2019.", "Avoids an empty gap at the end.")
        check("borderless", "Remove window borders", "Turn this off to bring them back.",
              "Cleaner grid, no title bars.")
        check("bypass_min", "Bypass Roblox\u2019s minimum window size",
              "Lets windows be smaller than Roblox normally allows.", "Needed for very small windows.")
        measure = QPushButton("Re-measure")
        measure.setToolTip("Shows the minimum size Roblox enforces on a normal resize.")
        measure.clicked.connect(lambda _=False: self.background(self.measure_min))
        line(measure).setContentsMargins(22, 0, 0, 0)

        heading("Automation")
        check("auto_capture", "Auto-capture new Roblox windows",
              "Arranges the grid again when windows open or close.",
              "Re-arranges when a window opens or closes (OFF by default).")
        line(QLabel("Wait (milliseconds)"), spin("wait_ms", 0, 30000),
             info("How long to wait after a window appears before arranging."))
        text("Short wait so the new window can finish opening.")
        check("keep_layout", "Keep windows at their layout size",
              "Puts back windows whose size changed. F11 and minimized windows are left alone.",
              "Fixes windows that grow back to big after a rejoin (ON by default).")
        check("hide_covered", "Minimize Roblox windows covered by a full screen app",
              "Minimized windows keep running.",
              "Hidden windows are minimized, windows you open stay open (OFF by default).")
        check("hotkeys", "Enable hotkeys (F11 window size, F12 blocked)",
              "The keys work only while a Roblox window is in front.",
              "F11 full screen / smaller / layout, F12 blocked in Roblox, Ctrl+Alt+F9 arrange.")

        self.live_timer = QTimer(self, interval=500, singleShot=True)
        self.live_timer.timeout.connect(self.arrange)
        self.monitor.currentIndexChanged.connect(lambda _: self.layout_changed())
        for spin in self.spins.values():
            spin.valueChanged.connect(lambda _: self.layout_changed())
        for box in [self.custom] + list(self.checks.values()):
            box.toggled.connect(lambda _: self.layout_changed())
        self.checks["hotkeys"].toggled.connect(lambda _: self.apply_hotkeys())
        tabs.currentChanged.connect(lambda _: self.preview.isVisible() and self.refresh_windows())
        self.layout_changed(save=False)
        self.apply_hotkeys()
        self.keeper = LayoutKeeper(self)
        for loop in (self.keeper.lay_loop, self.keeper.lay_guard_loop, self.keeper.lay_hide_loop):
            threading.Thread(target=loop, daemon=True).start()

    def measure_min(self):
        wins = [h for h in find_window_map(list_roblox_pids()).values()
                if not ctypes.windll.user32.IsIconic(wintypes.HWND(h))]
        if not wins:
            return self.log("No visible Roblox window to measure.")
        hwnd, user32 = wintypes.HWND(wins[0]), ctypes.windll.user32
        left, top, w, h = self.window_rect(wins[0])
        flags = SWP_NOZORDER | SWP_NOACTIVATE
        user32.SetWindowPos(hwnd, None, left, top, 50, 50, flags)    # Roblox clamps this to its minimum
        _l, _t, min_w, min_h = self.window_rect(wins[0])
        user32.SetWindowPos(hwnd, None, left, top, w, h, flags)
        self.log("Roblox minimum window size: %d x %d." % (min_w, min_h))

    def layout_config(self):
        cfg = dict(LAYOUT_DEFAULTS, **(load_settings().get("layout") or {}))
        cfg.update({k: w.value() for k, w in self.spins.items()})
        cfg.update({k: w.isChecked() for k, w in self.checks.items()})
        cfg.update(monitor=max(0, self.monitor.currentIndex()),
                   size_mode="custom" if self.custom.isChecked() else "fit")
        return cfg

    def layout_changed(self, save=True):
        self.lay_cfg = self.layout_config()
        custom = self.custom.isChecked()
        self.spins["w"].setEnabled(custom)
        self.spins["h"].setEnabled(custom)
        self.checks["stretch_last"].setEnabled(not custom)
        self.checks["snap_size"].setEnabled(custom)
        self.preview.sync()
        self.lay_caption.setText("%d window(s) in the grid  -  %s" % (len(self.preview.acts), self.monitor.currentText()))
        if save:
            self.save_value(None, "layout", self.lay_cfg)
            if self.lay_cfg["live_apply"]:
                self.live_timer.start()

    def pid_uid(self, pid):
        return next((u for u, proc in list(self.procs.items()) if proc.pid == pid), None)

    def pid_name(self, pid):
        uid = self.pid_uid(pid)
        return next((a["name"] for a in self.accounts if a["id"] == uid), "PID %d" % pid)

    def windows(self):
        # [(pid, hwnd)] in the order of the grid cells, without the excluded ones
        with self.lay_lock:
            pids = list_roblox_pids()
            found = find_window_map(pids)
            self.lay_orphans = len(set(pids) - set(found))
            # saved order first (same "layout_order" keys as the old program), then the account list order
            saved = {k: n for n, k in enumerate(self.settings.get("layout_order") or [])}
            listed = {a["id"]: n for n, a in enumerate(self.accounts)}
            uids = {proc.pid: uid for uid, proc in list(self.procs.items())}

            def rank(pid):
                return saved.get(self.layout_key(pid), 10 ** 6 + listed.get(uids.get(pid), 10 ** 6)), pid
            self.lay_order = sorted(found, key=rank)
            return [(p, found[p]) for p in self.lay_order if p not in self.lay_excluded]

    def layout_key(self, pid):
        uid = next((u for u, proc in list(self.procs.items()) if proc.pid == pid), None)
        return str(uid) if uid is not None else "pid:%d" % pid

    def refresh_windows(self):
        def work():
            self.windows()
            self.bus.run.emit(self.show_window_list)
        self.background(work)

    def show_window_list(self):
        self.preview.sync()

    def reorder_cells(self, pids):
        # pids: the grid windows in their new order; windows outside the grid keep their places
        new = iter(pids)
        self.lay_order = [next(new) if pid not in self.lay_excluded else pid for pid in self.lay_order]
        self.commit_order()

    def commit_order(self):
        keys = [self.layout_key(pid) for pid in self.lay_order]
        others = [k for k in self.settings.get("layout_order") or [] if k not in keys and not k.startswith("pid:")]
        self.save_value(None, "layout_order", keys + others)
        self.show_window_list()
        self.arrange()

    def arrange(self):
        self.lay_cfg = self.layout_config()
        self.save_value(None, "layout", self.lay_cfg)
        self.background(self.arrange_worker, self.lay_cfg)

    def arrange_worker(self, cfg):
        count, (bad, errs) = self.keeper.lay_arrange_work()
        self.bus.run.emit(self.show_window_list)
        if not count:
            return self.log("No Roblox windows to arrange.")
        self.log("Windows arranged: %d%s" % (count, ", refused the size: %d" % len(bad) if bad else ""))
        if 5 in errs:
            self.log("Windows refused to move the windows (access denied). Start this app as administrator.")
        elif errs:
            self.log("Windows reported error code(s) %s while moving windows." % sorted(errs))

    @staticmethod
    def window_rect(hwnd):
        r = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def apply_hotkeys(self):
        for thread in self.hotkeys:
            thread.stop()
        self.hotkeys = []
        if not self.lay_cfg["hotkeys"]:
            return
        self.hotkeys = [
            HotkeyThread({1: (0x0003, 0x78, lambda: self.bus.run.emit(self.arrange), "Ctrl+Alt+F9")}, self.log),
            RobloxKeyHook(self.f11, self.log)]
        for thread in self.hotkeys:
            thread.start()

    def f11(self, hwnd):
        # full screen -> 80% of the screen -> back to the layout cell
        cfg = self.lay_cfg
        with self.lay_lock:
            monitors = list_monitors()
            mon = monitors[min(cfg["monitor"], len(monitors) - 1)]
            state = self.lay_big.get(hwnd)
            if state is None:
                self.lay_big[hwnd] = {"stage": 1, "rect": self.window_rect(hwnd)}
                left, top, right, bottom = mon["rect"]
                place_window(hwnd, (left, top, right - left, bottom - top), dict(cfg, borderless=True),
                                self.lay_orig)
            elif state["stage"] == 1:
                state["stage"] = 2
                left, top, right, bottom = mon["work"]
                w, h = int((right - left) * 0.8), int((bottom - top) * 0.8)
                rect = (left + (right - left - w) // 2, top + (bottom - top - h) // 2, w, h)
                place_window(hwnd, rect, dict(cfg, borderless=False), self.lay_orig)
            else:
                del self.lay_big[hwnd]
                place_window(hwnd, state["rect"], cfg, self.lay_orig)

    # ----- monitor -----
    def style_monitor(self):
        accent = accent_color()
        self.monitor_box.setStyleSheet(
            "QFrame#monBar, QFrame#monCard { background: %s; border: 1px solid %s; border-radius: 14px; }"
            "QLabel#monName { font-size: 11pt; font-weight: bold; } QLabel#monDim { color: #8a91a6; }"
            "QPushButton#monTool, QPushButton#monView { background: %s; border: 1px solid %s;"
            " border-radius: 8px; padding: 6px 12px; }"
            "QPushButton#monTool:hover, QPushButton#monView:hover { border-color: %s; }"
            "QPushButton#monView:checked { background: %s; border-color: %s; color: #ffffff; }"
            % (mix("#11121a", accent, 0.13), mix("#262c39", accent, 0.5),
               mix("#171b24", accent, 0.18), mix("#2d3445", accent, 0.45), accent,
               mix("#171b24", accent, 0.55), accent))

    def build_monitor_tab(self, tabs):
        page = ResizeWatch()
        col = QVBoxLayout(page)
        col.setSpacing(10)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(page)
        tabs.addTab(scroll, "Monitor")
        page.setMinimumWidth(300)    # the page follows the window, no sideways scrolling
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        accent = accent_color()
        self.monitor_box = page
        page.setProperty("swatch", True)
        self.style_monitor()
        bar = QFrame(objectName="monBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(14, 8, 10, 8)
        self.mon_title = QLabel(objectName="monName")
        row.addWidget(self.mon_title)
        row.addStretch(1)
        self.mon_view = self.settings.get("mon_view", "grid")
        group = QButtonGroup(page)
        for view, label in (("grid", "Grid"), ("list", "List")):
            b = QPushButton(label, objectName="monView", checkable=True)
            b.setProperty("swatch", True)
            b.setChecked(view == self.mon_view)
            b.clicked.connect(lambda _=False, v=view: self.change_monitor("mon_view", v))
            group.addButton(b)
            row.addWidget(b)
        options = QPushButton("Filter", objectName="monTool")
        options.setProperty("swatch", True)
        options.clicked.connect(lambda _=False: self.monitor_filter(options))
        row.addWidget(options)
        col.addWidget(bar)
        self.no_windows = QLabel("No Roblox windows running. Start some accounts from the Launch tab.", wordWrap=True)
        col.addWidget(self.no_windows)
        self.cards_grid = QGridLayout()
        self.cards_grid.setSpacing(10)
        col.addLayout(self.cards_grid)
        col.addStretch(1)
        self.cards, self.history, self.started_at, self.grid_key, self.capturing = {}, {}, {}, None, False
        self.mon_seen, self.mon_gone, self.mon_runs = {}, {}, {}
        self.monitor_page = scroll
        self.stats_timer = QTimer(self, interval=2000)
        self.stats_timer.timeout.connect(self.update_monitor)
        self.stats_timer.start()
        tabs.currentChanged.connect(lambda _: self.update_cards())
        self.update_monitor()
        page.resized.connect(lambda _: QTimer.singleShot(0, self.update_cards))    # reflow at once

    def change_monitor(self, key, value):
        self.save_value(None, key, value)
        if key == "mon_view":
            self.mon_view = value
        self.update_cards()

    def monitor_filter(self, button):
        menu = QMenu(self)
        shown = self.settings.get("mon_offline", True)
        a = menu.addAction("Show offline accounts")
        a.setCheckable(True)
        a.setChecked(shown)
        a.triggered.connect(lambda _=False: self.change_monitor("mon_offline", not shown))
        sub = menu.addMenu("Cards per row")
        for n in range(5):
            a = sub.addAction(str(n) if n else "Auto")
            a.setCheckable(True)
            a.setChecked(n == self.settings.get("mon_per_row", 0))
            a.triggered.connect(lambda _=False, v=n: self.change_monitor("mon_per_row", v))
        menu.exec(button.mapToGlobal(QPoint(0, button.height() + 4)))

    # per-account exclusions from global features: settings["skip"] = {feature: [user ids]}
    def is_skipped(self, feature, uid):
        return uid in (self.settings.get("skip") or {}).get(feature, [])

    def skipped_pids(self, feature):
        return {proc.pid for uid, proc in list(self.procs.items()) if self.is_skipped(feature, uid)}

    def set_skipped(self, feature, uid, skip):
        data = dict(self.settings.get("skip") or {})
        data[feature] = [u for u in data.get(feature, []) if u != uid] + ([uid] if skip else [])
        self.save_value(None, "skip", data)
        proc = self.procs.get(uid)
        if feature == "light" and skip and proc is not None and proc.pid in self.throttle.in_job:
            self.log("The CPU cap stays on this client until it is restarted.")

    def monitor_menu(self, key, button):
        card = self.cards.get(key)
        if not card:
            return
        pid, uid = card.pid, key if not str(key).startswith("pid:") else None
        menu = QMenu(self)

        def add(text, slot, enabled=True):
            a = menu.addAction(text)
            a.setEnabled(enabled)
            a.triggered.connect(lambda _=False: slot())
        if pid is not None:
            add("Focus window", lambda: self.focus_client(pid))
            add("Resize to layout", lambda: self.resize_client(pid))
            add("Minimize", lambda: self.minimize_client(pid))
            menu.addSeparator()
            add("Restart", lambda: self.restart_client(uid), uid in self.mon_runs)
            add("Close", lambda: self.close_client(pid))
        else:
            add("Launch again", lambda: self.restart_client(uid), uid in self.mon_runs)
            add("Remove from monitor", lambda: (self.mon_gone.pop(uid, None), self.update_cards()))
        if uid is not None:
            menu.addSeparator()
            for feature, text in (("afk", "Anti-AFK"), ("light", "Low-load / Efficiency"),
                                  ("relaunch", "Auto relaunch")):
                item = menu.addAction(text)
                item.setCheckable(True)
                item.setChecked(not self.is_skipped(feature, uid))
                item.toggled.connect(lambda on, f=feature: self.set_skipped(f, uid, not on))
        menu.exec(button.mapToGlobal(QPoint(0, button.height() + 4)))

    def restart_client(self, uid):
        # starts the account again with the same game / server it was launched with
        if self.launching:
            return self.log("A launch is already running.")
        a, params, desc = self.mon_runs[uid]
        self.launching = True
        stop = self.stop_flag = threading.Event()
        self.stop_account(uid)

        def work():
            try:
                if not stop.wait(2):
                    self.launch_one(a, params, desc, stop)
            except Exception as e:
                self.log("[%s] error: %s" % (a["name"], e))
            finally:
                self.launching = False
        self.background(work)

    def update_cards(self):
        now = time.time()
        uids = {proc.pid: uid for uid, proc in list(self.procs.items())}
        live = {uids.get(pid, "pid:%d" % pid): pid
                for pid in sorted(self.last_stats, key=lambda x: (self.started_at.get(x, 0), x))}
        self.mon_runs.update(self.wanted)
        for key in self.mon_seen:
            if key not in live and not str(key).startswith("pid:"):
                self.mon_gone[key] = now
        self.mon_seen = dict(live)
        for key in live:
            self.mon_gone.pop(key, None)
        known = {a["id"]: a["name"] for a in self.accounts}
        offline = [k for k in self.mon_gone if k in known] if self.settings.get("mon_offline", True) else []
        keys = list(live) + offline
        grid = self.mon_view == "grid"
        per_row = 1
        if grid:
            fits = max(1, self.monitor_page.viewport().width() // 430)
            per_row = min(self.settings.get("mon_per_row", 0) or fits, fits)    # never wider than the window
        layout_key = (grid, per_row, tuple(keys))
        if layout_key != self.grid_key:
            rebuild = self.grid_key is None or self.grid_key[0] != grid
            self.grid_key = layout_key
            for key in list(self.cards):
                self.cards_grid.removeWidget(self.cards[key])
                if rebuild or key not in keys:
                    card = self.cards.pop(key)
                    card.hide()
                    card.deleteLater()
            for c in range(8):
                self.cards_grid.setColumnStretch(c, 1 if c < per_row else 0)
            for i, key in enumerate(keys):
                if key not in self.cards:
                    self.cards[key] = MonCard(self, key, grid)
                self.cards_grid.addWidget(self.cards[key], i // per_row, i % per_row)
            self.no_windows.setVisible(not keys)
        self.mon_title.setText("Active accounts (%d)  <span style='color:%s'>\u25cf</span>"
                               % (len(live), "#35c46f" if live else "#8a91a6"))
        icons = getattr(self, "icons", {})
        for key in keys:
            card, pid = self.cards[key], live.get(key)
            card.pid = pid
            name = known.get(key, "Roblox  PID %s" % pid)
            if pid is None:
                ago = int(now - self.mon_gone[key])
                note = "Offline \u2022 %s ago" % fmt_dur(ago)
                card.show_data(name, "Offline", note, None, None, [], icons.get(key))
                continue
            cpu, mem = self.last_stats[pid]
            state = "Running"
            note = "open %s" % fmt_dur(int(now - self.started_at.get(pid, now)))
            if key in self.sess_open and self.sess_pid.get(key) == pid:
                state = "In game"
                note = "in game \u2022 %s" % fmt_dur(now - self.sess_open[key]["s"])
            card.show_data(name, state, note, cpu, mem, self.history[pid][0], icons.get(key))
        if grid and live and self.monitor_page.isVisible() and not self.capturing:
            self.capturing = True
            self.background(self.capture_worker, set(live.values()))

    def capture_worker(self, pids):
        frames = {}
        try:
            for pid, hwnd in find_window_map(pids).items():
                shot = capture_window(hwnd)
                if shot is not None:
                    frames[pid] = (shot.tobytes("raw", "RGB"), shot.width, shot.height)
        finally:
            def show():
                self.capturing = False
                for card in self.cards.values():
                    if card.shot and card.pid in frames:
                        data, w, h = frames[card.pid]
                        card.shot.picture = QPixmap.fromImage(
                            QImage(data, w, h, w * 3, QImage.Format_RGB888).copy())
                        card.shot.update()
            self.bus.run.emit(show)

    def update_monitor(self):
        on = self.multi.active
        self.badge.set_state(on, "Multi-instance: ACTIVE" if on else "Multi-instance: NOT ACTIVE")
        alive = {uid for uid, p in self.procs.items() if p.poll() is None}
        if alive != getattr(self, "shown_alive", set()):
            self.shown_alive = alive
            self.refresh()
        stats = sorted(collect_stats().items())
        cpus = [cpu for _pid, (cpu, _mem) in stats if cpu is not None]
        running = sum(p.poll() is None for p in self.procs.values())
        mems = [mem for _pid, (_cpu, mem) in stats]
        extra = {"run": "%d window(s)" % len(stats),
                 "cpu": "avg %.1f%%" % (sum(cpus) / len(cpus)) if cpus else "",
                 "mem": "avg %d MB" % (sum(mems) / len(mems)) if mems else ""}
        for key, value in (("run", "%d / %d" % (running, len(self.accounts))),
                           ("cpu", "%.1f%%" % sum(cpus) if cpus else "-"),
                           ("mem", "%d MB" % sum(mem for _pid, (_cpu, mem) in stats))):
            label = self.stats[key]
            label.setText("<span style='color:#8a91a6'>%s</span><br><b style='font-size:13pt'>%s</b>&nbsp;&nbsp;<span style='color:#8a91a6;font-size:8pt'>%s</span>"
                          % (label.title, value, extra[key]))
        self.last_stats = dict(stats)
        for pid, (cpu, mem) in stats:
            if pid not in self.history:
                self.history[pid] = ([], [])
                try:
                    self.started_at[pid] = psutil.Process(pid).create_time()
                except Exception:
                    self.started_at[pid] = time.time()
            for series, value in zip(self.history[pid], (cpu or 0.0, mem)):
                series.append(value)
                del series[:-MON_HIST]
        for pid in list(self.history):
            if pid not in self.last_stats:
                del self.history[pid]
                self.started_at.pop(pid, None)
        if hasattr(self, "sess_open"):
            self.update_cards()

    def window_of(self, pid):
        hwnd = find_window_map({pid}).get(pid)
        if not hwnd:
            self.log("[PID %d] window not found yet." % pid)
        return hwnd

    def focus_client(self, pid):
        hwnd = self.window_of(pid)
        if hwnd:
            focus_window(hwnd)

    def minimize_client(self, pid):
        hwnd = self.window_of(pid)
        if hwnd:
            ctypes.windll.user32.ShowWindow(wintypes.HWND(hwnd), 6)

    def resize_client(self, pid):
        cfg = self.layout_config()

        def work():
            wins = self.windows()
            monitors = list_monitors()
            mon = monitors[min(cfg["monitor"], len(monitors) - 1)]
            area = mon["rect"] if cfg["full_monitor"] else mon["work"]
            for (other, hwnd), rect in zip(wins, compute_layout(len(wins), area, cfg)):
                if other == pid:
                    place_window(hwnd, rect, cfg, self.lay_orig)
        self.background(work)

    def close_client(self, pid):
        for uid, proc in list(self.procs.items()):
            if proc.pid == pid:
                self.wanted.pop(uid, None)    # closed by hand: do not bring it back
        PidProc(pid).terminate()
        self.log("[PID %d] Roblox closed" % pid)

    def closeEvent(self, event):
        if self.options().get("qt_tray") and not self.quitting and self.tray.isSystemTrayAvailable():
            self.hide()
            return event.ignore()
        for uid in list(self.sess_open):
            self.sess_close(uid)
        save_sessions(self.stats_db)
        self.save_clients()
        self.tray.hide()
        self.stop_flag.set()
        self.closing.set()
        for thread in self.hotkeys:
            thread.stop()
        keep = ((self.options()["keep_multi"] or self.upd_restart)    # an update never drops multi-instance
                and self.multi.active and list_roblox_pids())
        if keep:
            spawn_multi_holder()    # before our own handles are closed
        self.multi.stop()
        if self.mem.helper:
            try:
                self.mem.helper_request({"cmd": "quit"}, 2)
            except Exception:
                pass
        if self.macro:
            self.macro.shutdown()
        event.accept()

    def log(self, text):
        low = text.lower()
        bad = any(word in low for word in ("error", "failed", "could not", "refused"))
        stamp = time.strftime("%H:%M:%S")

        def show():    # numbered on the window thread, so the numbers always match the order of the lines
            self.lines = getattr(self, "lines", 0) + 1
            self.logbox.appendHtml(
                "<span style='color:#444a5a'>%04d</span>&nbsp; <span style='color:#8a91a6'>%s</span>&nbsp; "
                "<span style='color:%s'>%s</span>" % (self.lines, stamp, "#f07a82" if bad else "#e9ecf3",
                                                      html.escape(text).replace("\n", "<br>")))
        self.bus.run.emit(show)

    def background(self, fn, *args):
        def work():
            try:
                fn(*args)
            except Exception as e:
                self.log("Error: %s" % e)
        threading.Thread(target=work, daemon=True).start()

    def selected(self):
        ids = {i.data(Qt.UserRole) for i in self.list.selectedItems()}
        return [a for a in self.accounts if a["id"] in ids]

    def refresh(self):
        if self.list.state() == QAbstractItemView.DraggingState:
            return
        keep = {a["id"] for a in self.selected()}
        groups = sorted({a.get("group", "") for a in self.accounts if a.get("group")})
        current = self.group.currentText()
        self.group.blockSignals(True)
        self.group.clear()
        self.group.addItems(["All groups"] + groups)
        self.group.setCurrentText(current if current in groups else "All groups")
        self.group.blockSignals(False)

        text = self.search.text().strip().lower()
        scroll = self.list.verticalScrollBar().value()
        self.list.clear()
        for a in self.accounts:
            hay = " ".join((a["name"], a.get("display", ""), a.get("note", ""))).lower()
            if text not in hay or (self.group.currentIndex() and a.get("group", "") != self.group.currentText()):
                continue
            state = self.presence.get(a["id"])
            proc = self.procs.get(a["id"])
            status = "" if state is None else ("Offline", "Online", "In game", "In studio")[min(state, 3)]
            if proc is not None and proc.poll() is None and status != "In game":
                status = "Running"
            if a["id"] in self.invalid:
                status = "Invalid cookie"
            item = QListWidgetItem(a.get("display") or a["name"])
            item.setData(Qt.UserRole, a["id"])
            item.setData(Qt.UserRole + 1, "   ".join(x for x in ("@" + a["name"], a.get("group"), a.get("note"),
                                                              used_text(a.get("last_used"))) if x))
            item.setData(Qt.UserRole + 2, status)
            if a["id"] in self.icons:
                item.setIcon(self.icons[a["id"]])
            self.list.addItem(item)
            item.setSelected(a["id"] in keep)
        self.list.verticalScrollBar().setValue(scroll)

    # ----- home and play statistics (same file format as the old program) -----
    def build_home_tab(self, tabs):
        page = ResizeWatch()
        col = QVBoxLayout(page)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        page.setMinimumWidth(300)    # the page follows the window, no sideways scrolling
        tabs.insertTab(0, scroll, "Home")
        col.addWidget(page_header("Home", "Your accounts and how long they have been farming.", 0))
        self.home_info = QLabel(wordWrap=True)
        self.home_info.setStyleSheet("color: #8a91a6")
        col.addWidget(self.home_info)

        bar = FlowLayout(spacing=12)
        actions, ranges = QWidget(), QWidget()
        row = QHBoxLayout(actions)
        row.setContentsMargins(0, 0, 0, 0)
        for text, slot in (("Add account", self.add_login), ("Check cookies", self.check)):
            b = QPushButton(text, objectName="accent" if text == "Add account" else "")
            b.clicked.connect(lambda _=False, f=slot: f())
            row.addWidget(b)
        bar.addWidget(actions)
        row = QHBoxLayout(ranges)
        row.setContentsMargins(0, 0, 0, 0)
        shown = QLabel("Show")
        shown.setStyleSheet("color: #8a91a6")
        row.addWidget(shown)
        self.range_key = self.settings.get("home_range", "7")
        if self.range_key not in ("7", "30", "all"):
            self.range_key = "7"
        self.range_group = QButtonGroup(self)
        for text, key in (("7 days", "7"), ("30 days", "30"), ("All time", "all")):
            b = QPushButton(text, objectName="range", checkable=True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(key == self.range_key)
            b.clicked.connect(lambda _=False, k=key: self.change_range(k))
            self.range_group.addButton(b)
            row.addWidget(b)
        bar.addWidget(ranges)
        col.addLayout(bar)

        tiles = QGridLayout()    # five tiles in a line, fewer per line when the tab is narrow
        tiles.setSpacing(8)
        self.tiles = {}
        for key, caption in (("total", "Time in game"), ("count", "Sessions"), ("avg", "Average session"),
                             ("longest", "Longest session"), ("afk", "Anti-AFK inputs")):
            tile = QFrame(objectName="tile")
            tile.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            tile.setMinimumWidth(0)
            outer_line = QHBoxLayout(tile)
            outer_line.setContentsMargins(10, 8, 10, 8)
            outer_line.setSpacing(8)
            tile.icon = TileIcon(key)
            outer_line.addWidget(tile.icon)
            inner = QVBoxLayout()
            outer_line.addLayout(inner, 1)
            inner.setSpacing(0)
            tile.val = QLabel("-")
            tile.val.setStyleSheet("font: bold 14pt 'Segoe UI'")
            small = QLabel(caption)
            small.setStyleSheet("color: #8a91a6; font-size: 8pt")
            inner.addWidget(tile.val)
            tile.delta = QLabel()
            foot = QHBoxLayout()
            foot.addWidget(small)
            foot.addStretch(1)
            foot.addWidget(tile.delta)
            inner.addLayout(foot)
            self.tiles[key] = tile
            tiles.addWidget(tile, 0, len(self.tiles) - 1)
        col.addLayout(tiles)
        self.tile_cols = 5

        self.charts = [
            Chart("Time in game per day", "Hours your accounts spent in a game - hover a bar for the exact time.",
                  None, icon="trend"),
            Chart("Time of day", "When your clients are most often in a game (your local time).", None,
                  label_every=3, icon="day"),
            Chart("Day of week", "Which days of the week you farm the most.", None, icon="week"),
            Chart("By account", "Which accounts spent the most time in a game.", None, horizontal=True, icon="account"),
            Chart("By game", "Which games (places) they were in.", None, horizontal=True, icon="game")]
        self.chart_grid = QGridLayout()
        self.chart_grid.setSpacing(10)
        col.addLayout(self.chart_grid)
        col.addStretch(1)
        self.chart_cols = 0

        def relayout(width):    # 2 columns when wide, 1 when narrow (with a margin so it never flickers)
            for tile in self.tiles.values():
                tile.icon.setVisible(width >= 900)
            per_line = 5 if width >= 560 else 3 if width >= 390 else 2
            if per_line != self.tile_cols:
                self.tile_cols = per_line
                for tile in self.tiles.values():
                    tiles.removeWidget(tile)
                for c in range(5):
                    tiles.setColumnStretch(c, 1 if c < per_line else 0)
                for i, tile in enumerate(self.tiles.values()):
                    tiles.addWidget(tile, i // per_line, i % per_line)
            cols = 2 if width >= (740 if self.chart_cols == 2 else 780) else 1
            if cols == self.chart_cols:
                return
            self.chart_cols = cols
            grid = self.chart_grid
            for chart in self.charts:
                grid.removeWidget(chart)
            for c in range(2):
                grid.setColumnStretch(c, 1 if c < cols else 0)
            for i, chart in enumerate(self.charts):
                if cols == 2:
                    r, c, span = (0, 0, 2) if i == 0 else ((i + 1) // 2, (i + 1) % 2, 1)
                else:
                    r, c, span = i, 0, 1
                grid.addWidget(chart, r, c, 1, span)
        page.resized.connect(relayout)
        relayout(page.width() or 900)

        self.stats_db, self.sess_open, self.sess_pid = load_sessions(), {}, {}
        self.stats_saved, self.home_last = time.time(), 0
        tabs.setCurrentIndex(0)
        self.home_page = scroll
        tabs.currentChanged.connect(lambda _: self.update_home(True))
        self.update_home(True)

    def change_range(self, key):
        self.range_key = key
        self.save_value(None, "home_range", key)
        self.update_home(True)

    def update_home(self, force=False):
        running = sum(p.poll() is None for p in self.procs.values())
        self.home_info.setText("Accounts: %d     Running clients: %d     In a game now: %d     Multi-instance: %s" % (
            len(self.accounts), running, len(self.sess_open), "ACTIVE" if self.multi.active else "NOT ACTIVE"))
        now = time.time()
        if not force and (not self.home_page.isVisible() or now - self.home_last < 15):
            return
        self.home_last = now
        d = stats_aggregate(self.stats_db["sessions"], now, {"7": 7, "30": 30}.get(self.range_key))
        first_day = time.strftime("%Y-%m-%d", time.localtime(d["ws"])) if d["ws"] else ""
        values = {"total": fmt_dur(d["total"]) if d["total"] else "0m", "count": str(d["count"]),
                  "avg": fmt_dur(d["avg"]) if d["count"] else "-",
                  "longest": fmt_dur(d["longest"]) if d["count"] else "-",
                  "afk": str(sum(n for day, n in self.stats_db["afk"].items() if day >= first_day))}
        # Compare with the same length of time right before; not available for "All time"
        days = {"7": 7, "30": 30}.get(self.range_key)
        prev = stats_aggregate(self.stats_db["sessions"], now - days * 86400, days) if days else None
        for key, tile in self.tiles.items():
            tile.val.setText(values[key])
            old = prev.get(key, 0) if prev else 0
            change = round((d[key] - old) * 100 / old) if old else None
            tile.delta.setVisible(change is not None)
            if change is not None:
                tile.delta.setText("%s %d%%" % ("\u2191" if change >= 0 else "\u2193", abs(change)))
                tile.delta.setStyleSheet("color: %s; font-size: 8pt" % ("#35c46f" if change >= 0 else "#f07a82"))
                tile.delta.setToolTip("Compared with the previous %d days" % days)
        local = time.localtime(now)
        charts = self.charts
        charts[0].set_data(d["day_labels"], d["day_vals"], len(d["day_vals"]) - 1)
        charts[1].set_data(["%02d" % i for i in range(24)], d["per_hour"], local.tm_hour)
        charts[2].set_data(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], d["per_wd"], local.tm_wday)
        for chart, key in ((charts[3], "by_acc"), (charts[4], "by_place")):
            chart.set_data([name for name, _ in d[key]], [seconds for _, seconds in d[key]])

    def set_ingame(self, uid, pid, info):
        if info.get("type") != 2:
            return self.sess_close(uid)
        place = str(info.get("place") or "")
        rec = self.sess_open.get(uid)
        if rec and ((place and rec["p"] and rec["p"] != place) or self.sess_pid.get(uid) != pid):
            self.sess_close(uid)
            rec = None
        if rec is None:
            name = next((a["name"] for a in self.accounts if a["id"] == uid), str(uid))
            rec = {"u": uid, "n": name, "p": place, "g": info.get("game") or "", "s": time.time(), "e": time.time()}
            self.stats_db["sessions"].append(rec)
            self.sess_open[uid], self.sess_pid[uid] = rec, pid
        else:
            rec["p"] = rec["p"] or place
            rec["g"] = rec["g"] or info.get("game") or ""

    def sess_close(self, uid):
        rec = self.sess_open.pop(uid, None)
        self.sess_pid.pop(uid, None)
        if rec is None:
            return
        rec["e"] = time.time()
        # under 15 s is a flicker, not a real session
        if rec["e"] - rec["s"] < 15 and rec in self.stats_db["sessions"]:
            self.stats_db["sessions"].remove(rec)

    def sess_beat(self):
        for uid, proc in list(self.procs.items()):
            if proc.poll() is not None:
                name = next((a["name"] for a in self.accounts if a["id"] == uid), uid)
                self.log("[%s] Roblox closed" % name)
                self.notify("ev_stop", "[%s] Roblox closed" % name)
                del self.procs[uid]
                self.sess_close(uid)
        now = time.time()
        for rec in self.sess_open.values():
            rec["e"] = now
        if now - self.stats_saved >= 60:
            self.stats_saved = now
            db = {"sessions": [dict(r) for r in self.stats_db["sessions"]], "afk": dict(self.stats_db["afk"])}
            self.background(save_sessions, db)

    def add_afk(self, count):
        day = time.strftime("%Y-%m-%d")
        self.stats_db["afk"][day] = self.stats_db["afk"].get(day, 0) + count

    # ----- account menu -----
    def show_menu(self, pos):
        menu = AccountMenu(self)
        menu.item("Launch selected", lambda: self.start_launch(self.selected()), "play", primary=True)
        menu.addSeparator()
        copy = menu.submenu("Copy", "copy")
        copy.menuAction().setProperty("badge", "Ctrl+C")
        for text, kind in (("Username", "name"), ("Password", "pass"), ("Username:password", "both"),
                           ("Profile link", "profile")):
            copy.item(text, lambda k=kind: self.copy_info(k))
        menu.item("Show account details (age, Robux, Premium)", self.show_details, "info")
        menu.item("Copy a fresh login ticket", self.copy_ticket, "ticket")
        menu.item("Open profile in browser", lambda: [os.startfile(a["profile"]) for a in self.selected()], "open")
        menu.item("Refresh cookie (rotates it, signs out other sessions)", self.refresh_cookies, "refresh")
        menu.addSeparator()
        move = menu.submenu("Move to group", "folder")
        move.item("(no group)", lambda: self.set_group(""))
        for g in sorted({a.get("group") for a in self.accounts if a.get("group")}):
            move.item(g, lambda x=g: self.set_group(x))
        move.item("New group...", self.new_group)
        menu.addSeparator()
        menu.item("Edit...", self.edit, "edit")
        menu.item("Remove", self.remove, "trash", danger=True)
        menu.addSeparator()
        menu.item("Re-login (update cookie, keep account)", self.relogin, "sync")
        menu.item("Add by cookie...", self.add_cookie, "cookie")
        menu.item("Refresh status", lambda: self.background(self.load_live, set(), True), "sync")
        running = [self.procs.get(a["id"]) for a in self.selected()]
        if any(proc is not None and proc.poll() is None for proc in running):
            menu.item("Stop selected", self.stop_selected, "stop")
        menu.exec(pos)

    def picked(self):
        accs = self.selected()
        if not accs:
            self.log("Select an account first.")
        return accs

    def to_clipboard(self, lines, message):
        if lines:
            QApplication.clipboard().setText("\n".join(lines))
            self.log(message % len(lines))

    def copy_info(self, kind):
        lines = []
        for a in self.picked():
            password = dec_text(a.get("password", ""))
            if kind in ("pass", "both") and not password:
                self.log("No saved password for %s (re-add the account and type the password)" % a["name"])
                continue
            lines.append({"name": a["name"], "pass": password, "both": "%s:%s" % (a["name"], password),
                          "profile": a["profile"]}[kind])
        self.to_clipboard(lines, "Copied %d line(s) to clipboard.")

    def show_details(self):
        accs = self.picked()
        if not accs:
            return
        self.log("Loading details for %d account(s)..." % len(accs))

        def work():
            out = []
            for a in accs:
                lines = ["%s (id %s)" % (a["name"], a["id"])]
                try:
                    session = make_session(load_cookie(a["id"]))
                except Exception as e:
                    out.append(lines[0] + "\n  Failed: %s" % e)
                    continue
                for title, url, read in (
                        ("Created", "https://users.roblox.com/v1/users/%s" % a["id"],
                         lambda r: (r.json().get("created") or "unknown")[:10]),
                        ("Robux", "https://economy.roblox.com/v1/user/currency", lambda r: r.json().get("robux")),
                        ("Premium", "https://premiumfeatures.roblox.com/v1/users/%s/validate-membership" % a["id"],
                         lambda r: "yes" if r.text.strip().lower() == "true" else "no")):
                    try:
                        r = session.get(url, timeout=15)
                        lines.append("  %s: %s" % (title, read(r) if r.status_code == 200 else "HTTP %d" % r.status_code))
                    except Exception as e:
                        lines.append("  %s: failed (%s)" % (title, e))
                out.append("\n".join(lines))
            self.bus.run.emit(lambda: QMessageBox.information(self, "Account details", "\n\n".join(out)))
        self.background(work)

    def copy_ticket(self):
        accs = self.picked()

        def work():
            tickets = []
            for a in accs:
                try:
                    tickets.append(get_ticket(load_cookie(a["id"])))
                except Exception as e:
                    self.log("[%s] ticket failed: %s" % (a["name"], e))
            self.bus.run.emit(lambda: self.to_clipboard(
                tickets, "Copied %d fresh login ticket(s). Treat them like a password."))
        if accs:
            self.background(work)

    def refresh_cookies(self):
        accs = self.picked()
        if not accs or QMessageBox.question(
                self, "Refresh cookie", "Rotate the cookie of %d account(s)?\nThis signs them out on all other "
                                        "devices and sessions." % len(accs)) != QMessageBox.Yes:
            return

        def work():
            for a in accs:
                try:
                    save_cookie(a["id"], refresh_cookie(load_cookie(a["id"])))
                    self.log("[%s] cookie refreshed" % a["name"])
                except Exception as e:
                    self.log("[%s] cookie refresh failed: %s" % (a["name"], e))
        self.background(work)

    def store_accounts(self):
        save_accounts(self.accounts)
        self.refresh()

    def sort_accounts(self, key):
        run = {uid for uid, p in self.procs.items() if p.poll() is None}
        keys = {"name": lambda a: a["name"].lower(),
                "display": lambda a: (a.get("display") or a["name"]).lower(),
                "group": lambda a: (not a.get("group"), (a.get("group") or "").lower(), a["name"].lower()),
                "used": lambda a: -(a.get("last_used") or 0),
                "running": lambda a: (a["id"] not in run, a["name"].lower())}
        self.accounts.sort(key=keys[key])
        self.store_accounts()
        self.log("Accounts sorted (%s). This is also the launch order." % key)

    def set_group(self, group):
        accs = self.picked()
        for a in accs:
            a["group"] = group
        self.store_accounts()
        self.log("Moved %d account(s) to %s." % (len(accs), "'%s'" % group if group else "no group"))

    def new_group(self):
        name, ok = QInputDialog.getText(self, "New group", "Group name:")
        if ok and name.strip():
            self.set_group(name.strip())

    def move_selected(self, step):
        accs = self.accounts
        chosen = {a["id"] for a in self.selected()}
        # only visible rows swap places, so filters do not hide the movement
        shown = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        slots = [i for i, a in enumerate(accs) if a["id"] in shown]
        order = range(1, len(slots)) if step < 0 else range(len(slots) - 2, -1, -1)
        for k in order:
            i, j = slots[k], slots[k + step]
            if accs[i]["id"] in chosen and accs[j]["id"] not in chosen:
                accs[i], accs[j] = accs[j], accs[i]
        self.store_accounts()

    def save_order(self):
        by_id = {a["id"]: a for a in self.accounts}
        shown = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        visible = set(shown)
        queue = iter(shown)
        self.accounts = [by_id[next(queue)] if a["id"] in visible else a for a in self.accounts]
        self.store_accounts()

    def stop_selected(self):
        for a in self.picked():
            self.stop_account(a["id"])

    def relogin(self):
        accs = self.selected()
        if len(accs) != 1:
            return self.log("Select exactly one account to re-login.")
        self.open_login(accs[0]["id"], accs[0]["name"])

    # ----- adding accounts -----
    login_busy = False    # only one login window at a time

    def add_login(self):
        self.open_login()

    def open_login(self, expect=None, username=""):
        if self.login_busy:
            return self.log("The login window is already open.")
        self.login_busy = True
        self.log("Opening the login window...")
        self.background(self.login_worker, expect, username)

    def login_worker(self, expect=None, username=""):
        fd, tmp = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        try:
            # the same login window the old program uses, in its own process
            done = subprocess.run([sys.executable] + ([] if getattr(sys, "frozen", False) else [os.path.abspath(__file__)]) + ["--login", tmp, username], stderr=subprocess.PIPE, text=True)
            self.login_busy = False
            with open(tmp, encoding="utf-8") as f:
                raw = f.read().strip()
            if not raw:
                self.log("pywebview is not installed, use More > Add by cookie."
                         if "WEBVIEW_MISSING" in (done.stderr or "") else "Login cancelled.")
                return
            try:
                data = json.loads(raw)
            except ValueError:
                data = {"cookie": raw}
            self.finish_add(data.get("cookie", "").strip(), data.get("password", ""), expect)
        finally:
            self.login_busy = False
            os.remove(tmp)

    def add_cookie(self):
        cookie, ok = QInputDialog.getText(self, "Add by cookie", ".ROBLOSECURITY:", QLineEdit.Password)
        if ok and cookie.strip():
            self.background(self.finish_add, cookie.strip(), "")

    def finish_add(self, cookie, password, expect=None):
        uid, name, display = get_user_full(cookie)
        if expect is not None and uid != expect:
            return self.log("Signed in as %s, which is another account. Nothing changed." % name)
        save_cookie(uid, cookie)

        def apply():
            old = next((a for a in self.accounts if a["id"] == uid), None)
            entry = dict(old or {"note": "", "group": "", "password": "", "last_used": None})
            entry.update(id=uid, name=name, display=display,
                         profile="https://www.roblox.com/users/%d/profile" % uid)
            if password:
                entry["password"] = enc_text(password)
            if old:
                self.accounts[self.accounts.index(old)] = entry
            else:
                self.accounts.append(entry)
            self.invalid.discard(uid)
            save_accounts(self.accounts)
            self.refresh()
            self.log("%s: %s" % ("Login updated" if old else "Added", name))
        self.bus.run.emit(apply)

    # ----- selected account actions -----
    def edit(self):
        accs = self.selected()
        if not accs:
            return self.log("Select an account first.")
        dlg = QDialog(self)
        dlg.setWindowTitle("Edit: %d" % len(accs))
        form = QFormLayout(dlg)
        group = QLineEdit(accs[0].get("group", ""))
        note = QLineEdit(accs[0].get("note", "") if len(accs) == 1 else "")
        note.setEnabled(len(accs) == 1)
        form.addRow("Group", group)
        form.addRow("Description", note)
        ok = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        ok.accepted.connect(dlg.accept)
        ok.rejected.connect(dlg.reject)
        form.addRow(ok)
        align_labels(dlg)
        if dlg.exec():
            for a in accs:
                a["group"] = group.text().strip()
                if len(accs) == 1:
                    a["note"] = note.text().strip()
            save_accounts(self.accounts)
            self.refresh()

    def remove(self):
        accs = self.selected()
        if not accs:
            return self.log("Select an account first.")
        names = ", ".join(a["name"] for a in accs[:10]) + ("..." if len(accs) > 10 else "")
        if QMessageBox.question(self, "Remove", "Remove %d account(s)?\n%s" % (len(accs), names)) != QMessageBox.Yes:
            return
        ids = {a["id"] for a in accs}
        for uid in ids:
            delete_cookie(uid)
        self.accounts = [a for a in self.accounts if a["id"] not in ids]
        save_accounts(self.accounts)
        self.refresh()
        self.log("Removed: %d" % len(ids))

    def check(self):
        accs = self.selected() or list(self.accounts)
        self.log("Checking: %d" % len(accs))
        self.background(self.check_worker, accs)

    def check_worker(self, accs):
        for a in accs:
            try:
                get_user_full(load_cookie(a["id"]))
                bad, msg = False, "cookie is OK"
            except requests.RequestException:
                self.log("[%s] no connection, not checked" % a["name"])
                continue
            except Exception as e:
                bad, msg = True, "invalid cookie: %s" % e

            def apply(uid=a["id"], bad=bad):
                (self.invalid.add if bad else self.invalid.discard)(uid)
                self.refresh()
            self.bus.run.emit(apply)
            self.log("[%s] %s" % (a["name"], msg))
            if bad:
                self.notify("ev_signout", "[%s] %s" % (a["name"], msg))
        self.log("Check finished.")


def main():
    if getattr(sys, "frozen", False):
        # child processes (holder, login window) must unpack their own temp dir
        os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    # background copies of this program: they run without the interface
    if len(sys.argv) > 1 and sys.argv[1] == "--holder":
        multi_holder()
        return 0
    if len(sys.argv) > 4 and sys.argv[1] == "--cleaner":
        cleaner_server(int(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
        return 0
    if len(sys.argv) > 2 and sys.argv[1] == "--login":
        login_window(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
        return 0
    opts = dict(OPT_DEFAULTS, **(load_settings().get("opts") or {}))
    if opts["run_as_admin"] and "--no-admin" not in sys.argv and not is_admin() and relaunch_as_admin():
        return 0
    os.makedirs(COOKIES_DIR, exist_ok=True)
    app = QApplication(sys.argv)
    look = load_look()
    # Migrate the previous built-in blue default; preserve any user-selected custom accent.
    if look["base"].lower() == "#5b8cff":
        look.update(base=THEMES[0][2], theme="midnight")
    saved_accent = shade_accent(look["base"], look["intensity"])
    LOOK.update(look, accent=saved_accent)
    app.setStyleSheet(theme(saved_accent))
    app.skin = Skin(saved_accent)
    app.installEventFilter(app.skin)
    # closes the old program (or its hidden helper), so only one of them writes the files
    try:
        adopt_singletons()
        quit_event, _lock = take_over_previous()
    except RuntimeError as e:
        QMessageBox.warning(None, "Account Manager", str(e))
        return 1
    if os.path.exists(ACCOUNTS_FILE):
        shutil.copy2(ACCOUNTS_FILE, ACCOUNTS_FILE + ".bak")
    icon = resource_path("icon.ico")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    window = Window()
    window.show()
    window.start_updates()
    try:
        for attr, value in ((20, 1), (35, 0x120D0B), (36, 0xF3ECE9)):
            v = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(int(window.winId())), attr, ctypes.byref(v), 4)
    except Exception:
        pass
    watch = QTimer(interval=500)    # a newer copy (either program) asks this one to close
    watch.timeout.connect(lambda: K32.WaitForSingleObject(quit_event, 0) == 0 and window.quit_app())
    watch.start()
    code = app.exec()
    if window.upd_restart:
        args = [a for a in sys.argv[1:] if a == "--no-admin"]
        subprocess.Popen([sys.executable] + args, cwd=BASE_DIR)
    return code


if __name__ == "__main__":
    sys.exit(main())
