<div align="center">

# Account Manager

**Run, manage and launch many Roblox accounts at once, with window layouts, presets and performance tools.**

[![Download](https://img.shields.io/badge/Download-latest-5B8CFF?style=for-the-badge)](https://raw.githubusercontent.com/Fishka132312/Roblox-Account-Manager/main/installer/AccountManager.zip)
[![Website](https://img.shields.io/badge/Website-visit-C4CAD6?style=for-the-badge)](https://fishka132312.github.io/Roblox-Account-Manager/)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue?style=for-the-badge)](LICENSE)

</div>

---

Account Manager is a free Roblox account manager and multi-instance launcher for Windows, made by **fi6ka**. Add your accounts once, launch as many as you want at the same time and arrange their windows on your screen. The interface is built with Python and Qt (PySide6), so it stays smooth when you resize or maximize the window.

## Features

**Accounts**
- Log in with a built-in browser, or add an account by cookie
- Saved password, groups, description, profile pictures, live status (in game / online / offline)
- Drag an account card up or down to change the order, or use Up / Down; sort by name, group, last used or running first
- Right-click menu: copy username, password, username:password or profile link, show details (age, Robux, Premium), open the profile, refresh the cookie, re-login without removing the account
- Check of all saved logins at start-up

**Launching**
- Join a game, a specific server (Job ID), a private server, or follow a player
- Search a game by name and pick a server from a list
- Delay between accounts, auto-relaunch watcher, Launch selected and Stop all (Stop all also cancels accounts still waiting in the queue)

**Window layout**
- Automatic grid, custom rows / columns or a fixed size, gaps, margins, multi-monitor, borderless windows
- Live preview and a list of your Roblox windows with avatars (hover an avatar to see the account)

**Presets**
- Save what is running, or build a preset from any accounts in your list, they do not have to be running
- A picture per preset and round avatars of the accounts inside
- Run a preset on demand or when the app starts

**Performance**
- Efficiency mode, CPU priority, RAM cleaner, low-load mode for AFK farming
- FPS cap, graphics presets and custom FastFlags

**Extras**
- Anti-AFK, macro recorder (record and replay mouse and keyboard)
- Monitor tab, Discord webhook alerts and optional control from Discord
- System tray icon

## Download and run

1. Click **Download** above to get `AccountManager.zip`.
2. Extract the zip anywhere, for example to your Desktop.
3. Open the `AccountManager` folder and run `AccountManager.exe`.

Your accounts and settings are stored in the `RobloxMultiData` folder that is created next to the exe. Keep the exe in that folder.

**From source** (needs Python 3.10+ on Windows; the interface uses PySide6):

```
pip install -r requirements.txt
python AccountManager.py
```

## Safety

- Cookies, passwords and the webhook / bot token are encrypted with Windows DPAPI: only the same Windows user on the same PC can decrypt them.
- Your data stays on your PC. The app talks to Roblox, to GitHub to check for updates, and to Discord only if you set up a webhook or bot.
- Never share the `RobloxMultiData` folder. A cookie is a login.

## Warning: use at your own risk

Running several Roblox clients and automating input (multi-instance, anti-AFK, macros) is against Roblox's rules and can get accounts moderated. Roblox can also change its client at any time and break this.

- Use your own accounts and accept the risk.
- Add a verified email and 2-step verification to every account so you can recover it.
- Not affiliated with Roblox Corporation.

## FAQ

**Is it free?** Yes.

**My antivirus flags the exe.** The program automates windows and keyboard input, and exe files built with PyInstaller are often flagged by mistake. The source is in this repository, so you can read it or build the exe yourself.

**How do I update?** The app offers new versions itself (Settings > Updates). Your `RobloxMultiData` folder stays.

**What is `installer/updater.json`?** It holds the latest version number, the download link and the SHA-256 of the zip, so the app can check for updates.

## Build the exe yourself

```
pip install -r requirements.txt pyinstaller
python build_release.py 1.0.0 "First release"
```

This builds the exe, copies it to `installer/AccountManager.exe` and updates `installer/updater.json`. After you push, GitHub Actions packs the exe into `installer/AccountManager.zip`.

## License

Released under the GNU GPL-3.0 license, see [LICENSE](LICENSE).
