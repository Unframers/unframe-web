# PyInstaller spec for the STRATA engine (onedir). Build: scripts/build-engine.sh
# Onedir, not onefile: onefile unpacks ~200 MB to a temp dir on every launch (2-5 s)
# and complicates code signing on macOS.
import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None
hidden = (
    collect_submodules("librosa")          # librosa uses lazy_loader: submodules are not visible to static analysis
    + collect_submodules("uvicorn")
    + ["strata_engine.analysis.pipeline", "strata_engine.jobs", "soxr"]
)
datas = collect_data_files("librosa") + [("../strata_engine/migrations/*.sql", "strata_engine/migrations")]
binaries = []
ffmpeg = os.environ.get("STRATA_BUNDLE_FFMPEG")  # path to an LGPL-only ffmpeg build
if ffmpeg:
    binaries.append((ffmpeg, "bin"))

a = Analysis(
    ["entry.py"],
    pathex=[".."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "pyloudnorm"],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="strata-engine", console=True,
          codesign_identity=os.environ.get("APPLE_SIGNING_IDENTITY"),
          entitlements_file=os.environ.get("STRATA_ENTITLEMENTS"))
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name="strata-engine")
