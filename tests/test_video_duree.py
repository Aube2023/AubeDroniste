"""Vidéos publiques ramenées à videos.MAX_SECONDS (le début) et 1080p au plus,
décision du 2026-12-12 : le serveur ne tient pas des vidéos de 8 minutes."""
import os
import shutil
import subprocess

import pytest

from config import UPLOAD_DIR

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
                                reason="ffmpeg absent")


def _make(rel, seconds, size="320x240"):
    path = os.path.join(UPLOAD_DIR, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size={size}:rate=10",
                    "-c:v", "libx264", "-preset", "ultrafast", path], check=True)
    return path


def test_video_trop_longue_coupee_au_debut(monkeypatch):
    import videos
    monkeypatch.setattr(videos, "MAX_SECONDS", 5)
    rel = "feed_u99999/longue.mp4"
    _make(rel, 12)
    assert videos.compact(rel) is True
    assert abs(videos.duration(rel) - 5) < 0.6


def test_video_courte_jamais_allongee(monkeypatch):
    import videos
    monkeypatch.setattr(videos, "MAX_SECONDS", 5)
    rel = "portfolio_u99999/courte.mp4"
    _make(rel, 3)
    videos.compact(rel)
    assert abs(videos.duration(rel) - 3) < 0.6


def test_formulaires_annoncent_la_duree(make_user, auth_client, app_ctx):
    u = make_user("video_regle", role="pilot")
    html = auth_client(u["id"]).get("/espace/pilote/portfolio").data.decode()
    assert "secondes au plus" in html
    assert 'data-max-video-s="60"' in html             # refus dans le navigateur avant l'envoi
