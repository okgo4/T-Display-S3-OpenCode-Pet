"""Index upstream videos, GIF previews and the upstream configuration. No external code is run."""

import ast
import json
import re
import shutil
import struct
import sys
from pathlib import Path

repo = Path(sys.argv[1])
root = repo / "dsh-pet/assets"
out = Path("assets/preview")
out.mkdir(parents=True, exist_ok=True)
webm = Path("assets/webm")
webm.mkdir(parents=True, exist_ok=True)
tree = ast.parse((repo / "scripts/encode_preview_gifs.py").read_text(encoding="utf8"))
names = next(
    ast.literal_eval(n.value)
    for n in tree.body
    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "PINYIN"
)
raw = (root / "config.jsonc").read_text(encoding="utf8")
config = json.loads(re.sub(r"//[^\n]*", "", "{" + raw[raw.index('"animations": {') :]))
a = config["animations"]
order = a["idle"] + a["events"]["workStatus"]
order += [n for n in names if n not in order]


def info(b):
    assert b[:3] == b"GIF"
    w, h, p = struct.unpack_from("<HHB", b, 6)
    i = 13 + (3 * (2 << (p & 7)) if p & 128 else 0)
    left, top, right, bottom = w, h, 0, 0
    frames = duration = 0
    while b[i] != 59:
        if b[i] == 33:
            if b[i + 1] == 249:
                assert (b[i + 3] >> 2) & 7 == 2
                duration += int.from_bytes(b[i + 4 : i + 6], "little") * 10
            i += 2
        else:
            assert b[i] == 44
            x, y, cw, ch, p = struct.unpack_from("<HHHHB", b, i + 1)
            left, top, right, bottom = (
                min(left, x),
                min(top, y),
                max(right, x + cw),
                max(bottom, y + ch),
            )
            i += 11 + (3 * (2 << (p & 7)) if p & 128 else 0)
            frames += 1
        while b[i]:
            i += 1 + b[i]
        i += 1
    return left, top, right, bottom, frames, duration


entries = []
for index, name in enumerate(order):
    file = names[name] + ".gif"
    data = (root / "preview" / file).read_bytes()
    x, y, r, b, n, ms = info(data)
    # Suppress caption-dominated scenes and panoramic clips only in automatic mode.
    automatic = name not in ("是啊，吃什么", "深度思考碎碎念", "吃Token") and (
        (r - x) / (b - y) <= 1.21 or name == "原地左转奔跑"
    )
    entries.append(
        {
            "name": name,
            "file": file,
            "frames": n,
            "ms": ms,
            "bounds": [x, y, r, b],
            "automatic": automatic,
        }
    )
    shutil.copyfile(root / "webm" / (name + ".webm"), webm / (name + ".webm"))
    if index < len(a["idle"]) + len(a["events"]["workStatus"]):
        shutil.copyfile(root / "preview" / file, out / file)
assert {p.name for p in (root / "preview").glob("*.gif")} == {e["file"] for e in entries}
config["files"] = entries
Path("assets/catalog.json").write_text(
    json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
)
shutil.copyfile(repo / "LICENSE", "assets/LICENSE-dsh-pet.txt")
print(
    len(entries),
    sum(e["frames"] for e in entries),
    sum(len(cat["actions"]) for cat in a["categories"]),
)
print("missing", [s for cat in a["categories"] for s in cat["actions"] if s not in names])
