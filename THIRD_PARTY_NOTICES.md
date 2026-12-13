# Drittkomponenten

Die Quellcode-Anwendung verwendet Python mit Tkinter sowie pySerial. Die portable EXE enthält zusätzlich die von PyInstaller gebündelte Laufzeit und dessen Bootloader. Für die jeweiligen Komponenten gelten ihre eigenen Lizenzen:

| Komponente | Projekt / Lizenzinformationen |
| --- | --- |
| Python | https://docs.python.org/3/license.html |
| Tcl/Tk | https://www.tcl-lang.org/software/tcltk/license.html |
| pySerial 3.5 | https://github.com/pyserial/pyserial/blob/v3.5/LICENSE.txt |
| PyInstaller 6.16.0 | https://github.com/pyinstaller/pyinstaller/blob/v6.16.0/COPYING.txt |

Die PyInstaller-Lizenz enthält eine Ausnahme für die Verteilung mit dem Bootloader gebündelter Anwendungen. Build-Abhängigkeiten sind in `requirements-build.txt` festgehalten.
