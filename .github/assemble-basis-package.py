"""Assembles the URP-only "Lightbox Viewer" package from this package and the scenes of lightbox-viewer-urp.

Usage: assemble-basis-package.py <main package> <urp package> <output folder> <package name>
"""
import json
import re
import shutil
import sys
from pathlib import Path

main, urp, out = (Path(a) for a in sys.argv[1:4])
name = sys.argv[4]
SCENES = "LightboxScenes"


def guid_index(root):
    index = {}
    for meta in root.rglob("*.meta"):
        match = re.search(rb"^guid: (\w{32})", meta.read_bytes(), re.M)
        if match:
            index[match[1]] = meta.with_suffix("")
    return index


def references(path):
    found = set()
    for file in (path, Path(f"{path}.meta")):
        if file.is_file():
            data = file.read_bytes()
            if data.startswith((b"%YAML", b"fileFormatVersion")):
                found.update(re.findall(rb"guid: (\w{32})", data))
    return found


def copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


main_index, urp_index = guid_index(main), guid_index(urp)
clashes = set(main_index) & set(urp_index)
if clashes:
    sys.exit(f"The two packages share GUIDs: {clashes}")

# Everything in the main package that the URP package refers to, directly or indirectly.
everything = {**main_index, **urp_index}
pending = list(urp_index)
needed = set(pending)
while pending:
    for guid in references(everything[pending.pop()]):
        if guid in everything and guid not in needed:
            needed.add(guid)
            pending.append(guid)

if out.exists():
    sys.exit(f"{out} already exists")

# Main package, without its scene folder.
for file in main.rglob("*"):
    relative = file.relative_to(main)
    if file.is_file() and relative.parts[0] != SCENES:
        copy(file, out / relative)

# The scene folder assets that the URP scenes use, with their .meta files and those of their folders.
shared = [main_index[g] for g in needed if g in main_index]
shared = [p for p in shared if p.is_file() and p.relative_to(main).parts[0] == SCENES]
for asset in shared:
    relative = asset.relative_to(main)
    copy(asset, out / relative)
    for path in (relative, *relative.parents[:-1]):
        copy(main / f"{path}.meta", out / f"{path}.meta")

# URP scenes. The .meta of the scene folder itself comes from the main package.
for file in (urp / SCENES).rglob("*"):
    if file.is_file():
        destination = out / file.relative_to(urp)
        if destination.exists():
            sys.exit(f"Both packages provide {file.relative_to(urp)}")
        copy(file, destination)
copy(main / f"{SCENES}.meta", out / f"{SCENES}.meta")

# Package manifest.
manifest = json.loads((main / "package.json").read_text(encoding="utf-8"))
original_name = manifest["name"]
manifest["name"] = name
manifest["displayName"] = "Lightbox Viewer"
manifest["unity"] = json.loads((urp / "package.json").read_text(encoding="utf-8"))["unity"]
manifest.pop("legacyFolders", None)  # Those are the Built-in Render Pipeline folders of old installs.
(out / "package.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

# The scripts load the localization files by package path. The same name without "Packages/" is also the key
# of the phrases inside those files, which must stay as it is.
for script in out.rglob("*.cs"):
    data = script.read_bytes()
    renamed = data.replace(f'"Packages/{original_name}/'.encode(), f'"Packages/{name}/'.encode())
    if renamed != data:
        script.write_bytes(renamed)
        print(f"Changed the package path in {script.relative_to(out)}")

print(f"{len(shared)} shared scene assets kept")
