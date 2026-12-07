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

L'original n'est jamais modifie : le telechargement le garde. Les copies d'un
fichier supprime deviennent introuvables (on verifie que l'original existe).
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
VIDEO_EXT = {"mp4", "m4v", "mov", "webm", "mkv"}

_running: set = set()
_lock = threading.Lock()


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


def prepare(rel: str) -> None:
    """Au televersement : apercu tout de suite, version allegee en fond."""
    if not rel or not is_video(rel):
        return
    ensure_poster(rel)
    schedule_light(rel)


def remove(rel: str) -> None:
    for p in (poster_path(rel), light_path(rel), light_path(rel) + ".skip"):
        try:
            os.remove(p)
        except OSError:
            pass
