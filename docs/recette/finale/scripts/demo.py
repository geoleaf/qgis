# SPDX-License-Identifier: GPL-2.0-or-later
"""The whole demonstration project: checked, zipped, written, previewed, and what it must not hold."""

import zipfile

project = QgsProject()
project.read(str(DEMO))
project.setFileName(str(BASE / "demo_recette.qgz"))
dock = window(project, "demo")
count = tick_all(dock)
for title in ("Projet", "Couches", "Carte", "Modules", "Validation"):
    page = tab(dock, title)
    if title == "Validation":
        page.check()
        pump(20, lambda: not dock.studio.is_busy())
        pump(1)
    shot(dock, f"demo_{title.lower()}")
place = BASE / "sorties" / "demo"
text = export(dock, place, agree=lambda *a: True)
shot(dock, "demo_export")
path = next(p for p in place.iterdir() if p.is_dir())
out = dock.export_tab
out.form.setCurrentIndex(1)
zips = BASE / "sorties" / "demo_zip"
zips.mkdir(exist_ok=True)
out.folder.setFilePath(str(zips))
out.button.click()
pump(140, lambda: out.button.isEnabled())
with zipfile.ZipFile(next(zips.glob("*.zip"))) as archive:
    inside = {
        n.split("/", 1)[-1]: hashlib.sha256(archive.read(n)).hexdigest() for n in archive.namelist()
    }
folder = digest(path)
body = b"".join(p.read_bytes() for p in path.rglob("*") if p.is_file())
words = [
    w
    for w in (
        "Users",
        "mattp",
        "AppData",
        "gl_recette",
        ":\\\\",
        "file://",
        "CLE-FACTICE",
        "apikey=",
        "password",
    )
    if w.encode() in body
]
say(
    "Démo",
    couches=count,
    rapport=text,
    zip_identique=inside == folder,
    traces=words,
    fichiers=len(folder),
    octets=len(body),
    extensions=sorted({Path(n).suffix for n in folder}),
)

# Preview: agreed, opened, followed, then closed
opened, asked = [], []
dock.agrees = lambda q: bool(asked.append(q)) or True
dock.preview.browse = lambda url: opened.append(
    str(url if isinstance(url, str) else url.toString())
)
dock.show_preview()
pump(120, lambda: bool(opened) or bool(dock.preview.problems))
shot(dock, "demo_apercu")
url = opened[0] if opened else ""
print("aperçu", url, asked)
builtins_keep = (project, dock)
