# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

block_cipher = None

# Project root = directory of this spec (reliable even if cwd differs)
project_root = os.path.dirname(os.path.abspath(SPEC))

# Define data files to include
# Format: (source_path, destination_dir_relative_to_exe)
added_files = [
    (os.path.join(project_root, 'core'), 'core'),
    (os.path.join(project_root, 'skills'), 'skills'),
    (os.path.join(project_root, 'ui'), 'ui'),
    (os.path.join(project_root, 'utils'), 'utils'),
    (os.path.join(project_root, 'integrations'), 'integrations'),
    (os.path.join(project_root, '.env.example'), '.'),
]

for _name in ('face_landmarker.task', 'hand_landmarker.task'):
    _p = os.path.join(project_root, _name)
    if os.path.isfile(_p):
        added_files.append((_p, '.'))
    else:
        print(f"[INFO] Optional model not found (skipped): {_name}")

_env_path = os.path.join(project_root, '.env')
if os.path.isfile(_env_path):
    added_files.append((_env_path, '.'))

# Add CustomTkinter data (theme files, icons)
added_files += collect_data_files('customtkinter')

# Add tkintermapview data
added_files += collect_data_files('tkintermapview')

# Find neonize DLL and proto path (avoid pkg_resources; removed in newer setuptools)
try:
    import neonize
    neonize_dir = os.path.dirname(neonize.__file__)
    added_files.append((neonize_dir, 'neonize'))
    print(f"[INFO] Bundling neonize from: {neonize_dir}")
except Exception as e:
    print(f"[WARNING] neonize bundling error: {e}")

# Collect all submodules for complex packages
hidden_imports = [
    'playwright', 
    'mediapipe', 
    'cv2', 
    'pyaudio', 
    'sounddevice', 
    'PIL', 
    'mss', 
    'pyautogui', 
    'customtkinter', 
    'async_tkinter_loop',
    'fastapi',
    'uvicorn',
    'socketio',
    'engineio',
    'websockets',
    'cryptography',
    'tkintermapview',
    'dotenv',
    'psutil',
    'httpx',
    'bs4',
    'tavily',
    'firecrawl',
    'openai',
    'rich',
    'numpy',
    'pandas',
    'openpyxl',
    'docx',
    'pypdf',
    'fpdf',
    'matplotlib',
    'google',
    'googleapiclient',
    'google_auth_oauthlib',
    'google.auth',
    'google.oauth2',
    'pvporcupine',
    'pydantic',
    'segno',
    'telegram',
    'discord',
    'edge_tts',
    'pyperclip',
    'slack_sdk',
    'notion_client',
    'spotipy',
    'github',
    'pynacl',
    'zeroconf',
    'kasa',
]

# Add neonize hidden imports if available
try:
    import neonize
    hidden_imports += collect_submodules('neonize')
    # Many neonize internal protos are imported as top-level modules
    hidden_imports += [
        'waAICommon', 'waAICommonDeprecated', 'waAdv', 'waCompanionReg',
        'waMmsRetry', 'waCommon', 'waStatusAttributions', 'waE2E',
        'waMediaTransport', 'waSignal', 'waSync', 'waVcard',
        'waConsumerStatus', 'waMsgLayer', 'waInteractive', 'waBiz',
        'waCompanionProp', 'waDeviceCapabilities'
    ]
except ImportError:
    pass

# duckduckgo-search / ddgs: code imports "ddgs"; older pip package is "duckduckgo_search"
extra_binaries = []
for _pkg in ("ddgs", "duckduckgo_search"):
    try:
        _d, _b, _h = collect_all(_pkg)
        added_files += _d
        extra_binaries += _b
        hidden_imports += _h
        print(f"[INFO] PyInstaller: collect_all('{_pkg}')")
    except Exception as e:
        print(f"[WARNING] collect_all('{_pkg}') failed: {e}")

hidden_imports += ["ddgs", "duckduckgo_search"]

a = Analysis(
    [os.path.join(project_root, 'main.py')],
    pathex=[project_root],
    binaries=extra_binaries,
    datas=added_files,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='JARVIS',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # Set to False to run as a background/GUI app
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None, # You can add an .ico file here later
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='JARVIS',
)
