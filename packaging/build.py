"""
Build Phone Deck for Windows:
  dist/PhoneDeck/            the app folder (PhoneDeck.exe + _internal/)
  dist/PhoneDeckSetup.exe    the installer, if Inno Setup's ISCC.exe is available

Used by build_exe.bat and GitHub Actions. Run from the repo root:  python packaging/build.py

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


def main():
    v = version()
    sep = ";" if os.name == "nt" else ":"
    print(f"Building Phone Deck {v}")
    subprocess.check_call([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed",
        "--name", "PhoneDeck", "--icon", "icon.ico", "--version-file", version_file(v),
        "--add-data", f"deck_page.html{sep}.", "--add-data", f"icon.ico{sep}.",
        "--hidden-import", "pynput.keyboard._win32", "--hidden-import", "pynput.mouse._win32",
        "Phone Deck.pyw",
    ])
    iscc = find_iscc()
    if not iscc:
        print("Inno Setup not found: built dist/PhoneDeck/ only (no installer).")
        return
    subprocess.check_call([iscc, f"/DMyVersion={v}", os.path.join("packaging", "PhoneDeck.iss")])
    print("Installer: dist/PhoneDeckSetup.exe")


if __name__ == "__main__":
    main()
