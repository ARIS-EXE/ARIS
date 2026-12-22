"""Collect local dependency evidence, not a final redistribution license bundle.
Run from the ARIS project root after rebuilding. No downloads or DB access.
"""
from contextlib import redirect_stdout
from importlib.metadata import distributions
from pathlib import Path
import io
import sqlite3
import ssl
import subprocess
import sys
import zipfile


def is_notice(path):
    parts = [p.lower() for p in path.parts]
    return (
        "licenses" in parts
        or "sbom" in parts
        or path.name.lower().startswith((
            "license", "licence", "copying", "copyright", "notice",
            "lgpl", "gpl", "agpl", "bsd-", "mit.", "apache-",
        ))
        or path.name.lower().endswith((".spdx.json", ".cdx.json", ".spdx"))
    )


def main():
    root = Path.cwd()
    build = root / "dist" / "RC_Inventory"
    exe = build / "ARIS.exe"
    if not (root / "RC_Inventory.spec").is_file() or not exe.is_file():
        raise SystemExit("Run from the ARIS project directory after building ARIS.exe.")

    report = io.StringIO()
    with redirect_stdout(report):
        print("Python:", sys.version)
        print("SQLite:", sqlite3.sqlite_version)
        print("Python OpenSSL:", ssl.OPENSSL_VERSION)
        from PySide6.QtCore import qVersion
        import pyqtgraph as pg
        import numpy as np
        from cryptography.hazmat.backends.openssl.backend import backend
        print("Qt:", qVersion())
        print("Qt binding:", pg.Qt.QT_LIB)
        print("Cryptography OpenSSL:", backend.openssl_version_text())
        print("NumPy build configuration:")
        np.show_config()

    output = root.parent / "ARIS_1.3.0_dependencies_audit.zip"
    missing = []
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("runtime_versions.txt", report.getvalue())
        inventory = sorted(p.relative_to(build).as_posix()
                           for p in build.rglob("*") if p.is_file())
        z.writestr("build_files.txt", "\n".join(inventory) + "\n")
        lines = []
        for dist in sorted(distributions(), key=lambda d: d.metadata["Name"].lower()):
            name = dist.metadata["Name"]
            version = dist.version
            lines.append(f"\n{name}=={version}")
            for key in ("License-Expression", "License", "License-File"):
                for value in dist.metadata.get_all(key) or []:
                    lines.append(f"{key}: {value}")
            count = 0
            for entry in dist.files or []:
                rel = Path(str(entry))
                if rel.is_absolute() or ".." in rel.parts or not is_notice(rel):
                    continue
                src = Path(dist.locate_file(entry))
                if src.is_file():
                    z.write(src, f"package_notices/{name}-{version}/{rel.as_posix()}")
                    count += 1
            lines.append(f"Collected notice/SBOM files: {count}")
            if not count:
                missing.append(name)
        z.writestr("package_metadata.txt", "\n".join(lines) + "\n")
        for name in ("LICENSE.txt", "LICENSE", "LICENSE.rst"):
            path = Path(sys.base_prefix) / name
            if path.is_file():
                z.write(path, f"python_notices/{name}")
        if not any(n.startswith("python_notices/") for n in z.namelist()):
            missing.append("Python interpreter license (not found in base_prefix)")
        # Embedded module names: inspect the archive without running ARIS.exe.
        result = subprocess.run(
            [sys.executable, "-m", "PyInstaller.utils.cliutils.archive_viewer",
             "-r", "-b", str(exe)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        z.writestr("embedded_modules.txt", result.stdout)
        if result.returncode:
            missing.append("Embedded module listing failed; see archive_viewer_errors.txt")
            z.writestr("archive_viewer_errors.txt", result.stderr)
        z.writestr("collection_notes.txt", "\n".join([
            "Evidence from installed packages; NOT the final redistribution bundle.",
            "Installed packages may not be distributed with ARIS.",
            "Additional native and statically linked components require review.",
            "Missing local notices or inspection results:", *missing,
        ]) + "\n")
    print("Audit archive:", output)
    print("Build files:", len(inventory))
    print("Potential GPL-only chart modules:")
    matches = [p for p in inventory if "qtcharts" in p.lower() or "qtdatavisualization" in p.lower()]
    print("\n".join(matches) if matches else "None by filename (not a complete license audit)")
    print("Missing local notices:", ", ".join(missing) or "None detected")


if __name__ == "__main__":
    main()
