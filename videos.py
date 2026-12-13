"""Image d'apercu et version allegee des videos (portfolio, fil, livrables).

Une video de telephone pese souvent 100 Mo a 1 Go. Sans image d'apercu, le
lecteur <video preload="metadata"> affiche un rectangle noir ; sans version
allegee, le visiteur telecharge l'original pour la regarder.

- poster : une image JPEG tiree de la video (a 1 s, ou a 0 s si la video est
  plus courte), largeur 1280 au plus. Fabriquee a la premiere demande, en
  moins d'une seconde, puis gardee dans UPLOAD_DIR/_thumbs/poster/.
- light : une copie H.264 720p (CRF 27, AAC 96k, faststart) fabriquee en
  arriere-plan, au televersement ou a la premiere lecture. Tant qu'elle n'est
  pas prete, on sert l'original. Les petites videos (moins de LIGHT_MIN_MB)
  n'en ont pas besoin.

Videos PUBLIQUES (portfolio, fil : prepare()) : depuis le 2026-12-12, elles
sont ramenees a MAX_SECONDS (le debut est garde : une video courte et
efficace) et recompressees en 1080p H.264 au plus, a la place de l'original
(decision de Nicolas : le serveur ne tient pas des videos de 8 minutes et la
plateforme ne rapporte pas encore). Les livrables payants (booking_*) ne
passent jamais par prepare() : ils restent intacts.
Les copies d'un fichier supprime deviennent introuvables (on verifie que
l'original existe). Rattrapage des videos deja en ligne : tools/videos_compacter.py.
"""
import logging
import os
import shutil
import subprocess
import threading
from typing import Optional

import config

log = logging.getLogger("aubepilot.videos")

DIR_NAME = "_thumbs"
POSTER_WIDTH = 1280
LIGHT_HEIGHT = 720
LIGHT_MIN_MB = int(os.environ.get("AUBEPILOT_VIDEO_LIGHT_MIN_MB", "25"))
# Duree maximale d'une video publique (secondes) ; 0 = pas de coupe.
MAX_SECONDS = int(os.environ.get("AUBEPILOT_MAX_VIDEO_SECONDS", "60"))
COMPACT_HEIGHT = 1080
VIDEO_EXT = {"mp4", "m4v", "mov", "webm", "mkv"}

_running: set = set()
_lock = threading.Lock()
_compact_slot = threading.Semaphore(1)   # une recompression a la fois (processeur partage)


def is_video(name: str) -> bool:
    return (name or "").rsplit(".", 1)[-1].lower() in VIDEO_EXT


def _src(rel: str) -> str:
    return os.path.join(config.UPLOAD_DIR, rel)


def poster_path(rel: str) -> str:
    return os.path.join(config.UPLOAD_DIR, DIR_NAME, "poster", rel + ".jpg")


def light_path(rel: str) -> str:
    return os.path.join(config.UPLOAD_DIR, DIR_NAME, "light", rel + ".mp4")


def _ffmpeg() -> Optional[str]:
    return shutil.which("ffmpeg")


def ensure_poster(rel: str) -> Optional[str]:
    """Chemin du JPEG d'apercu, fabrique au besoin ; None si impossible."""
    src = _src(rel)
    if not os.path.isfile(src):
        return None
    dst = poster_path(rel)
    if os.path.isfile(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
        return dst
    ff = _ffmpeg()
    if not ff:
        return None
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + f".{os.getpid()}.tmp.jpg"
    scale = f"scale='min({POSTER_WIDTH},iw)':-2"
    for ss in ("1", "0"):
        try:
            subprocess.run(
                [ff, "-v", "error", "-y", "-ss", ss, "-i", src, "-frames:v", "1",
                 "-vf", scale, "-q:v", "4", tmp],
                check=True, capture_output=True, timeout=60,
            )
            if os.path.isfile(tmp) and os.path.getsize(tmp) > 0:
                os.replace(tmp, dst)
                return dst
        except Exception as exc:  # video trop courte, codec inconnu...
            log.info("poster %s (ss=%s) : %s", rel, ss, exc)
    try:
        os.remove(tmp)
    except OSError:
        pass
    return None


def light_ready(rel: str) -> Optional[str]:
    """Chemin de la version allegee si elle est prete et a jour."""
    src, dst = _src(rel), light_path(rel)
    if os.path.isfile(src) and os.path.isfile(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
        return dst
    return None


def needs_light(rel: str) -> bool:
    try:
        return os.path.getsize(_src(rel)) >= LIGHT_MIN_MB * 1024 * 1024
    except OSError:
        return False


def _transcode(rel: str) -> None:
    src, dst = _src(rel), light_path(rel)
    ff = _ffmpeg()
    tmp = dst + f".{os.getpid()}.tmp.mp4"
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        cmd = [ff, "-v", "error", "-y", "-i", src,
               "-vf", f"scale=-2:'min({LIGHT_HEIGHT},ih)'",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "27",
               "-pix_fmt", "yuv420p", "-threads", "2",
               "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", tmp]
        nice = shutil.which("nice")
        if nice:
            cmd = [nice, "-n", "15"] + cmd
        subprocess.run(cmd, check=True, capture_output=True, timeout=3600)
        # Une copie plus lourde que l'original ne sert a rien.
        if os.path.getsize(tmp) < os.path.getsize(src):
            os.replace(tmp, dst)
            log.info("version allegee prete : %s", rel)
        else:
            os.remove(tmp)
            open(dst + ".skip", "w").close()
    except Exception as exc:
        log.warning("version allegee %s echouee : %s", rel, exc)
        try:
            os.remove(tmp)
        except OSError:
            pass
        try:
            open(dst + ".skip", "w").close()
        except OSError:
            pass
    finally:
        with _lock:
            _running.discard(rel)


def schedule_light(rel: str) -> bool:
    """Lance la fabrication de la version allegee en arriere-plan (une seule
    a la fois par fichier et par processus). True si lancee."""
    if not rel or not is_video(rel) or not _ffmpeg() or not needs_light(rel):
        return False
    if light_ready(rel) or os.path.exists(light_path(rel) + ".skip"):
        return False
    with _lock:
        if rel in _running or len(_running) >= 2:
            return False
        _running.add(rel)
    threading.Thread(target=_transcode, args=(rel,), daemon=True,
                     name=f"video-light-{os.path.basename(rel)[:20]}").start()
    return True


def duration(rel: str) -> Optional[float]:
    """Duree en secondes (ffprobe), None si illisible."""
    probe = shutil.which("ffprobe")
    if not probe:
        return None
    try:
        out = subprocess.run([probe, "-v", "error", "-show_entries", "format=duration",
                              "-of", "csv=p=0", _src(rel)],
                             check=True, capture_output=True, text=True, timeout=60).stdout
        return float(out.strip())
    except Exception:
        return None


def compact(rel: str) -> bool:
    """Coupe a MAX_SECONDS (le debut) et recompresse en 1080p H.264 au plus,
    a la place du fichier. Une video courte n'est remplacee que si la copie est
    plus legere ; une video trop longue l'est toujours (la coupe prime).
    True si le fichier a change."""
    ff = _ffmpeg()
    src = _src(rel)
    if not ff or not os.path.isfile(src):
        return False
    dur = duration(rel)
    too_long = bool(MAX_SECONDS and dur and dur > MAX_SECONDS + 0.5)
    ext = rel.rsplit(".", 1)[-1].lower()
    tmp = src + f".{os.getpid()}.compact.{ext}"
    cmd = [ff, "-v", "error", "-y", "-i", src]
    if MAX_SECONDS:
        cmd += ["-t", str(MAX_SECONDS)]
    if ext == "webm":
        cmd += ["-c", "copy"]                          # VP8/VP9 : coupe seule, pas de re-encodage
    else:
        cmd += ["-vf", f"scale=-2:'min({COMPACT_HEIGHT},ih)'",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
                "-pix_fmt", "yuv420p", "-threads", "2",
                "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"]
    cmd.append(tmp)
    nice = shutil.which("nice")
    if nice:
        cmd = [nice, "-n", "15"] + cmd
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=3600)
        if os.path.getsize(tmp) > 0 and (too_long or os.path.getsize(tmp) < os.path.getsize(src)):
            before = os.path.getsize(src)
            os.replace(tmp, src)
            remove(rel)                                # apercu et copie allegee a refaire
            log.info("video compactee %s : %.0f s -> %s, %d -> %d Mo", rel, dur or 0,
                     MAX_SECONDS if too_long else "inchangee", before >> 20, os.path.getsize(src) >> 20)
            return True
    except Exception as exc:
        log.warning("compactage %s echoue : %s", rel, exc)
    try:
        os.remove(tmp)
    except OSError:
        pass
    return False


def _compact_then_light(rel: str) -> None:
    try:
        with _compact_slot:
            compact(rel)
        ensure_poster(rel)
    finally:
        schedule_light(rel)


def prepare(rel: str) -> None:
    """Au televersement d'une video PUBLIQUE (portfolio, fil) : apercu tout de
    suite, puis en fond coupe a MAX_SECONDS + recompression, puis version allegee."""
    if not rel or not is_video(rel):
        return
    ensure_poster(rel)
    if _ffmpeg():
        threading.Thread(target=_compact_then_light, args=(rel,), daemon=True,
                         name=f"video-compact-{os.path.basename(rel)[:20]}").start()
    else:
        schedule_light(rel)


def remove(rel: str) -> None:
    for p in (poster_path(rel), light_path(rel), light_path(rel) + ".skip"):
        try:
            os.remove(p)
        except OSError:
            pass
