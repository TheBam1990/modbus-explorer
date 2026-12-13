# Modbus Explorer

Portables Windows-Programm zum Suchen, Lesen und gezielten Schreiben von Modbus-Geräten. Unterstützt **Modbus TCP**, **Modbus RTU** über einen COM-Port und **RTU über TCP** für transparente Gateways.

[![Tests und Windows-Build](https://github.com/TheBam1990/modbus-explorer/actions/workflows/check.yml/badge.svg)](https://github.com/TheBam1990/modbus-explorer/actions/workflows/check.yml)

## Download und Start

**[Aktuelle Windows-Version herunterladen](https://github.com/TheBam1990/modbus-explorer/releases/latest)**

`Modbus-Explorer-1.0.2-Windows-Portable.zip` herunterladen, entpacken und `Modbus-Explorer-1.0.2.exe` starten. Das Programm benötigt weder Installation noch ein separat installiertes Python. Für einen USB-RS485-Adapter kann ein passender Windows-Treiber erforderlich sein.

Die fertige Anwendung ist für **Windows 10/11, 64 Bit** vorgesehen. Die EXE ist nicht digital signiert.

## Screenshot

![Modbus Explorer mit kompakter Registeransicht und mehreren Datentypen](docs/screenshot.png)

*Lokale Demo-Daten; der Screenshot zeigt keine Abfrage eines realen Geräts.*

## Funktionen

- TCP-Netzwerksuche mit Unterscheidung zwischen offenem TCP-Port und bestätigter Modbus-Antwort.
- Slave-/Unit-ID-Suche, bei RTU optional über mehrere Baudraten und Paritäten.
- Lesbare Registerbereiche finden; Registerlücken durch kleinere Abfragen eingrenzen.
- Holding Registers, Input Registers, Coils und Discrete Inputs lesen; zyklische Beobachtung möglich.
- UInt16/Int16, UInt32/Int32, Float32/64, UInt64/Int64, Hex und ASCII parallel anzeigen.
- Bytefolge und Wortreihenfolge einstellen; ausgewählte Werte mit Faktor und Offset darstellen.
- Einzelne und mehrere Register oder Coils gezielt schreiben, mit Bestätigung und optionalem Rücklesevergleich.
- Prozentfortschritt und Abbrechen bei Suchen; bisherige Treffer bleiben nach Abbruch erhalten.
- Verbindungsprofile als JSON, Ergebnisse als CSV und Telegrammdiagnose mit TX/RX-Bytes.
- Kompaktes Layout: nur passende Verbindungsfelder sichtbar, weitere Anzeigeoptionen aufklappbar.

Suchen senden ausschließlich Leseanfragen. Schreibzugriffe erfordern eine Freigabe und einen Bestätigungsdialog; sie werden bei ausbleibender Quittierung nicht automatisch wiederholt.

## Kurzanleitung

1. Transport wählen und IP/Port bzw. COM-Port und serielle Parameter eintragen.
2. Bekannte Slave-ID verwenden oder mit **Slave-IDs suchen** ermitteln.
3. Unter **Lesen & Beobachten** den Bereich, die Startadresse und die Anzahl auswählen.
4. Unbekannte lesbare Adressen mit **Register suchen** eingrenzen.
5. Unter **Anzeigeoptionen** bei Bedarf Byte-/Wortfolge und Skalierung einstellen.

**Adressierung beachten:** `40001` in Referenzschreibweise entspricht der tatsächlich übertragenen Holding-Register-Adresse `0`. Im Programm sind 0-basierte, 1-basierte und Referenzadressierung ausdrücklich auswählbar.

Die Registersuche kann keine allgemeine Bedeutung, Einheit oder Schreibbarkeit ermitteln. Dafür ist die Dokumentation des jeweiligen Geräts erforderlich. Gültige Modbus-Exceptions zählen bei der ID-Suche als Antwort; Gateway-Fehler 10/11 bestätigen keinen erreichbaren Slave. Manche TCP-Geräte ignorieren Unit-IDs.

Die Prozentanzeige bezieht sich bei Suchen auf geprüfte IDs, Registeradressen oder IP-Adressen. Einzelabfragen und endloses zyklisches Lesen zeigen eine Aktivitätsanimation. Abbrechen beendet nach den noch laufenden Anfragen.

**[Ausführliche deutsche PDF-Anleitung](docs/Anleitung-Modbus-Explorer.pdf)** · [Textfassung](docs/ANLEITUNG.txt)

## Aus dem Quellcode starten

Python 3.12 mit Tkinter verwenden:

```sh
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux:   source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Die Oberfläche verwendet Tkinter. Auf Linux muss gegebenenfalls das Tkinter-Paket der Distribution ergänzt werden. Die portable Windows-EXE bringt ihre Laufzeit mit.

Lokale Demo ohne Gerät:

```sh
python app.py --demo
```

## Windows-EXE selbst bauen

Unter Windows Python 3.12 x64 installieren und `build-windows.bat` starten. Der Build benötigt Internet für die Abhängigkeiten. Die EXE entsteht unter `dist/`.

Alternativ:

```sh
python -m pip install -r requirements-build.txt
python -m PyInstaller --clean --noconfirm Modbus-Explorer.spec
python tools/package_windows.py
```

Der GitHub-Workflow führt ebenfalls einen Windows-Build mit Startprüfung aus und stellt das portable ZIP als Workflow-Artefakt bereit. Releases werden getrennt veröffentlicht.

## Tests

```sh
python -m unittest discover -s tests -v
```

Unter Linux mit virtuellem Bildschirm zusätzlich die Oberfläche prüfen:

```sh
xvfb-run -a python -m unittest discover -s tests -v
```

23 automatisierte Tests decken unter anderem TCP-Lese-/Schreibzugriffe, Registerlücken, Slave-Suche, CRC-Prüfung, ausbleibende Schreibquittierungen, Rücklesen, Profile und die Oberfläche ab. Serielle RTU-Tests verwenden unter Linux eine Pseudo-Terminal-Verbindung; auf anderen Plattformen werden diese Tests übersprungen. GUI-Tests benötigen einen Bildschirm und werden ohne `DISPLAY` übersprungen.

Die lokalen Prüfungen verwendeten simulierte Geräte. Echte USB-RS485-Hardware ist dadurch nicht geprüft. Weitere Details: [Prüfbericht](docs/TESTBERICHT.txt).

## Projektstruktur

- `app.py`: Oberfläche und Bedienung
- `modbus_explorer/`: Protokoll, Transport, Suche und Hintergrundverarbeitung
- `tests/`: simulierte Geräte und automatisierte Prüfungen
- `docs/`: Anleitung, Prüfbericht und Screenshot
- `tools/`: portable Veröffentlichungspakete und Windows-Startprüfung
- `Modbus-Explorer.spec`: PyInstaller-Konfiguration

Abhängigkeiten und zugehörige Lizenzhinweise: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
