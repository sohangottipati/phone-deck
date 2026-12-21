"""
Update check for Phone Deck.

When the app opens, it asks GitHub for the latest release of
sohangottipati/phone-deck. If that release is newer than VERSION and has a
PhoneDeck.exe attached, the window offers to update:

  1. download the new exe next to the running one (PhoneDeck.exe.new),
     checking its size and SHA-256 against what GitHub reports
  2. rename the running exe to PhoneDeck.exe.old (Windows allows renaming a
     running exe, just not overwriting it) and move the new one into place
  3. start the new exe and quit; the new one deletes PhoneDeck.exe.old

Running from source (Phone Deck.pyw), it only offers to open the download page.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request

from phone_deck import VERSION

REPO = "sohangottipati/phone-deck"
LATEST_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
ASSET = "PhoneDeck.exe"
UA = f"PhoneDeck/{VERSION} (+https://github.com/{REPO})"


def parse_version(v):
    """'v1.2.0' -> (1, 2, 0). Anything unparseable -> None."""
    m = re.match(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?$", str(v).strip())
    if not m:
        return None
    return tuple(int(x or 0) for x in m.groups())


def is_newer(latest, current=VERSION):
    a, b = parse_version(latest), parse_version(current)
    return a is not None and b is not None and a > b


def latest_release(timeout=6):
    """The latest release as {"version", "notes", "url", "asset_url", "size", "sha256"}, or None."""
    req = urllib.request.Request(LATEST_API, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    return release_info(data)


def release_info(data):
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    asset = next((a for a in data.get("assets", []) if a.get("name") == ASSET), None)
    digest = str((asset or {}).get("digest") or "")
    return {
        "version": str(data.get("tag_name", "")).lstrip("v"),
        "notes": str(data.get("body") or "").strip(),
        "url": data.get("html_url") or RELEASES_PAGE,
        "asset_url": asset.get("browser_download_url") if asset else None,
        "size": asset.get("size") if asset else None,
        "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else None,
    }


def check(skip_version=None):
    """The release to offer, or None (up to date, skipped, still building, offline...)."""
    try:
        rel = latest_release()
    except Exception:
        return None
    if not rel or not is_newer(rel["version"]):
        return None
    if skip_version and rel["version"] == skip_version:
        return None
    if can_self_update() and not rel["asset_url"]:
        return None  # release published but the exe isn't attached yet
    return rel


def can_self_update():
    return bool(getattr(sys, "frozen", False)) and os.name == "nt"


def download(rel, dest, progress=None):
    """Download the new exe to dest and verify it. Raises on any problem."""
    req = urllib.request.Request(rel["asset_url"], headers={"User-Agent": UA})
    h = hashlib.sha256()
    done = 0
    with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:
        total = rel.get("size") or int(r.headers.get("Content-Length") or 0)
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    if rel.get("size") and done != rel["size"]:
        raise IOError(f"download was {done} bytes, expected {rel['size']}")
    if rel.get("sha256") and h.hexdigest() != rel["sha256"]:
        raise IOError("download didn't match the checksum GitHub reported")
    with open(dest, "rb") as f:
        if f.read(2) != b"MZ":
            raise IOError("download isn't a Windows program")


def swap_in(new_path, exe_path):
    """Put new_path where exe_path is. The running exe is renamed out of the way first."""
    old = exe_path + ".old"
    if os.path.exists(old):
        os.remove(old)
    os.rename(exe_path, old)
    try:
        os.replace(new_path, exe_path)
    except OSError:
        os.rename(old, exe_path)  # put things back
        raise


def restart(exe_path):
    """Start the new exe as a fresh process (not as a child of this PyInstaller bundle)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([exe_path], env=env, close_fds=True, creationflags=flags,
                     cwd=os.path.dirname(exe_path))


def cleanup_old():
    """After an update: remove the previous exe (it was still running during the swap)."""
    if not getattr(sys, "frozen", False):
        return
    old = sys.executable + ".old"
    for _ in range(20):
        try:
            if os.path.exists(old):
                os.remove(old)
            return
        except OSError:  # the old process may still be exiting
            import time
            time.sleep(0.5)
