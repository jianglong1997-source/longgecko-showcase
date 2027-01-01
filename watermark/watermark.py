#!/usr/bin/env python3
"""LongGecko website watermark pipeline.

Every render starts from a clean, unwatermarked source. Clean sources and the
manifest live outside the published repository. Google Drive is never touched.
The overlay PNG already contains the final opacity; it is applied as-is.
"""
import argparse, contextlib, fcntl, hashlib, json, os, re, shutil, subprocess, sys
import tempfile, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
DEFAULT_OVERLAY = HERE / "tile_overlay_v4_white.png"
LIVE_ROOT = Path("/workspace/longgecko-showcase")
TAG = "LongGecko-watermark-v1"
DIRS = ("videos", "picker-lg/videos")


def run(cmd):
    p = subprocess.run([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError("Command failed: " + " ".join(map(str, cmd)) + "\n" +
                           p.stderr.decode(errors="replace")[-3000:])
    return p.stdout


_hash_cache = {}
_hash_lock = threading.Lock()

def sha(path):
    path = Path(path)
    st = path.stat()
    key = (str(path.absolute()), st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    with _hash_lock:
        if key in _hash_cache:
            return _hash_cache[key]
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    value = h.hexdigest()
    with _hash_lock:
        _hash_cache[key] = value
    return value


def atomic_copy(src, dst):
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".wm-", suffix=dst.suffix, dir=dst.parent)
    os.close(fd)
    try:
        shutil.copyfile(src, tmp)
        os.chmod(tmp, 0o644)
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def probe(path):
    return json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                           "-of", "json", path]))


def vstream(info):
    return next(s for s in info["streams"] if s["codec_type"] == "video")


def dimensions(v):
    w, h = int(v["width"]), int(v["height"])
    rotation = 0
    for sd in v.get("side_data_list", []):
        if "rotation" in sd:
            rotation = float(sd["rotation"])
    if not rotation and "rotate" in v.get("tags", {}):
        rotation = float(v["tags"]["rotate"])
    if round(abs(rotation)) % 180 == 90:
        w, h = h, w
    return w, h


def is_watermarked(path):
    path = Path(path)
    if path.suffix.lower() == ".mp4":
        return TAG in str(probe(path).get("format", {}).get("tags", {}))
    with Image.open(path) as im:
        c = im.info.get("comment", b"")
        if isinstance(c, bytes):
            c = c.decode(errors="replace")
        return TAG in str(c)


def faststart(path):
    with open(path, "rb") as f:
        while True:
            head = f.read(8)
            if len(head) < 8:
                return False
            size = int.from_bytes(head[:4], "big")
            kind = head[4:]
            header = 8
            if size == 1:
                size = int.from_bytes(f.read(8), "big")
                header = 16
            if kind == b"moov":
                return True
            if kind == b"mdat" or size < header:
                return False
            f.seek(size - header, 1)


def render_video(src, dst, overlay):
    info = probe(src)
    v = vstream(info)
    w, h = dimensions(v)
    rate = int(v.get("bit_rate") or 0)
    if not rate:
        audio = sum(int(s.get("bit_rate") or 0) for s in info["streams"] if s["codec_type"] == "audio")
        rate = max(100000, int(info["format"].get("bit_rate") or 1700000) - audio)
    with Image.open(overlay) as im:
        same = im.size == (w, h)
    wm = "[1:v]format=rgba[wm];" if same else f"[1:v]scale={w}:{h}:flags=lanczos,format=rgba[wm];"
    filt = wm + "[0:v:0][wm]overlay=0:0,format=yuv420p[outv]"

    def encode(bitrate):
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "2",
               "-i", src, "-i", overlay, "-filter_complex_threads", "1",
               "-filter_complex", filt, "-map", "[outv]", "-map", "0:a?",
               "-c:v", "libx264", "-threads", "3", "-preset", "fast",
               "-profile:v", "high", "-b:v", str(int(bitrate)),
               "-maxrate", str(int(bitrate * 1.5)), "-bufsize", str(int(bitrate * 2)),
               "-pix_fmt", "yuv420p", "-fps_mode", "passthrough",
               "-c:a", "copy", "-map_metadata", "0", "-metadata", "comment=" + TAG,
               "-movflags", "+faststart"]
        for opt, key in (("-colorspace", "color_space"), ("-color_primaries", "color_primaries"),
                         ("-color_trc", "color_transfer"), ("-color_range", "color_range")):
            val = v.get(key)
            if val and val not in ("unknown", "unspecified", "reserved"):
                cmd += [opt, val]
        cmd += [dst]
        run(cmd)

    encode(rate)
    out = probe(dst)
    actual = int(vstream(out).get("bit_rate") or 0)
    if actual and abs(actual / rate - 1) > 0.20:
        encode(rate * max(0.5, min(1.8, rate / actual)))
        out = probe(dst)

    ov = vstream(out)
    if ov["codec_name"] != "h264" or dimensions(ov) != (w, h):
        raise RuntimeError(f"Unexpected output video format: {dst}")
    if abs(float(out["format"]["duration"]) - float(info["format"]["duration"])) > 0.5:
        raise RuntimeError(f"Output duration differs: {dst}")
    ac = lambda d: [s["codec_name"] for s in d["streams"] if s["codec_type"] == "audio"]
    if ac(info) != ac(out):
        raise RuntimeError(f"Audio streams differ: {dst}")
    if not faststart(dst):
        raise RuntimeError(f"Output is not faststart: {dst}")
    run(["ffmpeg", "-nostdin", "-v", "error", "-i", dst, "-map", "0:v:0",
         "-frames:v", "1", "-f", "null", "-"])


def render_poster(src, dst, overlay):
    with Image.open(src) as im:
        base = ImageOps.exif_transpose(im).convert("RGBA")
    with Image.open(overlay) as im:
        wm = im.convert("RGBA")
    if wm.size != base.size:
        wm = wm.resize(base.size, Image.Resampling.LANCZOS)
    result = Image.alpha_composite(base, wm).convert("RGB")
    result.save(dst, "JPEG", quality=92, subsampling=0, comment=TAG.encode())
    with Image.open(dst) as check:
        check.load()
        if check.size != base.size:
            raise RuntimeError(f"Unexpected poster size: {dst}")


class Pipeline:
    def __init__(self, root=ROOT, overlay=None):
        self.root = Path(root).resolve()
        self.overlay = Path(overlay or DEFAULT_OVERLAY).resolve()
        override = os.environ.get("LG_WATERMARK_STORAGE")
        if override:
            base = Path(override).resolve()
        elif self.root == LIVE_ROOT:
            base = Path("/workspace/longgecko-showcase-videos")
        else:
            base = self.root.parent / (self.root.name + "-watermark-storage")
        self.clean = base / "clean_unwatermarked"
        self.state_dir = base / "watermark_state"
        for p in (self.clean, self.state_dir):
            if p.resolve() == self.root or self.root in p.resolve().parents:
                raise RuntimeError("Clean sources must be stored outside the published site")
        self.manifest = self.state_dir / "manifest.json"
        self.lock = threading.RLock()
        self.temp = None

    @contextlib.contextmanager
    def session(self):
        self.clean.mkdir(parents=True, exist_ok=True)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with open(self.state_dir / "lock", "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                if self.manifest.exists():
                    self.state = json.loads(self.manifest.read_text())
                else:
                    self.state = {"clean": {}, "files": {}, "outputs": {}}
                with Image.open(self.overlay) as im:
                    if im.format != "PNG":
                        raise RuntimeError("Overlay must be a PNG")
                    im.load()
                with tempfile.TemporaryDirectory(prefix="work-", dir=self.state_dir) as td:
                    self.temp = Path(td)
                    # Freeze the overlay for this run.
                    frozen = self.temp / "overlay.png"
                    shutil.copyfile(self.overlay, frozen)
                    self.overlay = frozen
                    self.overlay_hash = sha(frozen)
                    yield self
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def save(self):
        with self.lock:
            tmp = self.manifest.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
            os.replace(tmp, self.manifest)

    def friendly(self, name):
        if name.endswith(".mp4"):
            return self.clean / name
        return self.clean / "posters" / name

    def media(self):
        found = []
        for d in DIRS:
            folder = self.root / d
            if folder.is_dir():
                for p in sorted(folder.iterdir()):
                    if p.is_file() and (p.name.endswith(".mp4") or p.name.endswith("-poster.jpg")):
                        found.append(p)
        return found

    def resolve(self, name, src):
        """Return (clean hash or None, is current input already watermarked)."""
        h = sha(src)
        out = self.state["outputs"].get(h)
        if out:
            return out["clean_sha256"], True
        if h in self.state["clean"].get(name, {}):
            return h, False
        if is_watermarked(src):
            raise RuntimeError(f"{src}: already watermarked, but no matching clean-source record exists")
        return None, False

    def save_clean(self, name, src, known=None):
        """Preserve a clean file and make that version the current Stories copy."""
        with self.lock:
            versions = self.state["clean"].setdefault(name, {})
            current = self.friendly(name)
            h = known or sha(src)
            if known:
                entry = versions.get(known)
                if not entry:
                    # Reuse a watermarked file copied under another gecko's filename.
                    matches = [e[known] for e in self.state["clean"].values() if known in e]
                    if not matches:
                        raise RuntimeError(f"Missing clean source for {name}")
                    entry = matches[0]
                source = self.clean / entry
                if not source.is_file() or sha(source) != h:
                    raise RuntimeError(f"Clean source missing or changed: {source}")
            else:
                source = Path(src)

            if current.exists() and sha(current) == h:
                versions[h] = str(current.relative_to(self.clean))
                return current, h

            if current.exists():
                old_hash = sha(current)
                old = self.clean / "previous_versions" / (old_hash[:16] + "_" + name)
                old.parent.mkdir(parents=True, exist_ok=True)
                atomic_copy(current, old)
                for vv in self.state["clean"].values():
                    for key, rel in vv.items():
                        if rel == str(current.relative_to(self.clean)):
                            vv[key] = str(old.relative_to(self.clean))
                self.save()

            atomic_copy(source, current)
            if sha(current) != h:
                raise RuntimeError(f"Clean copy verification failed: {current}")
            versions[h] = str(current.relative_to(self.clean))
            self.save()
            return current, h

    def process(self, src, dst, name=None):
        src, dst = Path(src), Path(dst)
        name = name or dst.name
        h = sha(src)
        out = self.state["outputs"].get(h)

        if out and out["overlay_sha256"] == self.overlay_hash:
            clean_hash = out["clean_sha256"]
            self.save_clean(name, src, known=clean_hash)
            if src.resolve() != dst.resolve():
                atomic_copy(src, dst)
            with self.lock:
                self.state["files"][name] = {
                    "clean_sha256": clean_hash,
                    "clean_file": self.state["clean"][name][clean_hash],
                    "watermarked_sha256": h,
                    "overlay_sha256": self.overlay_hash,
                    "site_path": str(dst.relative_to(self.root)),
                }
                self.save()
            return "skipped"

        clean_hash, marked = self.resolve(name, src)
        # Keep the incoming file stable even when replacing the clean copy it refers to.
        work = Path(tempfile.mkdtemp(prefix="item-", dir=self.temp))
        try:
            if marked:
                clean, clean_hash = self.save_clean(name, src, known=clean_hash)
            else:
                clean, clean_hash = self.save_clean(name, src)
            snapshot = work / ("clean" + dst.suffix)
            os.link(clean, snapshot)
            rendered = work / ("rendered" + dst.suffix)

            # Reuse an earlier render of the same clean file and overlay.
            cached = None
            with self.lock:
                candidates = [
                    (oh, info) for oh, info in self.state["outputs"].items()
                    if info["clean_sha256"] == clean_hash
                    and info["overlay_sha256"] == self.overlay_hash
                    and Path(info["name"]).suffix == dst.suffix
                ]
            if candidates:
                by_hash = dict(candidates)
                for p in self.media():
                    ph = sha(p)
                    if ph in by_hash:
                        cached = p
                        break
            if cached is not None:
                shutil.copyfile(cached, rendered)
            elif name.endswith(".mp4"):
                render_video(snapshot, rendered, self.overlay)
            else:
                render_poster(snapshot, rendered, self.overlay)

            oh = sha(rendered)
            with self.lock:
                self.state["outputs"][oh] = {
                    "name": name, "clean_sha256": clean_hash,
                    "overlay_sha256": self.overlay_hash,
                }
                self.save()
            # Do not overwrite a file that another process changed while rendering.
            if src.resolve() == dst.resolve() and (not dst.exists() or sha(dst) != h):
                raise RuntimeError(f"{dst} changed while watermarking; left unchanged")
            atomic_copy(rendered, dst)
            with self.lock:
                self.state["files"][name] = {
                    "clean_sha256": clean_hash,
                    "clean_file": self.state["clean"][name][clean_hash],
                    "watermarked_sha256": oh,
                    "overlay_sha256": self.overlay_hash,
                    "site_path": str(dst.relative_to(self.root)),
                }
                self.save()
            print(f"Watermarked {dst.relative_to(self.root)}", flush=True)
            return "watermarked"
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def backup(self):
        count = 0
        for p in self.media():
            known, marked = self.resolve(p.name, p)
            if marked:
                self.save_clean(p.name, p, known=known)
            else:
                self.save_clean(p.name, p)
            count += 1
        self.save()
        return count

    def apply(self, workers=3):
        files = self.media()
        # Reject conflicting duplicate inputs before changing saved clean sources.
        groups = {}
        for p in files:
            known, _ = self.resolve(p.name, p)
            groups.setdefault(p.name, set()).add(known or sha(p))
        for name, hashes in groups.items():
            if len(hashes) > 1:
                raise RuntimeError(f"Conflicting media files named {name}")

        def quick(p):
            h = sha(p)
            out = self.state["outputs"].get(h)
            rec = self.state["files"].get(p.name, {})
            if (out and out["overlay_sha256"] == self.overlay_hash
                    and rec.get("watermarked_sha256") == h
                    and rec.get("site_path") == str(p.relative_to(self.root))):
                c = self.clean / rec["clean_file"]
                if not c.is_file() or sha(c) != rec["clean_sha256"]:
                    raise RuntimeError(f"Clean source missing or changed: {c}")
                return True
            return False

        counts = {"watermarked": 0, "skipped": 0}
        failures = []
        pending = []
        for p in files:
            try:
                if quick(p):
                    counts["skipped"] += 1
                else:
                    pending.append(p)
            except Exception as e:
                failures.append(f"{p}: {e}")

        # Process identical filenames sequentially, different filenames in parallel.
        by_name = {}
        for p in pending:
            by_name.setdefault(p.name, []).append(p)
        # Videos first so the longest work starts immediately.
        jobs = sorted(by_name.items(), key=lambda kv: (not kv[0].endswith(".mp4"), kv[0]))

        def job(item):
            name, paths = item
            local = {"watermarked": 0, "skipped": 0}
            errors = []
            for p in paths:
                try:
                    local[self.process(p, p)] += 1
                except Exception as e:
                    errors.append(f"{p}: {e}")
            return local, errors

        with ThreadPoolExecutor(max_workers=workers) as ex:
            for local, errors in ex.map(job, jobs):
                for k in counts:
                    counts[k] += local[k]
                failures.extend(errors)
        print(f"Watermark pipeline: {counts['watermarked']} rendered, "
              f"{counts['skipped']} unchanged, {len(failures)} failed.", flush=True)
        if failures:
            raise RuntimeError("Watermarking failed:\n" + "\n".join(failures))
        return counts

    def verify(self):
        errors = []
        files = self.media()
        for p in files:
            h = sha(p)
            out = self.state["outputs"].get(h)
            rec = self.state["files"].get(p.name)
            if not out or not rec or out["overlay_sha256"] != self.overlay_hash:
                errors.append(f"Not watermarked with current overlay: {p}")
                continue
            c = self.clean / rec["clean_file"]
            if not c.exists() or sha(c) != rec["clean_sha256"]:
                errors.append(f"Clean source missing or changed: {c}")
        if errors:
            raise RuntimeError("\n".join(errors))
        return len(files)


def apply_for_build(root):
    with Pipeline(root).session() as p:
        p.apply()


def ingest(pipeline, gid, video, poster=None):
    if not re.fullmatch(r"[A-Z]+\d+", gid):
        raise RuntimeError(f"Bad id: {gid!r}")
    root = pipeline.root
    sys.path.insert(0, str(root))
    import build

    data = json.loads((root / "data/geckos.json").read_text())
    private_path = root / "picker-lg/private-geckos.json"
    private = json.loads(private_path.read_text()) if private_path.exists() else []
    matches = [g for g in data if g["id"] == gid]
    if matches:
        public = build.is_public(matches[0])
        # A gecko without a video becomes publishable once this video is added.
        if not public and not build.has_video(matches[0]):
            public = build.is_public({**matches[0], "video": f"../../videos/{gid}.mp4"})
    elif any(g["id"] == gid for g in private):
        public = False
    else:
        raise RuntimeError(f"Unknown gecko: {gid}")
    directory = root / ("videos" if public else "picker-lg/videos")
    directory.mkdir(parents=True, exist_ok=True)

    video = Path(video).resolve()
    pipeline.resolve(gid + ".mp4", video)
    work = Path(tempfile.mkdtemp(prefix="ingest-", dir=pipeline.temp))
    try:
        if poster:
            poster = Path(poster).resolve()
        else:
            # Generate a poster from the clean video.
            known, marked = pipeline.resolve(gid + ".mp4", video)
            source = video
            if marked:
                rec = pipeline.state["clean"]
                found = [pipeline.clean / vv[known] for vv in rec.values() if known in vv]
                if not found:
                    raise RuntimeError("Missing clean video for poster generation")
                source = found[0]
            poster = work / (gid + "-poster.jpg")
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", source,
                 "-map", "0:v:0", "-frames:v", "1", "-q:v", "2", poster])
        if poster.suffix.lower() not in (".jpg", ".jpeg"):
            with Image.open(poster) as im:
                converted = work / (gid + "-poster.jpg")
                ImageOps.exif_transpose(im).convert("RGB").save(converted, "JPEG", quality=95)
            poster = converted

        # Render both files outside the site before installing either one.
        staged = []
        original_root = pipeline.root
        stage_root = work / "stage"
        stage_root.mkdir()
        for src, name in ((video, gid + ".mp4"), (poster, gid + "-poster.jpg")):
            dst = stage_root / name
            pipeline.root = stage_root
            try:
                pipeline.process(src, dst, name=name)
            finally:
                pipeline.root = original_root
            staged.append((dst, directory / name))

        for src, dst in staged:
            atomic_copy(src, dst)
            other = "picker-lg/videos" if public else "videos"
            old = root / other / dst.name
            if old.exists():
                old.unlink()
            pipeline.state["files"][dst.name]["site_path"] = str(dst.relative_to(root))
        pipeline.save()
        for _, dst in staged:
            print(f"Installed {dst.relative_to(root)}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--overlay", type=Path, default=DEFAULT_OVERLAY,
                        help="Full-frame transparent PNG; its existing alpha is used unchanged")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("backup", help="Save clean copies of all current site media")
    a = sub.add_parser("apply", help="Watermark all new or updated site videos and posters")
    a.add_argument("--workers", type=int, default=3)
    sub.add_parser("verify", help="Check that every site video and poster is watermarked")
    add = sub.add_parser("add", help="Watermark a new or replacement video before installing it")
    add.add_argument("id")
    add.add_argument("video", type=Path)
    add.add_argument("--poster", type=Path)
    args = parser.parse_args()
    try:
        with Pipeline(args.root, args.overlay).session() as p:
            if args.command == "backup":
                print(f"Saved {p.backup()} clean files in {p.clean}")
            elif args.command == "apply":
                if p.overlay_hash != sha(DEFAULT_OVERLAY):
                    print("Note: build.py uses the overlay stored in watermark/tile_overlay_v4_white.png.")
                p.apply(args.workers)
            elif args.command == "verify":
                print(f"Verified {p.verify()} watermarked files")
            elif args.command == "add":
                ingest(p, args.id, args.video, args.poster)
    except Exception as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
