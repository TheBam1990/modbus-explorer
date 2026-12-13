"""Run frozen Windows dependency and GUI checks with a bounded timeout."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from modbus_explorer import __version__


def main():
    exe = (ROOT / "dist" / f"Modbus-Explorer-{__version__}.exe").resolve()
    with tempfile.TemporaryDirectory(prefix="Modbus Explorer Test ") as temp:
        for option in ("--self-test", "--smoke-test"):
            path = Path(temp) / (option[2:] + ".json")
            subprocess.run([str(exe), option, str(path)], check=True, timeout=90)
            result = json.loads(path.read_text(encoding="utf-8"))
            assert result["ok"] and result["version"] == __version__, result
            print(option, result)


if __name__ == "__main__":
    main()
