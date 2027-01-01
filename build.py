#!/usr/bin/env python3
"""LongGecko showcase generator (single source of truth: data/geckos.json).

Usage:  python3 build.py [--sync-status E2026.csv]
Public homepage and g/ pages include only E 2026 geckos with a video that are available, reserved or sold.
Reserved means a customer pre-order and is public. Not-for-sale breeding keepers are private.
Set private_not_for_sale: true in geckos.json to keep a gecko not for sale and private
regardless of sheet sync. picker-lg/ keeps all geckos.
Optional CSV exported from E 2026 updates statuses by the headers 个体编号 and 交易状态.
geckos.json status may be available, sold, reserved, or the sheet value 已收订金（预留）;
every build normalizes 已收订金（预留） to reserved.
Generates the public index.html, data/geckos.js, robots.txt, the internal picker-lg/ and g/<ID>/index.html and g/<id>/index.html (lowercase redirect)
for every gecko in data/geckos.json. Never writes prices or customer info.
"""  
import html, json, os, re, sys; from pathlib import Path
from urllib.parse import quote

ROOT = os.path.dirname(os.path.abspath(__file__))
BASE = "https://jianglong1997-source.github.io/longgecko-showcase"
VERSION = "202701012210"
ASSET_VERSION = "202701012210"
WA_PHONE = "60135525212"
LOGO_OG = BASE + "/assets/logo.png"

def esc(s):
    return html.escape(str(s), quote=True)

def clean_het(s):
    # Never show "100%" before Het; keep partial percentages (50%, 60%, 66% ...).
    return re.sub(r"\b100\s*%\s*(?=het)", "", str(s), flags=re.I)

def normalize_status(value):
    v = str(value or "").strip()
    low = v.lower()
    compact = re.sub(r"\s+", "", v).replace("(", "（").replace(")", "）")
    if low in ("sold", "已售") or compact.startswith("已售（"):
        return "sold"
    if low == "reserved" or compact in (
        "已收订金（预留）", "已收訂金（預留）", "已收订金", "已收訂金",
        "已预留", "已預留", "预留", "預留", "保留", "已保留"
    ):
        return "reserved"
    if low in ("not_for_sale", "not for sale") or compact in ("不卖品", "不賣品"):
        return "not_for_sale"
    if low in ("available", "可售", "在售"):
        return "available"
    return v

def locked(g):
    return bool(g.get("private_not_for_sale", False)) or bool(g.get("private_reserved", False))

def is_nfs(g):
    return bool(g.get("private_not_for_sale", False)) or (
        not g.get("private_reserved", False) and normalize_status(g.get("status", "")) == "not_for_sale")

def is_sold(g):
    if locked(g):
        return False
    return normalize_status(g.get("status", "")) == "sold"

def is_reserved(g):
    if g.get("private_not_for_sale", False):
        return False
    if g.get("private_reserved", False):
        return True
    return normalize_status(g.get("status", "")) == "reserved"

def has_video(g):
    return bool(str(g.get("video") or "").strip())

def is_public(g):
    return (has_video(g) and not locked(g) and not is_nfs(g)
            and normalize_status(g.get("status", "")) in ("available", "reserved", "sold"))

def media_path(value):
    rel = str(value)
    while rel.startswith("../"):
        rel = rel[3:]
    if not rel or os.path.isabs(rel) or ".." in Path(rel).parts:
        sys.exit(f"Bad media path: {value!r}")
    return rel

def arrange_media(data):
    # Keep media for non-public reserved geckos out of the public videos/ directory.
    import shutil
    for g in data:
        public = is_public(g)
        target_dir = "videos" if public else os.path.join("picker-lg", "videos")
        for key, suffix in (("video", ".mp4"), ("poster", "-poster.jpg")):
            value = g.get(key)
            candidates = []
            if value:
                candidates.append(media_path(value))
            for extra in (os.path.join("videos", g["id"] + suffix),
                          os.path.join("picker-lg", "videos", g["id"] + suffix)):
                if extra not in candidates and os.path.isfile(os.path.join(ROOT, extra)):
                    candidates.append(extra)
            existing = [c for c in candidates if os.path.isfile(os.path.join(ROOT, c))]
            if not existing:
                continue
            if not value and not (os.path.isfile(os.path.join(ROOT, "videos", g["id"] + ".mp4"))
                                  or os.path.isfile(os.path.join(ROOT, "picker-lg", "videos", g["id"] + ".mp4"))):
                continue
            source = existing[0]
            if public and not value:
                # Newly uploaded media without a data entry is attached by main().
                continue
            if not public and not value:
                continue
            filename = os.path.basename(media_path(value))
            target = os.path.join(target_dir, filename)
            os.makedirs(os.path.join(ROOT, target_dir), exist_ok=True)
            dst = os.path.join(ROOT, target)
            if not os.path.exists(dst):
                shutil.move(os.path.join(ROOT, source), dst)
            else:
                import filecmp
                if not filecmp.cmp(os.path.join(ROOT, source), dst, shallow=False):
                    sys.exit(f"Conflicting media files for {g['id']}: {source} and {target}")
            import filecmp
            for c in existing:
                cp = os.path.join(ROOT, c)
                if os.path.abspath(cp) != os.path.abspath(dst) and os.path.exists(cp):
                    if filecmp.cmp(cp, dst, shallow=False):
                        os.remove(cp)
                    else:
                        sys.exit(f"Conflicting media files for {g['id']}: {c} and {target}")
            g[key] = "../../videos/" + filename

def sync_sheet_status(data, csv_path):
    # Use a CSV exported from E 2026. Columns are found by their header names.
    import csv
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        headers = [h.strip() for h in (reader.fieldnames or [])]
        if "个体编号" not in headers or "交易状态" not in headers:
            sys.exit("E 2026 CSV must contain 个体编号 and 交易状态 columns.")
        reader.fieldnames = headers
        sheet = {}
        for row in reader:
            gid = (row.get("个体编号") or "").strip()
            if not re.fullmatch(r"E[0-9]+", gid):
                continue
            if gid in sheet:
                sys.exit(f"Duplicate sheet id: {gid}")
            sheet[gid] = (row.get("交易状态") or "").strip()
    for g in data:
        gid = g["id"]
        if locked(g):
            g["status"] = "not_for_sale" if g.get("private_not_for_sale", False) else "reserved"
            continue
        if gid not in sheet:
            continue
        original = sheet[gid]
        mapped = normalize_status(original)
        if mapped in ("sold", "reserved", "available", "not_for_sale"):
            if mapped == "not_for_sale":
                g["private_not_for_sale"] = True
            g["status"] = mapped
        elif original in ("死亡", "已死亡", "dead", "种用", "種用", "留种", "留種"):
            g["status"] = {"已死亡": "dead", "死亡": "dead", "dead": "dead"}.get(original, "breeding")
        elif original == "暂不上架":
            g["status"] = "unlisted"
        elif original not in ("", "待确认", "暂不出售"):
            print(f"Unmapped sheet status for {gid}: {original}; kept existing status.")


def wa_href(code):
    msg = "Hi LongGecko, I'd like to inquire about " + code
    return "https://wa.me/" + WA_PHONE + "?text=" + quote(msg, safe="")

def og_image(g):
    if g.get("poster"):
        return BASE + "/" + g["poster"].replace("../../", ""), True
    return LOGO_OG, False

def og_desc(g):
    parts = [g.get("morph", ""), g.get("recessive", "")]
    parts = [clean_het(p) for p in parts if p and p != "—"]
    sx = str(g.get("sex", "")).split(" · ")[0]
    if sx:
        parts.append(sx)
    return " · ".join(parts) if parts else "LongGecko 肥尾守宫"

def meta_block(g, gid):
    url = f"{BASE}/g/{gid}/"
    img, has_poster = og_image(g)
    code = g["code"]
    lines = [
        f'<meta property="og:title" content="{esc(code)} · LongGecko">',
        '<meta property="og:type" content="website">',
        f'<meta property="og:url" content="{url}">',
        f'<meta property="og:description" content="{esc(og_desc(g))}">',
        f'<meta property="og:image" content="{img}">',
    ]
    if has_poster:
        lines += ['<meta property="og:image:width" content="720">', '<meta property="og:image:height" content="1280">']
    lines += [
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:image" content="{img}">',
        f'<link rel="canonical" href="{url}">',
    ]
    return "\n".join(lines)

def bust(url):
    # Cache-bust media URLs so phones fetch the replaced file instead of a cached copy.
    url = str(url)
    if re.search(r"[?&]v=", url):
        return url
    return url + ("&" if "?" in url else "?") + "v=" + VERSION

PLACEHOLDER = """<div class="video-placeholder" role="img" aria-label="实拍影片即将补上 · Video Coming Soon">
        <span class="ph-frame" aria-hidden="true"></span>
        <img class="ph-logo" src="../../assets/logo.png" alt="LongGecko">
        <div class="ph-line" aria-hidden="true"></div>
        <p class="ph-zh">实拍影片即将补上</p>
        <p class="ph-en">Video Coming Soon</p>
      </div>"""  

def media_block(g):
    if g.get("video"):
        poster = f' poster="{esc(bust(g["poster"]))}"' if g.get("poster") else ""
        return (f'<video id="video" controls playsinline webkit-playsinline preload="metadata"{poster}>\n'
                f'        <source src="{esc(bust(g["video"]))}" type="video/mp4">\n'
                f'      </video>')
    return PLACEHOLDER

def page(g):
    gid = g["id"]
    sold = is_sold(g)
    reserved = is_reserved(g)
    unavailable = sold or reserved
    status_txt = "Sold Out · 已售" if sold else ("Reserved · 已预留" if reserved else "Available · 在售")
    if unavailable:
        cta = f'<button type="button" class="btn btn-sold" disabled aria-disabled="true">{status_txt}</button>'
    else:
        cta = f'<a class="btn btn-wa" href="{wa_href(g["code"])}">WhatsApp 咨询 · Inquire on WhatsApp</a>'
    morph = clean_het(g.get("morph", "—")) or "—"
    rec = clean_het(g.get("recessive", "—")) or "—"
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="index, follow">
<meta name="theme-color" content="#121214">
<title>{esc(g["code"])} · LongGecko</title>
{meta_block(g, gid)}
<link rel="icon" href="../../assets/logo.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700&family=Noto+Sans+SC:wght@400;500;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="../../assets/style.css?v={VERSION}">
</head>
<body data-gecko="{gid}">
<main class="page">
  <header class="topbar">
    <img class="logo" src="../../assets/logo.png" alt="LongGecko">
    <span id="pill" class="pill {"sold" if unavailable else "available"}">{status_txt}</span>
  </header>

  <section class="showcase">
    <div class="video-wrap">
      {media_block(g)}
    </div>

    <article class="card">
      <p class="kicker">LongGecko · 肥尾守宫</p>
      <h1 class="code" id="code">{esc(g["code"])}</h1>
      <p class="morph" id="morph">{esc(morph)}</p>
      <p class="recessive" id="recessive">{esc(rec)}</p>
      <div class="goldbar"></div>
      <dl class="rows">
        <div class="row"><dt>CODE:</dt><dd id="r-code">{esc(g["code"])}</dd></div>
        <div class="row"><dt>MORPH:</dt><dd id="r-morph">{esc(morph)}</dd></div>
        <div class="row"><dt>GENES:</dt><dd id="r-recessive">{esc(rec)}</dd></div>
        <div class="row"><dt>Sex:</dt><dd id="r-sex">{esc(g.get("sex", "Unsexed · 待定"))}</dd></div>
        <div class="row"><dt>DOB:</dt><dd id="r-dob">{esc(g.get("dob", "—"))}</dd></div>
        <div class="row"><dt>Status:</dt><dd id="r-status">{status_txt}</dd></div>
      </dl>
      <div class="cta" id="cta">{cta}</div>
    </article>
  </section>

  <p class="foot">LONGGECKO</p>
</main>
<script src="../../data/config.js?v={VERSION}"></script>
<script src="../../data/geckos.js?v={ASSET_VERSION}"></script>
<script src="../../assets/gecko.js?v={ASSET_VERSION}"></script>
</body>
</html>
"""  

def redirect(g):
    gid = g["id"]
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="robots" content="index, follow">
<title>{esc(g["code"])} · LongGecko</title>
{meta_block(g, gid)}
<meta http-equiv="refresh" content="0; url=../{gid}/">
<script>location.replace("../{gid}/" + location.search + location.hash);</script>
</head>
<body style="background:#121214"></body>
</html>
"""  

def js_str(s):
    return json.dumps(str(s), ensure_ascii=False)

def geckos_js(data):
    out = ["// LongGecko individual showcase data (generated by build.py from data/geckos.json).",
           '// status: "sold" -> disabled "Sold Out · 已售" button; "available" -> WhatsApp inquiry button.',
           '// Never write prices here. Never write "100%" before "Het".',
           "window.LG_GECKOS = {"]
    entries = []
    for g in data:
        fields = [("code", g["code"]), ("morph", clean_het(g.get("morph", "—"))),
                  ("recessive", clean_het(g.get("recessive", "—"))), ("sex", g.get("sex", "")),
                  ("dob", g.get("dob", "—")), ("status", "not_for_sale" if is_nfs(g) else ("sold" if is_sold(g) else ("reserved" if is_reserved(g) else ("available" if normalize_status(g.get("status", "")) == "available" else normalize_status(g.get("status", ""))))))]
        if g.get("video"):
            fields.append(("video", g["video"]))
        if g.get("poster"):
            fields.append(("poster", g["poster"]))
        body = ",\n".join(f"    {k}: {js_str(v)}" for k, v in fields)
        entries.append(f'  {js_str(g["id"])}: {{\n{body}\n  }}')
    out.append(",\n".join(entries))
    out.append("};\n")
    return "\n".join(out)

PUBLIC_FIELDS = {"id", "tab", "code", "morph", "recessive", "sex", "dob", "status", "video", "poster", "private_reserved", "private_not_for_sale"}

def validate_public_data(data):
    for g in data:
        gid = g.get("id", "")
        if not re.fullmatch(r"E[0-9]+", gid) or g.get("tab") != "E 2026" or g.get("code") != "LÓ-" + gid:
            sys.exit(f"Only E 2026 geckos may be published: {gid!r}")
        for lock_name in ("private_reserved", "private_not_for_sale"):
            if lock_name in g and not isinstance(g[lock_name], bool):
                sys.exit(f"{lock_name} must be true or false for {gid}")
        extra = set(g) - PUBLIC_FIELDS
        if extra:
            sys.exit(f"Non-public fields for {gid}: {', '.join(sorted(extra))}")
    published = {g["id"] for g in data}
    folder = os.path.join(ROOT, "g")
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if os.path.islink(path) or not os.path.isdir(path):
                sys.exit(f"Unexpected entry: g/{name}")
            if name.upper() not in published:
                sys.exit(f"Unknown or non-E page exists: g/{name}")
            if set(os.listdir(path)) - {"index.html"}:
                sys.exit(f"Unexpected files in g/{name}")

def build_overviews():
    robots_tag = r"""<meta\b[^>]*\bname\s*=\s*["']robots["'][^>]*>"""
    for rel, private in ((os.path.join("picker-lg", "index.html"), True), ("index.html", False)):
        path = os.path.join(ROOT, rel)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        desired = '<meta name="robots" content="' + ("noindex, nofollow" if private else "index, follow") + '">'
        text, n = re.subn(robots_tag, lambda m: desired, text, flags=re.I)
        if not n:
            text = text.replace("<head>", "<head>" + chr(10) + desired, 1)
        text = re.sub(r'(?:[.][.]/)?data/geckos[.]js[?]v=[0-9A-Za-z]+|geckos[.]js[?]v=[0-9A-Za-z]+',
                      ("geckos.js" if private else "data/geckos.js") + "?v=" + ASSET_VERSION, text)
        if private:
            if "内部选守宫总览" not in text or "自用目录 · 不发给客户" not in text:
                sys.exit("Internal picker labels are missing.")
        else:
            if re.search(r"picker-lg|内部|內部|自用|INTERNAL|Private Showcase", text, re.I):
                sys.exit("Public homepage contains internal content or a link to the internal picker.")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    # Check every generated public page before finishing.
    public = [os.path.join(ROOT, "index.html"), os.path.join(ROOT, "404.html"),
              os.path.join(ROOT, "data", "geckos.js"), os.path.join(ROOT, "data", "geckos.json"),
              os.path.join(ROOT, "data", "config.js")]
    for folder in (os.path.join(ROOT, "assets"),):
        public += [os.path.join(folder, n) for n in os.listdir(folder) if n.endswith((".js", ".css", ".html"))]
    for name in os.listdir(os.path.join(ROOT, "g")):
        page_path = os.path.join(ROOT, "g", name, "index.html")
        if os.path.exists(page_path):
            public.append(page_path)
    for path in public:
        with open(path, encoding="utf-8") as f:
            if "picker-lg" in f.read().lower():
                sys.exit(f"Public file links to internal picker: {path}")

    with open(os.path.join(ROOT, "robots.txt"), "w", encoding="utf-8") as f:
        f.write("User-agent: *" + chr(10) +
                "Disallow: /longgecko-showcase/picker-lg/" + chr(10) +
                "Disallow: /picker-lg/" + chr(10) +
                "Allow: /" + chr(10))


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Build LongGecko public site and internal picker.")
    parser.add_argument("--sync-status", metavar="CSV", help="CSV exported from the current E 2026 sheet")
    args = parser.parse_args()

    data_path = os.path.join(ROOT, "data", "geckos.json")
    with open(data_path, encoding="utf-8") as f:
        raw = f.read()
    data = json.loads(raw)
    validate_public_data(data)
    if args.sync_status:
        sync_sheet_status(data, args.sync_status)

    seen = set()
    for g in data:
        gid = g["id"]
        if not re.fullmatch(r"[A-Z]+\d+", gid):
            sys.exit(f"Bad id: {gid!r}")
        if gid.lower() in seen:
            sys.exit(f"Duplicate slug: {gid}")
        seen.add(gid.lower())

        # A newly added, web-ready video and poster can be attached automatically.
        if not has_video(g):
            for directory in ("videos", "picker-lg/videos"):
                video = os.path.join(ROOT, directory, gid + ".mp4")
                poster = os.path.join(ROOT, directory, gid + "-poster.jpg")
                if os.path.isfile(video) and os.path.isfile(poster):
                    g["video"] = "../../" + directory + "/" + gid + ".mp4"
                    g["poster"] = "../../" + directory + "/" + gid + "-poster.jpg"
                    break

        # Future syncs may still write the public location for a private gecko.
        for key in ("video", "poster"):
            if g.get(key):
                rel = media_path(g[key])
                if not os.path.exists(os.path.join(ROOT, rel)):
                    name = os.path.basename(rel)
                    for directory in ("videos", "picker-lg/videos"):
                        alt = directory + "/" + name
                        if os.path.exists(os.path.join(ROOT, alt)):
                            g[key] = "../../" + alt
                            break
        if has_video(g) and not os.path.exists(os.path.join(ROOT, media_path(g["video"]))):
            sys.exit(f"Missing video file for {gid}: {g['video']}")
        if locked(g):
            g["status"] = "not_for_sale" if g.get("private_not_for_sale", False) else "reserved"
        elif "status" in g:
            g["status"] = normalize_status(g["status"])

    # Watermark new or replaced media in both public and internal directories.
    try:
        sys.dont_write_bytecode = True
        from watermark.watermark import apply_for_build
        apply_for_build(ROOT)
    except RuntimeError as e:
        sys.exit(str(e))

    arrange_media(data)

    # Public checks use canonical paths stored in geckos.json.

    if data != json.loads(raw):
        with open(data_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write(chr(10))

    public_data = [g for g in data if is_public(g)]
    public_slugs = {slug for g in public_data for slug in (g["id"], g["id"].lower())}

    with open(os.path.join(ROOT, "data", "geckos.js"), "w", encoding="utf-8") as f:
        f.write(geckos_js(public_data))
    with open(os.path.join(ROOT, "picker-lg", "geckos.js"), "w", encoding="utf-8") as f:
        internal = []
        for g in data:
            item = dict(g)
            if not is_public(g):
                for key in ("video", "poster"):
                    if item.get(key):
                        item[key] = "../../picker-lg/videos/" + os.path.basename(media_path(item[key]))
            internal.append(item)
        # Older groups retained as private breeding keepers; never passed to public generation.
        private_path = os.path.join(ROOT, "picker-lg", "private-geckos.json")
        if os.path.isfile(private_path):
            with open(private_path, encoding="utf-8") as pf:
                private_keepers = json.load(pf)
            known_ids = {g["id"] for g in data}
            for g in private_keepers:
                gid = g.get("id", "")
                groups = {"A": "ABC 2024", "B": "ABC 2024", "C": "ABC 2024", "D": "D 2025"}
                if ((not re.fullmatch(r"[ABCD][0-9]+", gid) or g.get("tab") != groups[gid[0]])
                        and not (gid in ("DE001", "DE002") and g.get("tab") == "D 2025")
                        or g.get("code") != "LÓ-" + gid or gid in known_ids
                        or g.get("status") != "not_for_sale" or g.get("private_not_for_sale") is not True
                        or set(g) - PUBLIC_FIELDS):
                    sys.exit(f"Invalid private keeper: {gid!r}")
                known_ids.add(gid)
                item = dict(g)
                for key, suffix in (("video", ".mp4"), ("poster", "-poster.jpg")):
                    expected = "../../picker-lg/videos/" + gid + suffix
                    if g.get(key) != expected or not os.path.isfile(os.path.join(ROOT, "picker-lg", "videos", gid + suffix)):
                        sys.exit(f"Invalid private keeper media: {gid!r} {key}")
                internal.append(item)
        f.write(geckos_js(internal))

    folder = os.path.join(ROOT, "g")
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            if name not in public_slugs:
                d = os.path.join(folder, name)
                index = os.path.join(d, "index.html")
                if os.path.exists(index):
                    os.remove(index)
                os.rmdir(d)

    for g in public_data:
        for slug, content in ((g["id"], page(g)), (g["id"].lower(), redirect(g))):
            d = os.path.join(ROOT, "g", slug)
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
                f.write(content)
    build_overviews()
    n_sold = sum(is_sold(g) for g in data)
    n_reserved = sum(is_reserved(g) for g in data)
    n_nfs = sum(is_nfs(g) for g in data)
    print(f"Built {len(data)} geckos ({n_reserved} reserved, {n_nfs} not for sale, {n_sold} sold); "
          f"{len(public_data)} public geckos with video, {2*len(public_data)} public pages.")

if __name__ == "__main__":
    main()
