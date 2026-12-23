"""Recalculate a workbook in LibreOffice (headless) so formula results can be read back."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

PROFILE_XCU = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>"""


def soffice() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def recalculate(path: Path) -> Path:
    """Return a recalculated copy of `path` (always recalculating on load)."""
    exe = soffice()
    if not exe:
        raise RuntimeError("LibreOffice not found")
    tmp = Path(tempfile.mkdtemp())
    profile = tmp / "profile" / "user"
    profile.mkdir(parents=True)
    (profile / "registrymodifications.xcu").write_text(PROFILE_XCU)
    out = tmp / "out"
    subprocess.run([exe, f"-env:UserInstallation=file://{tmp / 'profile'}", "--headless", "--calc",
                    "--convert-to", "xlsx", "--outdir", str(out), str(path)],
                   check=True, capture_output=True, timeout=180)
    return out / Path(path).name
