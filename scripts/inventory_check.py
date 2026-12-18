#!/usr/bin/env python3
"""Check a core release zip against the openFPGA Library inventory before submitting it.

  inventory_check.py RELEASE.zip                      compare against the live inventory API
  inventory_check.py RELEASE.zip --inventory PATH     use a local clone of openfpga-library/analogue-pocket instead
  inventory_check.py RELEASE.zip --roms DIR           also check each MRA md5 against the ROM files you booted (DIR)

A folder with the same layout as the zip (Cores/, Platforms/, Assets/) works in place of the zip.
See references/publishing-to-inventory.md for why each check exists.

Output: ERROR (the inventory would reject it or it would damage a shared record), WARN (likely wrong),
CHECK (needs a person's judgement, e.g. a platform that looks like an existing one), OK, and INFO.
Exit 1 if any ERROR. This complements, not replaces, `npx openfpga-validator@latest check RELEASE.zip`.
Standard library only.
"""
import argparse, difflib, hashlib, io, json, os, re, struct, sys, urllib.request, zipfile, zlib
import xml.etree.ElementTree as ET

API = "https://openfpga-library.github.io/analogue-pocket"
IMG_W, IMG_H = 521, 165
# Names that mean the same platform but share no letters; extend when a new pair turns up.
ALIASES = [
    {"playstation", "psx", "ps1", "psone"},
    {"genesis", "megadrive", "md"},
    {"pcengine", "turbografx", "turbografx16", "tg16", "pce"},
    {"mp3", "mp3player", "musicplayer", "audioplayer", "music"},
    {"famicom", "nes"},
    {"superfamicom", "snes", "sfc"},
    {"mortalkombat", "mk"},
    {"terminator2", "term2"},
    {"totalcarnage", "totcarn"},
]
STOP = {"the", "of", "and", "system", "player", "core", "inc", "ltd", "co"}

counts = {"ERROR": 0, "WARN": 0, "CHECK": 0}


def say(level, msg):
    if level in counts:
        counts[level] += 1
    print(f"{level:5} {msg}")


# ---------------------------------------------------------------- release access
class Release:
    def __init__(self, path):
        self.zip = None
        if os.path.isdir(path):
            self.root = path
            self.names = []
            for d, _, fs in os.walk(path):
                for f in fs:
                    self.names.append(os.path.relpath(os.path.join(d, f), path).replace(os.sep, "/"))
        else:
            self.zip = zipfile.ZipFile(path)
            self.names = [n for n in self.zip.namelist() if not n.endswith("/")]

    def read(self, name):
        if self.zip:
            return self.zip.read(name)
        with open(os.path.join(self.root, name), "rb") as f:
            return f.read()

    def has(self, name):
        return name in self.names

    def json(self, name):
        try:
            return json.loads(self.read(name).decode("utf-8-sig"))
        except Exception as e:  # noqa: BLE001
            say("ERROR", f"{name}: not valid JSON ({e})")
            return None


# ---------------------------------------------------------------- inventory access
class Inventory:
    def __init__(self, local):
        self.local = local
        self.platforms = {}  # id -> dict(category,name,manufacturer,year)
        self.cores = {}  # id -> latest platform_ids
        if local:
            pdir = os.path.join(local, "_data", "platforms")
            for f in os.listdir(pdir):
                if f.endswith(".yml"):
                    self.platforms[f[:-4]] = self._yml_platform(os.path.join(pdir, f))
            cdir = os.path.join(local, "_data", "cores")
            for f in os.listdir(cdir):
                if f.endswith(".yml"):
                    self.cores[f[:-4]] = self._yml_core_platforms(os.path.join(cdir, f))
        else:
            for p in self._get_json("/api/v3/platforms.json")["data"]:
                self.platforms[p["id"]] = p
            try:
                for c in self._get_json("/api/v3/cores.json")["data"]:
                    rel = c.get("releases") or []
                    self.cores[c["id"]] = rel[0]["core"]["metadata"]["platform_ids"] if rel else []
            except Exception as e:  # noqa: BLE001  (large file; only the "already listed" check needs it)
                say("INFO", f"could not load the core list ({e}); skipping the already-listed check")

    @staticmethod
    def _get(url, tries=3):
        req = urllib.request.Request(url, headers={"User-Agent": "inventory-check"})
        for i in range(tries):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return r.read()
            except Exception:  # noqa: BLE001
                if i == tries - 1:
                    raise

    def _get_json(self, path):
        return json.loads(self._get(API + path))

    @staticmethod
    def _yml_platform(path):
        out = {}
        for line in open(path, encoding="utf-8"):
            m = re.match(r"^(category|name|manufacturer|year):\s*(.*)$", line)
            if m:
                v = m.group(2).strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                    v = v[1:-1]
                out[m.group(1)] = int(v) if m.group(1) == "year" and v.isdigit() else v
        return out

    @staticmethod
    def _yml_core_platforms(path):
        ids, cur, grab = [], [], False
        for line in open(path, encoding="utf-8"):
            if re.match(r"^\s+platform_ids:\s*$", line):
                grab, cur = True, []
                continue
            if grab:
                m = re.match(r"^\s+- (.+)$", line)
                if m:
                    cur.append(m.group(1).strip().strip("'\""))
                    continue
                grab, ids = False, cur
        return ids  # last release in file = latest (releases are sorted by date)

    def image_png(self, pid):
        try:
            if self.local:
                p = os.path.join(self.local, "assets", "images", "platforms", f"{pid}.png")
                return open(p, "rb").read() if os.path.exists(p) else None
            return self._get(f"{API}/assets/images/platforms/{pid}.png")
        except Exception:  # noqa: BLE001
            return None


# ---------------------------------------------------------------- images
def bin_to_gray(data):
    """Reproduce the inventory's export_asset: int16 LE per pixel, inverted, 165x521 then rotated clockwise."""
    n = len(data) // 2
    vals = struct.unpack(f"<{n}h", data[: n * 2])
    src_w, src_h = IMG_H, IMG_W
    if n != src_w * src_h:
        return None
    src = [(255 - v) & 0xFF for v in vals]
    out = bytearray(IMG_W * IMG_H)
    for r in range(IMG_H):  # rotate_right: new(x=c, y=r) = old(x=r, y=src_h-1-c)
        for c in range(IMG_W):
            out[r * IMG_W + c] = src[(src_h - 1 - c) * src_w + r]
    return bytes(out)


def png_to_gray(png):
    """Minimal PNG decoder for 8-bit non-interlaced grayscale/RGB/GA/RGBA; returns (w, h, gray bytes) or None."""
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos, idat, w = 8, b"", None
    while pos < len(png):
        ln, typ = struct.unpack(">I4s", png[pos:pos + 8])
        body = png[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
            if depth != 8 or interlace or ctype not in (0, 2, 4, 6):
                return None
        elif typ == b"IDAT":
            idat += body
        pos += 12 + ln
    bpp = {0: 1, 2: 3, 4: 2, 6: 4}[ctype]
    raw, stride = zlib.decompress(idat), w * bpp
    prev, rows, i = bytearray(stride), [], 0
    for _ in range(h):
        f, line = raw[i], bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if f == 1:
                line[x] = (line[x] + a) & 0xFF
            elif f == 2:
                line[x] = (line[x] + b) & 0xFF
            elif f == 3:
                line[x] = (line[x] + (a + b) // 2) & 0xFF
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 0xFF
        rows.append(bytes(line[::bpp]))  # first channel is enough: the export writes gray as R=G=B
        prev = line
    return w, h, b"".join(rows)


# ---------------------------------------------------------------- similarity
def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def tokens(s):
    return {t for t in re.findall(r"[a-z0-9]+", (s or "").lower()) if t not in STOP}


def similar_platforms(pid, name, inv):
    hits = []
    keys = {norm(pid), norm(name)} - {""}
    alias_hit = [g for g in ALIASES if keys & g or any(k.startswith(a) or a in k for k in keys for a in g if len(a) >= 4)]
    for oid, p in inv.platforms.items():
        if oid == pid:
            continue
        okeys = {norm(oid), norm(p.get("name"))} - {""}
        why = None
        if keys & okeys:
            why = "same name/id after normalising"
        elif any(okeys & g for g in alias_hit):
            why = "known alias"
        else:
            ratio = max(difflib.SequenceMatcher(None, a, b).ratio() for a in keys for b in okeys)
            ta, tb = tokens(name), tokens(p.get("name"))
            jac = len(ta & tb) / len(ta | tb) if ta and tb else 0
            if ratio >= 0.8:
                why = f"spelling {ratio:.2f}"
            elif jac >= 0.5:
                why = "shared words"
        if why:
            hits.append((oid, p, why))
    return hits


# ---------------------------------------------------------------- checks
def check_layout(rel, label):
    tops = {n.split("/")[0] for n in rel.names}
    if "Cores" not in tops:
        nested = sorted({n.split("/")[0] for n in rel.names if "/Cores/" in "/" + n})
        say("ERROR", f"no Cores/ at the zip root{' (found under ' + ', '.join(nested) + '/: remove the wrapper folder)' if nested else ''}")
    if "Platforms" not in tops:
        say("ERROR", "no Platforms/ at the zip root")
    junk = [n for n in rel.names if "__MACOSX" in n or n.endswith(".DS_Store") or "/._" in "/" + n]
    if junk:
        say("WARN", f"{len(junk)} macOS junk file(s) in the zip (e.g. {junk[0]})")
    if label.endswith(".zip") and not re.match(r"^[^_]+\.[^_]+_[^_]+_\d{4}-\d{2}-\d{2}\.zip$", os.path.basename(label)):
        say("WARN", f"zip name {os.path.basename(label)} is not Author.Core_Version_YYYY-MM-DD.zip")


def typed(obj, path, typ, what):
    cur = obj
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            say("ERROR", f"{what}: missing {'.'.join(path)}")
            return None
        cur = cur[k]
    if typ and not isinstance(cur, typ) or (typ is int and isinstance(cur, bool)):
        say("ERROR", f"{what}: {'.'.join(path)} must be {typ.__name__}, got {type(cur).__name__} {cur!r}")
        return None
    return cur


def check_core(rel, folder, inv):
    cj = rel.json(f"Cores/{folder}/core.json")
    if cj is None:
        return []
    w = f"Cores/{folder}/core.json"
    md = ["core", "metadata"]
    author = typed(cj, md + ["author"], str, w)
    short = typed(cj, md + ["shortname"], str, w)
    for k in ("description", "version"):
        typed(cj, md + [k], str, w)
    url = typed(cj, md + ["url"], str, w)
    if url and not re.match(r"^https?://\S+$", url):
        say("ERROR", f"{w}: url {url!r} is not a valid URI")
    date = typed(cj, md + ["date_release"], str, w)
    if date and not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        say("ERROR", f"{w}: date_release {date!r} must be YYYY-MM-DD")
    pids = typed(cj, md + ["platform_ids"], list, w) or []
    fw = ["core", "framework"]
    typed(cj, fw + ["version_required"], str, w)
    for p in (["sleep_supported"], ["dock", "supported"], ["dock", "analog_output"], ["hardware", "link_port"]):
        typed(cj, fw + p, bool, w)
    cid = f"{author}.{short}" if author and short else None
    if cid and cid != folder:
        say("ERROR", f"folder Cores/{folder} must be named exactly {cid} (author.shortname from core.json)")
    dj = rel.json(f"Cores/{folder}/data.json")
    if dj is not None:
        slots = typed(dj, ["data", "data_slots"], list, f"Cores/{folder}/data.json") or []
        for i, s in enumerate(slots):
            for k, t in (("name", str), ("required", bool)):
                typed(s, [k], t, f"data.json slot {i}")
            if "parameters" not in s:
                say("ERROR", f"data.json slot {i}: missing parameters")
            elif isinstance(s["parameters"], str) and not s["parameters"].lower().startswith("0x"):
                say("WARN", f"data.json slot {i}: parameters {s['parameters']!r} is a string, which the inventory reads as hex; write 0x... or an integer")
    for f in ("info.txt", "icon.bin"):
        if not rel.has(f"Cores/{folder}/{f}"):
            say("WARN", f"Cores/{folder}/{f} missing ({'release description' if f == 'info.txt' else 'core icon'} in the inventory)")
    check_updaters(rel, folder)
    if cid in inv.cores:
        old = inv.cores[cid]
        if old and list(old) != list(pids):
            say("CHECK", f"{cid} is already listed with platform_ids {old}; this release uses {pids}. Intended? Users and updaters follow the platform id.")
        else:
            say("INFO", f"{cid} is already in the inventory (update, not a new core)")
    return pids


def check_updaters(rel, folder):
    p = f"Cores/{folder}/updaters.json"
    if not rel.has(p):
        say("INFO", f"no {p}: if AI tools helped build this core, add {{\"declare_ai\": [\"Claude\"]}} (name each tool used)")
        return
    u = rel.json(p)
    if u is None:
        return
    if "declare_ai" in u:
        d = u["declare_ai"]
        if not isinstance(d, list) or not all(isinstance(x, str) and x.strip() for x in d):
            say("ERROR", f"{p}: declare_ai must be a list of tool names (strings)")
        else:
            say("OK", f"{p}: declare_ai = {d}")
    else:
        say("INFO", f"{p}: no declare_ai: add it if AI tools helped build this core")
    if "license" in u and not (isinstance(u["license"], dict) and isinstance(u["license"].get("filename"), str)):
        say("ERROR", f"{p}: license must be {{\"filename\": \"...\"}}")
    for i, pv in enumerate(u.get("previous") or []):
        for k in ("shortname", "author", "platform_id"):
            if not isinstance(pv, dict) or not isinstance(pv.get(k), str):
                say("ERROR", f"{p}: previous[{i}] needs string {k}")


def check_platform(rel, pid, inv, categories):
    path = f"Platforms/{pid}.json"
    if not rel.has(path):
        if pid in inv.platforms:
            say("WARN", f"{path} missing; the inventory keeps its record, but users installing only this core get no platform info. Copy the existing one.")
        else:
            say("ERROR", f"{path} missing and {pid!r} has no inventory record (probably breaks the inventory's page generation)")
        return
    pj = rel.json(path)
    if pj is None:
        return
    for k, t in (("name", str), ("manufacturer", str), ("year", int)):
        typed(pj, ["platform", k], t, path)
    p = pj.get("platform", {}) if isinstance(pj, dict) else {}
    cat = p.get("category")
    if not cat:
        say("WARN", f"{path}: no category (the site groups platforms by it)")
    if not re.match(r"^[a-z0-9_]{1,15}$", pid) or pid.startswith("_"):
        say("ERROR", f"platform id {pid!r}: lowercase a-z0-9_, at most 15 chars, not starting with _")
    img = f"Platforms/_images/{pid}.bin"
    if pid in inv.platforms:
        old = inv.platforms[pid]
        diffs = [k for k in ("name", "manufacturer", "year", "category") if old.get(k) != p.get(k)]
        if diffs:
            for k in diffs:
                say("ERROR", f"{path}: {k} {p.get(k)!r} differs from the inventory's {old.get(k)!r}; your release would overwrite it for every core on {pid!r}. Copy the existing value.")
        else:
            say("OK", f"platform {pid!r} matches the inventory record")
        if rel.has(img):
            check_image(rel.read(img), inv.image_png(pid), pid)
        else:
            say("WARN", f"{img} missing; copy the existing one byte for byte from a listed core on {pid!r}")
    else:
        hits = similar_platforms(pid, p.get("name"), inv)
        if hits:
            for oid, o, why in hits:
                say("CHECK", f"new platform {pid!r} ({p.get('name')!r}) looks like existing {oid!r} ({o.get('name')!r}, {o.get('category')}) [{why}]. Reuse {oid!r} if it is the same platform.")
        else:
            say("INFO", f"platform {pid!r} is new and nothing similar was found")
        if cat and cat not in categories:
            close = difflib.get_close_matches(cat, list(categories), n=3, cutoff=0.5)
            say("WARN", f"category {cat!r} is new. Existing: {', '.join(f'{c} ({n})' for c, n in sorted(categories.items(), key=lambda x: -x[1]))}."
                + (f" Close: {', '.join(close)}." if close else "") + " Use an existing one unless nothing fits.")
        elif cat:
            bigger = [c for c in categories if c != cat and categories[c] > categories[cat] and (tokens(c) & tokens(cat))]
            if bigger:
                say("CHECK", f"category {cat!r} ({categories[cat]} platform(s)) has a more used near-duplicate: {', '.join(bigger)}")
        if not rel.has(img):
            say("WARN", f"{img} missing (platform image)")


def check_image(bin_data, png, pid):
    gray = bin_to_gray(bin_data)
    if gray is None:
        say("ERROR", f"Platforms/_images/{pid}.bin is {len(bin_data)} bytes, expected {IMG_W * IMG_H * 2} ({IMG_W}x{IMG_H}, 16-bit)")
        return
    if png is None:
        say("CHECK", f"could not fetch the inventory image for {pid!r}; make sure your .bin is copied from a listed core")
        return
    dec = png_to_gray(png)
    if dec is None:
        say("CHECK", f"could not decode the inventory image for {pid!r}; compare by hand")
    elif dec[:2] != (IMG_W, IMG_H) or dec[2] != gray:
        say("ERROR", f"Platforms/_images/{pid}.bin differs from the inventory's image; your release would replace it for every core on {pid!r}. Copy the existing .bin.")
    else:
        say("OK", f"platform image for {pid!r} matches the inventory")


def check_mras(rel, roms):
    inst = []
    for n in rel.names:
        if n.startswith("Assets/") and n.lower().endswith(".json"):
            try:
                j = json.loads(rel.read(n).decode("utf-8-sig"))
            except Exception:  # noqa: BLE001
                say("ERROR", f"{n}: not valid JSON")
                continue
            if isinstance(j, dict) and "instance" in j:
                inst.append((n, j))
    if not inst:
        return
    lower = {n.lower(): n for n in rel.names}
    missing = 0
    for n, j in inst:
        mra = n[:-5] + ".mra"
        if not rel.has(mra):
            alt = lower.get(mra.lower())
            if alt:
                say("ERROR", f"{n}: MRA name differs only in case ({alt}); use the same base name exactly")
            else:
                missing += 1
                say("ERROR", f"{n}: no MRA beside it ({os.path.basename(mra)})")
            continue
        check_mra(mra, rel.read(mra), j, roms)
    say("OK" if not missing else "INFO", f"{len(inst)} instance JSON(s), {len(inst) - missing} with an MRA beside them")


def check_mra(name, data, inst, roms):
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        say("ERROR", f"{name}: not well-formed XML ({e}); a builder cannot parse it")
        return
    if root.tag.lower() != "misterromdescription":
        say("ERROR", f"{name}: root element must be <misterromdescription>")
    for tag in ("name", "setname", "mameversion"):
        el = root.find(tag)
        if el is None or not (el.text or "").strip():
            say("ERROR", f"{name}: missing <{tag}>")
    md5s = []
    for rom in root.iter("rom"):
        parts = list(rom.iter("part"))
        if not parts:
            continue
        idx = rom.get("index", "?")
        md5 = (rom.get("md5") or "").lower()
        if not re.fullmatch(r"[0-9a-f]{32}", md5):
            say("ERROR", f"{name}: <rom index={idx}> needs md5 (32 hex digits of the assembled output, not 'none'), got {rom.get('md5')!r}")
        else:
            md5s.append(md5)
        z = rom.get("zip") or ""
        if not z:
            say("ERROR", f"{name}: <rom index={idx}> has no zip attribute (the merged parent set, e.g. zip=\"parent.zip\")")
        elif "|" in z:
            say("ERROR", f"{name}: <rom index={idx}> zip={z!r} lists several sets; use merged sets and name only the parent set's zip")
        for p in parts:
            pz = p.get("zip") or ""
            if "|" in pz:
                say("ERROR", f"{name}: <part zip={pz!r}> lists several sets; name one set (merged parent, or a BIOS/device set)")
            if p.get("name") and not re.fullmatch(r"[0-9a-fA-F]{8}", p.get("crc") or ""):
                say("ERROR", f"{name}: <part name={p.get('name')!r}> needs crc (8 hex digits, MAME CRC32)")
    if roms:
        files = [s.get("filename") for s in (inst.get("instance", {}).get("data_slots") or []) if isinstance(s, dict) and s.get("filename")]
        for f in files:
            fp = os.path.join(roms, f)
            if not os.path.exists(fp):
                say("INFO", f"{name}: {f} not in --roms dir, md5 not compared")
                continue
            got = hashlib.md5(open(fp, "rb").read()).hexdigest()
            if got in md5s:
                say("OK", f"{name}: md5 matches {f}")
            else:
                say("ERROR", f"{name}: {f} has md5 {got}, which no <rom md5> in the MRA matches")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("release", help="release zip (or a folder with the same layout)")
    ap.add_argument("--inventory", help="local clone of openfpga-library/analogue-pocket (default: live API)")
    ap.add_argument("--roms", help="folder with the ROM files you booted, to verify MRA md5 values")
    a = ap.parse_args()

    rel = Release(a.release)
    try:
        inv = Inventory(a.inventory)
    except Exception as e:  # noqa: BLE001
        sys.exit(f"could not load the inventory ({e}); pass --inventory PATH to a local clone")
    categories = {}
    for p in inv.platforms.values():
        if p.get("category"):
            categories[p["category"]] = categories.get(p["category"], 0) + 1
    print(f"inventory: {len(inv.platforms)} platforms, {len(inv.cores)} cores ({'local ' + a.inventory if a.inventory else 'live API'})")

    check_layout(rel, a.release)
    folders = sorted({n.split("/")[1] for n in rel.names if n.startswith("Cores/") and n.count("/") >= 2})
    pids = []
    for f in folders:
        pids += [p for p in check_core(rel, f, inv) if p not in pids]
    for pid in pids:
        check_platform(rel, pid, inv, categories)
    check_mras(rel, a.roms)

    print(f"\n{counts['ERROR']} error(s), {counts['WARN']} warning(s), {counts['CHECK']} item(s) to check by hand")
    print("Also run: npx openfpga-validator@latest check <zip>")
    sys.exit(1 if counts["ERROR"] else 0)


if __name__ == "__main__":
    main()
