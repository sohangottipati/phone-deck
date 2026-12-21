"""
Build Phone Deck for Windows:
  dist/PhoneDeck/            the app folder (PhoneDeck.exe + _internal/)
  dist/PhoneDeckSetup.exe    the installer, if Inno Setup's ISCC.exe is available

Used by build_exe.bat and GitHub Actions. Run from the repo root:
  python packaging/build.py             app, then installer
  python packaging/build.py app         only the app folder
  python packaging/build.py installer   only the installer, from an existing dist/PhoneDeck/
GitHub Actions builds in two steps so SignPath can sign PhoneDeck.exe before
it goes into the installer, and then sign the installer.

Why a folder + installer instead of one self-extracting exe: a "onefile" exe
unpacks itself to a temp folder and runs from there, which is what malware
droppers do, so antivirus engines (Microsoft Defender included) often flag it.
A normal installed folder is much less likely to be flagged.
"""
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def version():
    with open("phone_deck.py", encoding="utf-8") as f:
        m = re.search(r'^VERSION = "([^"]+)"', f.read(), re.M)
    return m.group(1)


def version_file(v):
    """Windows version info (shown in the exe's Properties -> Details)."""
    nums = (tuple(int(x) for x in re.findall(r"\d+", v)) + (0, 0, 0, 0))[:4]
    text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Sohan Gottipati'),
      StringStruct('FileDescription', 'Phone Deck'),
      StringStruct('FileVersion', '{v}'),
      StringStruct('InternalName', 'PhoneDeck'),
      StringStruct('LegalCopyright', 'Sohan Gottipati'),
      StringStruct('OriginalFilename', 'PhoneDeck.exe'),
      StringStruct('ProductName', 'Phone Deck'),
      StringStruct('ProductVersion', '{v}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    os.makedirs("build", exist_ok=True)
    path = os.path.join("build", "version_info.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def find_iscc():
    found = shutil.which("iscc") or shutil.which("ISCC")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            for sub in ("Inno Setup 6", r"Programs\Inno Setup 6"):
                p = os.path.join(base, sub, "ISCC.exe")
                if os.path.exists(p):
                    return p
    return None


def build_app(v):
    sep = ";" if os.name == "nt" else ":"
    print(f"Building Phone Deck {v}")
    subprocess.check_call([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed",
        "--name", "PhoneDeck", "--icon", "icon.ico", "--version-file", version_file(v),
        "--add-data", f"deck_page.html{sep}.", "--add-data", f"edit_page.html{sep}.", "--add-data", f"icon.ico{sep}.",
        "--hidden-import", "pynput.keyboard._win32", "--hidden-import", "pynput.mouse._win32",
        "Phone Deck.pyw",
    ])


def build_installer(v, required):
    iscc = find_iscc()
    if not iscc:
        if required:
            sys.exit("Inno Setup 6 (ISCC.exe) not found.")
        print("Inno Setup not found: built dist/PhoneDeck/ only (no installer).")
        return
    if not os.path.exists(os.path.join("dist", "PhoneDeck", "PhoneDeck.exe")):
        sys.exit("dist/PhoneDeck/PhoneDeck.exe not found: build the app first.")
    subprocess.check_call([iscc, f"/DMyVersion={v}", os.path.join("packaging", "PhoneDeck.iss")])
    print("Installer: dist/PhoneDeckSetup.exe")


def main():
    stage = sys.argv[1] if len(sys.argv) > 1 else "all"
    if stage not in ("all", "app", "installer"):
        sys.exit("usage: python packaging/build.py [app|installer]")
    v = version()
    if stage in ("all", "app"):
        build_app(v)
    if stage in ("all", "installer"):
        build_installer(v, required=stage == "installer")


if __name__ == "__main__":
    main()
