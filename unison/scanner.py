"""Motor de Unison: escaneo, lectura de metadatos y detección de duplicados.

No depende de Qt, así que se puede probar desde la terminal.

Modos:
  exact   -> mismo nombre + misma duración + mismo tamaño (opcional: confirmado por hash)
  hash    -> mismo contenido byte a byte (SHA-256), con cualquier nombre
  similar -> mismo artista + título (por etiquetas o nombre de archivo) y duración parecida
"""
from __future__ import annotations

import hashlib
import os
import re
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

import mutagen

AUDIO_EXTS = {
    ".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".opus",
    ".wma", ".aiff", ".aif", ".aifc", ".ape", ".wv", ".alac", ".mp4",
}
LOSSLESS_EXTS = {".flac", ".wav", ".aiff", ".aif", ".aifc", ".ape", ".wv", ".alac"}

MODE_EXACT = "exact"
MODE_HASH = "hash"
MODE_SIMILAR = "similar"


class Cancelled(Exception):
    pass


@dataclass(eq=False)
class AudioFile:
    path: str
    size: int
    mtime: float
    ext: str
    duration: Optional[float] = None
    bitrate: Optional[int] = None  # kbps
    artist: str = ""
    title: str = ""
    album: str = ""
    sha256: Optional[str] = None
    meta_loaded: bool = False
    keep: bool = True

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    @property
    def folder(self) -> str:
        return os.path.dirname(self.path)

    @property
    def lossless(self) -> bool:
        return self.ext in LOSSLESS_EXTS


@dataclass(eq=False)
class DupGroup:
    kind: str
    files: List[AudioFile]
    label: str = ""

    @property
    def total_size(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def wasted(self) -> int:
        return self.total_size - max((f.size for f in self.files), default=0)


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------
def norm_name(name: str) -> str:
    """Nombre de archivo normalizado (macOS usa NFD, otros NFC)."""
    return unicodedata.normalize("NFC", name).lower()


_JUNK_BRACKETS = re.compile(
    r"[\(\[][^\)\]]*(official|video|audio|lyric|letra|remaster|\bhd\b|\bhq\b)[^\)\]]*[\)\]]"
)


def norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = _JUNK_BRACKETS.sub(" ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return s.strip()


def _strip_track_number(stem: str) -> str:
    return re.sub(r"^\s*\d{1,3}\s*[-_.)]*\s+", "", stem)


def similar_key(f: AudioFile) -> Tuple[str, str]:
    """(artista, título) normalizados. Usa etiquetas; si faltan, el nombre del archivo."""
    title, artist = f.title, f.artist
    if not title:
        stem = _strip_track_number(os.path.splitext(f.name)[0])
        if " - " in stem:
            a, t = stem.split(" - ", 1)
            artist = artist or a
            title = t
        else:
            title = stem
    return norm_text(artist), norm_text(title)


def _tag(tags, *keys) -> str:
    if not tags:
        return ""
    for k in keys:
        try:
            v = tags.get(k)
        except Exception:
            v = None
        if v:
            if isinstance(v, (list, tuple)):
                v = v[0] if v else ""
            s = str(v).strip()
            if s:
                return s
    return ""


def load_meta(f: AudioFile) -> None:
    if f.meta_loaded:
        return
    f.meta_loaded = True
    try:
        mf = mutagen.File(f.path, easy=True)
        if mf is None:
            mf = mutagen.File(f.path)
    except Exception:
        mf = None
    if mf is None:
        return
    info = getattr(mf, "info", None)
    length = getattr(info, "length", None)
    if length:
        f.duration = float(length)
    br = getattr(info, "bitrate", None)
    if br:
        f.bitrate = int(round(br / 1000))
    elif f.duration:
        f.bitrate = int(round(f.size * 8 / f.duration / 1000))
    tags = getattr(mf, "tags", None)
    f.artist = _tag(tags, "artist", "albumartist", "Author", "TPE1")
    f.title = _tag(tags, "title", "Title", "TIT2")
    f.album = _tag(tags, "album", "WM/AlbumTitle", "TALB")


def sha256_file(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def pick_keeper(files: List[AudioFile], rule: str) -> AudioFile:
    """Elige qué copia conservar según la regla."""
    if rule == "oldest":
        return min(files, key=lambda f: (f.mtime, len(f.path)))
    if rule == "newest":
        return min(files, key=lambda f: (-f.mtime, len(f.path)))
    if rule == "shortest":
        return min(files, key=lambda f: (len(f.path), f.mtime))
    if rule == "largest":
        return min(files, key=lambda f: (-f.size, len(f.path), f.mtime))
    # recommended: sin pérdida > mayor bitrate > ruta más corta > más antigua
    return min(
        files,
        key=lambda f: (-int(f.lossless), -(f.bitrate or 0), len(f.path), f.mtime),
    )


def apply_rule(group: DupGroup, rule: str) -> None:
    if rule == "none":  # manual: no se marca nada para eliminar
        for f in group.files:
            f.keep = True
        return
    k = pick_keeper(group.files, rule)
    for f in group.files:
        f.keep = f is k


# --------------------------------------------------------------------------
# Escáner
# --------------------------------------------------------------------------
ProgressCb = Callable[[str, int, int, int], None]


class Scanner:
    def __init__(
        self,
        paths: List[str],
        mode: str = MODE_EXACT,
        confirm_hash: bool = True,
        tolerance: float = 2.0,
        on_progress: Optional[ProgressCb] = None,
        cancelled: Optional[Callable[[], bool]] = None,
    ):
        self.paths = paths
        self.mode = mode
        self.confirm_hash = confirm_hash
        self.tolerance = tolerance
        self._cb = on_progress
        self._cancelled = cancelled or (lambda: False)
        self.total_files = 0
        self.workers = min(8, (os.cpu_count() or 4) * 2)
        self._found = 0

    # -- helpers -----------------------------------------------------------
    def _check(self) -> None:
        if self._cancelled():
            raise Cancelled()

    def _progress(self, phase: str, cur: int, total: int) -> None:
        if self._cb:
            self._cb(phase, cur, total, self._found)

    def _parallel(self, items: List[AudioFile], fn, phase: str) -> None:
        total = len(items)
        if not total:
            return
        done = 0
        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            futs = {ex.submit(fn, f): f for f in items}
            try:
                for fut in as_completed(futs):
                    self._check()
                    try:
                        fut.result()
                    except Exception:
                        pass
                    done += 1
                    self._progress(phase, done, total)
            except Cancelled:
                for fu in futs:
                    fu.cancel()
                raise

    def _hash_all(self, files: List[AudioFile], phase: str) -> None:
        def job(f: AudioFile):
            try:
                f.sha256 = sha256_file(f.path)
            except OSError:
                f.sha256 = "ERR:" + f.path  # único: nunca coincide con otro

        self._parallel([f for f in files if f.sha256 is None], job, phase)

    def _meta_all(self, files: List[AudioFile], phase: str) -> None:
        self._parallel([f for f in files if not f.meta_loaded], load_meta, phase)

    # -- fase 1: recolectar -----------------------------------------------
    def collect(self) -> List[AudioFile]:
        seen = set()
        out: List[AudioFile] = []

        def add(path: str) -> None:
            ext = os.path.splitext(path)[1].lower()
            if ext not in AUDIO_EXTS:
                return
            name = os.path.basename(path)
            if name.startswith("."):  # incluye los "._archivo" de macOS
                return
            real = os.path.realpath(path)
            if real in seen:
                return
            try:
                st = os.stat(path)
            except OSError:
                return
            seen.add(real)
            out.append(AudioFile(path=path, size=st.st_size, mtime=st.st_mtime, ext=ext))

        for root in self.paths:
            self._check()
            if os.path.isfile(root):
                add(root)
                continue
            for dirpath, dirnames, filenames in os.walk(root):
                self._check()
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                for fn in filenames:
                    add(os.path.join(dirpath, fn))
                self._progress("Buscando archivos de audio", len(out), 0)
        self.total_files = len(out)
        return out

    # -- fase 2: agrupar ---------------------------------------------------
    def run(self) -> List[DupGroup]:
        files = self.collect()
        if self.mode == MODE_HASH:
            groups = self._run_hash(files)
        elif self.mode == MODE_SIMILAR:
            groups = self._run_similar(files)
        else:
            groups = self._run_exact(files)

        members = [f for g in groups for f in g.files]
        self._meta_all(members, "Leyendo metadatos")
        for g in groups:
            g.label = self._label(g)
            for f in g.files:
                f.keep = True
        groups.sort(key=lambda g: (-g.wasted, g.label.lower()))
        return groups

    def _label(self, g: DupGroup) -> str:
        for f in g.files:
            if f.title:
                return f"{f.artist} — {f.title}" if f.artist else f.title
        return g.files[0].name

    def _run_exact(self, files: List[AudioFile]) -> List[DupGroup]:
        self._progress("Comparando nombre y tamaño", 0, 0)
        buckets: Dict[tuple, List[AudioFile]] = defaultdict(list)
        for f in files:
            buckets[(norm_name(f.name), f.size)].append(f)
        cands = [b for b in buckets.values() if len(b) > 1]
        flat = [f for b in cands for f in b]
        self._meta_all(flat, "Leyendo duración")

        groups: List[DupGroup] = []
        for b in cands:
            sub: Dict[Optional[float], List[AudioFile]] = defaultdict(list)
            for f in b:
                sub[round(f.duration, 3) if f.duration else None].append(f)
            for s in sub.values():
                if len(s) > 1:
                    groups.append(DupGroup(MODE_EXACT, s))

        if self.confirm_hash and groups:
            self._hash_all([f for g in groups for f in g.files], "Confirmando con hash")
            confirmed: List[DupGroup] = []
            for g in groups:
                by_hash: Dict[str, List[AudioFile]] = defaultdict(list)
                for f in g.files:
                    by_hash[f.sha256 or ""].append(f)
                for h in by_hash.values():
                    if len(h) > 1:
                        confirmed.append(DupGroup(MODE_EXACT, h))
            groups = confirmed
        self._found = len(groups)
        return groups

    def _run_hash(self, files: List[AudioFile]) -> List[DupGroup]:
        self._progress("Comparando tamaños", 0, 0)
        by_size: Dict[int, List[AudioFile]] = defaultdict(list)
        for f in files:
            if f.size > 0:
                by_size[f.size].append(f)
        cands = [f for b in by_size.values() if len(b) > 1 for f in b]
        self._hash_all(cands, "Calculando hash del contenido")
        by_hash: Dict[str, List[AudioFile]] = defaultdict(list)
        for f in cands:
            by_hash[f.sha256 or ""].append(f)
        groups = [DupGroup(MODE_HASH, g) for g in by_hash.values() if len(g) > 1]
        self._found = len(groups)
        return groups

    def _run_similar(self, files: List[AudioFile]) -> List[DupGroup]:
        self._meta_all(files, "Leyendo metadatos")
        buckets: Dict[Tuple[str, str], List[AudioFile]] = defaultdict(list)
        for f in files:
            key = similar_key(f)
            if key[1]:
                buckets[key].append(f)
        groups: List[DupGroup] = []
        for b in buckets.values():
            if len(b) < 2:
                continue
            b = sorted(b, key=lambda f: f.duration or 0.0)
            cluster = [b[0]]
            for f in b[1:]:
                if abs((f.duration or 0.0) - (cluster[-1].duration or 0.0)) <= self.tolerance:
                    cluster.append(f)
                else:
                    if len(cluster) > 1:
                        groups.append(DupGroup(MODE_SIMILAR, cluster))
                    cluster = [f]
            if len(cluster) > 1:
                groups.append(DupGroup(MODE_SIMILAR, cluster))
        self._found = len(groups)
        return groups
