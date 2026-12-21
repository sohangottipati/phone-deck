# Phone Deck

Turn an old Android phone into a Stream Deck for your Windows PC, over Wi-Fi. Nothing gets installed on the phone: the PC serves a web page and the phone's browser shows it. It was built for an LG-H345 on Android 5.1.1 with its stock browser, so it should run on almost any phone.

![Buttons, the "Claude Code is done" banner and the Stats tab](docs/phone.png)

- **Buttons** for hotkeys, media keys, apps, websites, commands and typed text. They fill the whole screen, in portrait or landscape.
- **Feel it:** one short buzz when an action works, a rough double buzz when it fails.
- **"Claude Code is done" buzz:** the phone buzzes and shows a banner when Claude Code finishes a task or needs your answer.
- **Stats tab:** CPU and GPU load and temperature, RAM, VRAM, disk and network, with live graphs.
- **Live config:** edit `deck.json`, save, and every phone updates.
- **The PC app** shows the address and key for the phone, a live copy of your buttons that lights up as you press them, and the settings. It updates itself.

![The Phone Deck window on the PC](docs/pc.png)

Try the demo in your browser: [sohan.website/deck/demo](https://sohan.website/deck/demo).

## Download

**[Download PhoneDeckSetup.exe](https://github.com/sohangottipati/phone-deck/releases/latest/download/PhoneDeckSetup.exe)** (Windows 10 or 11, no Python needed, no admin rights needed). Older versions are on the [Releases](https://github.com/sohangottipati/phone-deck/releases) page.

## Set up the PC

1. Run `PhoneDeckSetup.exe`. It installs Phone Deck for your user only (in `%LOCALAPPDATA%\Programs\Phone Deck`), adds it to the Start menu and opens it. Uninstall it from **Settings → Apps** like any other app.
2. **"Windows protected your PC"?** Click **More info**, then **Run anyway**. The installer isn't code-signed yet, so SmartScreen warns about any download it hasn't seen often. See [Antivirus and SmartScreen](#antivirus-and-smartscreen).
3. **Windows Firewall** asks once: allow it on **Private networks**. Your home Wi-Fi needs to be set to Private in Windows.
4. The Phone Deck window shows your **PC address** and **key**. Leave it open (or minimized) while you use the deck.
5. Optional: click **Create desktop shortcut**, and tick **Start when Windows starts** so it's always running.

Your buttons, key and settings live in `%APPDATA%\PhoneDeck`, apart from the app, so updates and reinstalls keep them. **Open folder** in the window takes you there.

## Updates

You only install once. Each time Phone Deck opens, it checks this repo's latest release. If there's a newer version, a popup shows what's new with **Update now**, **Later** and **Skip this version**. **Update now** downloads the new installer, checks it against the size and SHA-256 that GitHub reports, installs it silently and reopens Phone Deck. Your buttons, key and settings stay as they are. **Check for updates** at the top of the window checks on demand (and still offers a version you skipped).

Running from source, the popup opens the download page instead.

Coming from 1.1.0 or older (the single `PhoneDeck.exe`)? Install `PhoneDeckSetup.exe` once by hand; after that, updates are automatic. You can delete the old `PhoneDeck.exe`, and if you had **Start when Windows starts** on, the new app re-points it to itself.

## Set up the phone

1. Connect the phone to the **same Wi-Fi** as the PC.
2. In the phone's browser, open **[sohan.website/deck](https://sohan.website/deck)** and enter the PC address and key from the window. The phone remembers them, so next time that page opens the deck by itself.
   - You can also type the full link from the window (`http://192.168.x.x:8770/?k=...`) straight into the browser and bookmark it.
3. Tap the big button to go **fullscreen**, and the buttons appear.
4. Set the phone's screen timeout to the longest option (Settings → Display) and keep it on a charger, so the deck stays on.

## Change the buttons

Click **Edit buttons** in the window. The editor opens in your browser, with your phone's screen next to the settings:

- **What you see is what the phone shows.** The preview is the real phone page at the LG-H345's screen size, in landscape or portrait.
- **Click** a button to change its label, color, icon and what it does. For keys, click the box and press the shortcut.
- **Drag** a button to move it, or drop it on a tab to move it to that tab.
- **+** adds a button to the tab you're on. **Add tab** adds a tab; tabs can be renamed, dragged into a new order and deleted (a deck keeps at least one). New installs start with Main, Apps and Chat. Stats is built in and always last.
- **Try it on this PC** runs the button's action once.
- Everything saves on its own and reaches the phone right away. **Undo** (Ctrl+Z) takes back any change, deletes included.

The editor only opens on this PC (at `127.0.0.1`, with your key), because buttons can run commands.

It all lives in `deck.json`, which you can also edit by hand (**Open folder** in the window); save it and the phone updates within a second. Each tab has a name and a list of buttons; each button has a `label`, a `color`, an optional `icon`, and an `action`:

```json
{"label": "Mute Mic", "color": "#c0392b", "icon": "mic-off", "action": {"type": "hotkey", "keys": "ctrl+shift+m"}}
```

| action type | fields | example |
|---|---|---|
| `hotkey` | `keys` | `"ctrl+shift+m"`, `"win+d"` |
| `media` | `key` | `play_pause`, `next`, `prev`, `vol_up`, `vol_down`, `mute` |
| `open` | `target` | a website, file, folder, or app link like `spotify:` |
| `run` | `cmd` | `"calc"` |
| `text` | `text` | `"gg"` |
| `multi` | `steps`, `delay` | a list of the actions above, run in order |

Key names for hotkeys: `ctrl shift alt win`, `a`–`z`, `0`–`9`, `f1`–`f24`, `esc tab enter space backspace delete home end page_up page_down up down left right print_screen`.

Icons: `mic-off headphones crop prev play-pause next vol-down vol-up mute music chat youtube calculator activity monitor sparkle folder lock message copy paste globe terminal keyboard bolt`. Without an `icon`, one is picked from the action and label.

Buttons are laid out automatically to fill the screen, so you don't set columns. `deck.example.json` is the default deck.

## Buzz when Claude Code is done

If you use [Claude Code](https://claude.com/claude-code) on the same PC, the phone can tell you when it finishes, so you can walk away while it works.

1. In the Phone Deck window, click **Add to Claude Code**. It adds two hooks to `~/.claude/settings.json`: **Stop** (green banner, "ta-da" buzz when a task is done) and **Notification** (orange banner, two long buzzes when Claude Code needs your answer). Your other settings are kept, and the old file is saved as `settings.json.bak`.
2. Restart Claude Code.
3. **Test buzz** in the window checks the phone without Claude Code.

Prefer to do it by hand? **Copy hook** copies the settings, or run `python phone_deck.py --claude-hooks`. The hook runs:

```bash
curl -s -m 3 --data-binary @- http://127.0.0.1:8770/notify || true
```

Any other script can buzz the phone too. From this PC no key is needed; from another device add `?k=<key>`:

```bash
curl -X POST "http://127.0.0.1:8770/notify?kind=info&title=Render%20done" -d "video.mp4 is ready"
```

`kind` is `done`, `attention` or `info`.

## Stats tab

The last tab on the phone shows the PC's stats. The PC only measures them while a phone has the tab open.

- CPU, RAM, disk and network work out of the box.
- **NVIDIA GPUs** (load, temperature, VRAM, power, fan) work if `nvidia-smi` is available, which it is when the NVIDIA driver is installed.
- **CPU temperature on Windows** (and AMD or Intel GPU temperature) needs the free [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor), because Windows doesn't give that reading to normal programs:
  1. Run LibreHardwareMonitor **as administrator**.
  2. Turn on **Options → Remote Web Server → Run** (port 8085).
  3. Tick **Options → Run On Windows Startup** so it's always there.

  Without it, the CPU temp tile says "no sensor".

## Troubleshooting

- **The phone can't connect.** Same Wi-Fi? Firewall allowed on Private networks? Is your Wi-Fi set to Private in Windows (Settings → Network → your Wi-Fi → Network profile type)? Is the window showing "Running"?
- **"Wrong or missing key."** The key in the link doesn't match the window. **New key** makes a fresh one; enter it on the phone.
- **The PC address changed.** Routers sometimes give the PC a new address. Open sohan.website/deck, tap **Change PC or key**, and enter the new one. Reserving the PC's address in your router stops this.
- **"Port 8770 is already in use."** Phone Deck is already running, maybe minimized or started with Windows.
- **A button flashes red.** The phone shows the error. Usually a typo in `deck.json`, like an unknown key name.
- **No buzz.** The phone only buzzes while its screen is on and the deck is open in the browser.
- **Antivirus flags it.** See below.

## Antivirus and SmartScreen

Phone Deck presses keys on your PC and is made with PyInstaller, two things antivirus engines watch for, so it can be mistaken for malware. The builds are set up to avoid that:

- It ships as a normal installer (Inno Setup) with a regular app folder, not a one-file exe that unpacks itself into a temp folder at every launch, which is the pattern Defender flags most.
- PyInstaller's launcher is compiled from source for every build, instead of the prebuilt one that countless other programs, malware included, share.
- The exe carries proper version info (product name, version, publisher).
- Every release is built by GitHub Actions from the code in this repo, and the updater checks the SHA-256 GitHub reports before installing.

Two things only code signing fixes, and the false-positive report is how you clear a detection quickly:

- **SmartScreen** ("Windows protected your PC") shows for unsigned downloads. Release builds are set up to be signed through the free [SignPath Foundation](https://signpath.org/) program for open-source projects; see [CODE_SIGNING.md](CODE_SIGNING.md) for the policy and status. A signed download can still show the warning for a short while until it has been downloaded enough.
- **If Defender still flags a release**, report it as a false positive at [Microsoft's file submission page](https://www.microsoft.com/wdsi/filesubmission) (choose *Incorrectly detected as malware*). Microsoft usually clears it within a day or two, for everyone.

Or run from source (below), which has nothing to flag.

## Run from source

Needs [Python](https://www.python.org/downloads/) 3.10 or newer.

1. Download this repo (**Code → Download ZIP**) and unzip it.
2. Double-click **`Phone Deck.pyw`**. The first time, it offers to install `aiohttp`, `pynput` and `psutil`.

Here, `deck.json` and `deck_key.txt` live next to the script. From a terminal, `python phone_deck.py` runs the server without the window (`--test` logs presses instead of pressing keys, `--port 8770`, `--new-key`).

To build it yourself, double-click `build_exe.bat`; it makes the app in `dist\PhoneDeck\` and, if [Inno Setup 6](https://jrsoftware.org/isdl.php) is installed, `dist\PhoneDeckSetup.exe`. To ship a new version, publish a release on GitHub (**Releases → Draft a new release**, a new tag like `v1.2.0`, **Publish**). GitHub Actions stamps that version into the app, builds the installer and attaches it. Everyone running an older version gets the update popup next time they open Phone Deck, and the download link always points to the latest release. Tags must look like `v1.2.3`.

## How it works

```
 Phone (browser)                        PC (Python, aiohttp)
 ┌──────────────────┐   WebSocket   ┌──────────────────────────────┐
 │ deck_page.html   │ ────────────► │ phone_deck.py                │
 │ (served by PC)   │ ◄──────────── │  ├─ pynput: keys, media, apps│
 │ touch + vibrate  │   Wi-Fi/LAN   │  ├─ psutil / nvidia-smi /    │
 └──────────────────┘               │  │   LibreHardwareMonitor     │
                                    │  └─ POST /notify (hooks)     │
                                    └──────────────────────────────┘
```

- The phone page is plain ES5 with prefixed CSS, so a 2015-era browser runs it.
- **The phone never sees or sends actions.** It gets labels, colors and icon names, and sends `{"press": [page, button]}`. The PC looks up the action itself, so a phone can only press buttons that are already in `deck.json`.
- Every page and WebSocket request needs the secret key, or it gets a 403. Only `POST /notify` from the PC itself skips the key.
- Phone Deck is meant for your home network. Don't forward its port to the internet: its buttons can run commands on your PC.

| file | what it is |
|---|---|
| `Phone Deck.pyw` | the window app (tkinter) |
| `updater.py` | checks for, downloads and installs updates |
| `phone_deck.py` | the server |
| `deck_page.html` | the phone page |
| `edit_page.html` | the button editor (opened by Edit buttons) |
| `deck.example.json` | the default buttons |
| `packaging/` | build script, installer script (`PhoneDeck.iss`), release version stamp, SignPath artifact configurations |
| `CODE_SIGNING.md` | code signing policy and privacy statement |
| `build_exe.bat`, `icon.ico` | build it yourself |

Never commit `deck.json`, `deck_key.txt` or `settings.txt`. They're in `.gitignore`.
