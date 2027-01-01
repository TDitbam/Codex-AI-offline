# -*- mode: python ; coding: utf-8 -*-
# Based on TDitbam-Streamer-Suite/build_exe.spec. Run through build_release.ps1.
import os
import re

with open('codex_offline/__init__.py', encoding='utf-8') as source:
    version = re.search(r'__version__ = "(\d+\.\d+\.\d+)"', source.read()).group(1)
numbers = tuple(map(int, version.split('.'))) + (0,)
strings = {
    'CompanyName': 'Tditbam', 'LegalCopyright': 'Copyright (c) Tditbam', 'FileDescription': 'Codex AI Offline', 'FileVersion': version,
    'InternalName': 'CodexAIOffline', 'OriginalFilename': 'CodexAIOffline.exe',
    'ProductName': 'Codex AI Offline', 'ProductVersion': version,
}
version_file = os.path.join(workpath, 'version_info.txt')
os.makedirs(workpath, exist_ok=True)
with open(version_file, 'w', encoding='utf-8') as target:
    target.write(
        'VSVersionInfo(ffi=FixedFileInfo(filevers=%r, prodvers=%r, mask=0x3f, flags=0, OS=0x40004, fileType=1, '
        "subtype=0, date=(0, 0)), kids=[StringFileInfo([StringTable('040904B0', [%s])]), "
        "VarFileInfo([VarStruct('Translation', [1033, 1200])])])"
        % (numbers, numbers, ', '.join('StringStruct(%r, %r)' % item for item in strings.items())))

# Only Core/Gui/Widgets (icon beside the clock)/Network/Qml/Quick/QuickControls2 (Basic), Layouts and Dialogs are used.
excludes = ['tkinter', 'PIL', 'unittest', 'pydoc'] + ['PySide6.' + name for name in (
    'Qt3DAnimation', 'Qt3DCore', 'Qt3DExtras', 'Qt3DInput', 'Qt3DLogic', 'Qt3DRender', 'QtAxContainer',
    'QtBluetooth', 'QtCharts', 'QtConcurrent', 'QtDBus', 'QtDataVisualization', 'QtDesigner', 'QtGraphs',
    'QtGraphsWidgets', 'QtHelp', 'QtHttpServer', 'QtLocation', 'QtMultimedia', 'QtMultimediaWidgets',
    'QtNetworkAuth', 'QtNfc', 'QtOpenGLWidgets', 'QtPdf', 'QtPdfWidgets', 'QtPositioning', 'QtPrintSupport',
    'QtQuick3D', 'QtQuickTest', 'QtQuickWidgets', 'QtRemoteObjects', 'QtScxml', 'QtSensors', 'QtSerialBus',
    'QtSerialPort', 'QtSpatialAudio', 'QtSql', 'QtStateMachine', 'QtSvg', 'QtSvgWidgets', 'QtTest',
    'QtTextToSpeech', 'QtUiTools', 'QtWebChannel', 'QtWebEngineCore', 'QtWebEngineQuick',
    'QtWebEngineWidgets', 'QtWebSockets', 'QtWebView', 'QtXml')]
unused_qt = (
    'qt3d', 'qt63d', 'quick3d', 'webengine', 'webview', 'webchannel', 'websockets', 'charts', 'datavisualization',
    'graphs', 'location', 'positioning', 'multimedia', 'spatialaudio', 'sensors', 'scxml', 'statemachine',
    'remoteobjects', 'virtualkeyboard', 'texttospeech', 'qt5compat', 'pdf', 'quicktest', 'qt6test', 'qttest',
    'designer', 'help', 'httpserver', 'bluetooth', 'nfc', 'serialbus', 'serialport', 'sql', 'quicktimeline',
    'quickparticles', 'particles', 'labs', 'avcodec', 'avformat', 'avutil', 'swresample', 'swscale',
    'opengl32sw', 'qmlcompiler', 'shadertools', 'quickvectorimage', 'quickeffects',
    'controls2material', 'controls2universal', 'controls2imagine', 'controls2fusion', 'controls2fluentwinui3',
    'controls/material', 'controls/universal', 'controls/imagine', 'controls/fusion', 'controls/fluentwinui3',
    'controls/ios', 'controls/macos', 'qtquick/scene3d', 'qtquick/scene2d', 'qtquick/timeline',
    'qtquick/effects', 'qtquick/vectorimage', 'qtquick/nativestyle',
)


def keep(entry):
    dest = entry[0].replace('\\', '/').lower()
    return 'pyside6' not in dest or not any(part in dest for part in unused_qt)


a = Analysis(
    ['main.py'],
    datas=[('codex_offline/web', 'codex_offline/web'), ('codex_offline/voice', 'codex_offline/voice'), ('codex_offline/ui/qml', 'codex_offline/ui/qml'), ('codex_offline/ui/icon.ico', 'codex_offline/ui'),
           ('licenses', 'licenses')],
    hiddenimports=['PySide6.QtQuick', 'PySide6.QtQuickControls2', 'PySide6.QtNetwork'],
    excludes=excludes,
)
a.binaries = [entry for entry in a.binaries if keep(entry)]
a.datas = [entry for entry in a.datas if keep(entry)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='CodexAIOffline', console=False, upx=False,
          version=version_file, icon='codex_offline/ui/icon.ico', contents_directory='parts')
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name='CodexAIOffline')
