# -*- mode: python ; coding: utf-8 -*-
a = Analysis(['app.py'], pathex=[], binaries=[], datas=[], hiddenimports=['serial.tools.list_ports_windows'], hookspath=[], runtime_hooks=[], excludes=[], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name='Modbus-Explorer-1.0.2', debug=False, bootloader_ignore_signals=False, strip=False, upx=False, console=False, disable_windowed_traceback=False, argv_emulation=False, target_arch=None, codesign_identity=None, entitlements_file=None, uac_admin=False, version='windows-version-info.txt')
