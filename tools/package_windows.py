"""Package an existing Windows build; no network or publication side effects."""
from pathlib import Path
import hashlib
import shutil
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from modbus_explorer import __version__


def main():
    out = ROOT / "release"
    out.mkdir(exist_ok=True)
    exe_name = f"Modbus-Explorer-{__version__}.exe"
    source = ROOT / "dist" / exe_name
    if not source.is_file():
        raise SystemExit("Windows-EXE fehlt. Zuerst PyInstaller ausführen.")
    shutil.copy2(source, out / exe_name)
    copies = {
        "docs/ANLEITUNG.txt": "ANLEITUNG.txt",
        "docs/Anleitung-Modbus-Explorer.pdf": "Anleitung-Modbus-Explorer.pdf",
        "THIRD_PARTY_NOTICES.md": "THIRD_PARTY_NOTICES.md",
    }
    for src, name in copies.items():
        shutil.copy2(ROOT / src, out / name)
    archive = out / f"Modbus-Explorer-{__version__}-Windows-Portable.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for name in [exe_name, *copies.values()]:
            z.write(out / name, name)
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None:
            raise SystemExit("ZIP-Prüfung fehlgeschlagen")
    names = [exe_name, archive.name, "Anleitung-Modbus-Explorer.pdf", "ANLEITUNG.txt", "THIRD_PARTY_NOTICES.md"]
    (out / "SHA256SUMS.txt").write_text("".join(hashlib.sha256((out / n).read_bytes()).hexdigest() + "  " + n + "\n" for n in names), encoding="utf-8")
    print(archive)


if __name__ == "__main__":
    main()
