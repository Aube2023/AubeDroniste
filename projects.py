"""Projets de drones partagés (/projets) : un « GitHub des drones ».

Un compte publie un projet (châssis, station sol, réglages, logiciel, pièce à
imprimer…) avec sa présentation, sa licence et ses fichiers. Chaque envoi crée
une version ; les anciennes restent. Les autres mettent une étoile, posent des
questions, téléchargent, ou copient le projet chez eux si sa licence le permet.

Rangement : les fichiers sont nommés par leur empreinte SHA-256 dans
DATA_DIR/projects/ (jamais servis par /media). Deux versions, ou une copie,
qui partagent un fichier ne le gardent qu'une fois ; il s'efface quand plus
aucune version ne s'en sert.

Sûreté : types de fichiers en liste blanche, contenu vérifié, programmes
refusés jusque dans les ZIP, images refaites sans leur GPS, tout le reste
servi en téléchargement seulement. Signalement par les visiteurs, retrait par
l'administrateur (status='hidden').
"""
from __future__ import annotations

import difflib
import hashlib
import io
import json
import logging
import os
import re
import shutil
import tempfile
import urllib.request
import zipfile
from datetime import date
from typing import Optional

import db
from config import DATA_DIR, UPLOAD_DIR

log = logging.getLogger("aubepilot.projets")

STORE = os.path.join(DATA_DIR, "projects")
REFS_FILE = os.path.join(DATA_DIR, "projects_ref.json")

CATEGORIES = ("multirotor", "fixedwing", "vtol", "payload", "ground", "software", "params", "part", "other")
# code -> (nom, texte officiel, copie permise). Un projet « tous droits réservés » se lit et se
# télécharge, il ne se copie pas.
LICENCES = {
    "cc-by-4.0": ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/", True),
    "cc-by-sa-4.0": ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/", True),
    "cc-by-nc-4.0": ("CC BY-NC 4.0", "https://creativecommons.org/licenses/by-nc/4.0/", True),
    "cc0-1.0": ("CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/", True),
    "cern-ohl-p-2.0": ("CERN-OHL-P 2.0", "https://ohwr.org/cern_ohl_p_v2.txt", True),
    "cern-ohl-s-2.0": ("CERN-OHL-S 2.0", "https://ohwr.org/cern_ohl_s_v2.txt", True),
    "mit": ("MIT", "https://opensource.org/license/mit", True),
    "apache-2.0": ("Apache 2.0", "https://www.apache.org/licenses/LICENSE-2.0", True),
    "gpl-3.0": ("GPL 3.0", "https://www.gnu.org/licenses/gpl-3.0.html", True),
    "reserved": ("", "", False),
}

TITLE_MIN, TITLE_MAX, SUMMARY_MAX, README_MAX = 3, 80, 200, 20000
VERSION_MAX, NOTES_MAX, COMMENT_MAX = 40, 2000, 2000
MAX_FILES, MAX_FILE_MB, ACCOUNT_MB = 30, 10, 100
STORE_GB = 5                 # au-delà, plus aucun envoi : le disque du serveur sert à tout le site
TEXT_VIEW_KB, DIFF_LINES = 200, 400

IMAGES = {"png", "jpg", "jpeg", "webp"}
TEXTS = {"md", "txt", "csv", "json", "yaml", "yml", "toml", "ini", "cfg", "conf", "xml", "param", "params", "parm", "plan",
         "waypoints", "mission", "kml", "geojson", "gpx", "c", "h", "cpp", "hpp", "cc", "ino", "py", "lua", "js", "ts", "rs",
         "go", "java", "launch", "sdf", "urdf", "world", "scad", "dxf", "kicad_sch", "kicad_pcb", "kicad_pro", "gbr", "drl"}
BINARIES = {"stl", "step", "stp", "3mf", "obj", "iges", "igs", "f3d", "fcstd", "pdf", "zip", "kmz", "hex", "bin", "apj", "px4", "uf2"}
ALLOWED = IMAGES | TEXTS | BINARIES
ZIPS = {"zip", "kmz", "3mf", "fcstd", "f3d"}
PROGRAMS = {"exe", "dll", "com", "scr", "msi", "bat", "cmd", "ps1", "vbs", "jar", "apk", "app", "dmg", "pkg", "deb", "rpm",
            "sh", "command", "so", "dylib", "elf", "lnk", "html", "htm", "svg", "docm", "xlsm"}


class Refused(Exception):
    """Fichier ou champ refusé : `key` est la phrase à traduire."""

    def __init__(self, key: str, **values):
        super().__init__(key)
        self.key, self.values = key, values


def _line(value, limit: int) -> str:
    return re.sub(r"\s+", " ", value or "").strip()[:limit]


def _ext(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


# ---------------------------------------------------------------------------
# Fichiers
# ---------------------------------------------------------------------------

def blob_path(sha: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{64}", sha or ""):
        raise ValueError(sha)
    return os.path.join(STORE, sha[:2], sha)


def _clean_name(raw: str) -> str:
    name = re.sub(r"[\x00-\x1f\x7f/\\:*?\"<>|]+", " ", (raw or "").replace("\\", "/").rsplit("/", 1)[-1])
    name = re.sub(r"\s+", " ", name).strip(" .")
    if len(name) > 120:
        stem, _, ext = name.rpartition(".")
        name = f"{stem[:110]}.{ext}"
    return name


def _checked(name: str, data: bytes) -> bytes:
    """Le contenu à garder, ou Refused. Les images sont refaites (ni GPS ni appareil)."""
    ext = _ext(name)
    if ext not in ALLOWED or not data:
        raise Refused("proj.err_type", name=name)
    if ext in IMAGES:
        from PIL import Image, ImageOps
        try:
            with Image.open(io.BytesIO(data)) as im:
                im = ImageOps.exif_transpose(im)
                im.thumbnail((2400, 2400))
                out = io.BytesIO()
                if ext == "png":
                    im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB").save(out, "PNG", optimize=True)
                elif ext == "webp":
                    im.save(out, "WEBP", quality=86)
                else:
                    im.convert("RGB").save(out, "JPEG", quality=86, optimize=True, progressive=True)
                return out.getvalue()
        except Exception as exc:
            raise Refused("proj.err_type", name=name) from exc
    if ext == "pdf" and not data.startswith(b"%PDF"):
        raise Refused("proj.err_type", name=name)
    if ext in ZIPS:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                bad = next((n for n in z.namelist() if _ext(n) in PROGRAMS), None)
        except zipfile.BadZipFile as exc:
            raise Refused("proj.err_type", name=name) from exc
        if bad:
            raise Refused("proj.err_type", name=f"{name} : {_clean_name(bad)}")
    if data[:2] == b"MZ" or data[:4] in (b"\x7fELF", b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe"):
        raise Refused("proj.err_type", name=name)
    if ext in TEXTS and b"\x00" in data[:4096]:
        raise Refused("proj.err_type", name=name)
    return data


def read_uploads(files, room: int) -> list:
    """[(nom, contenu)] des fichiers envoyés, vérifiés ; Refused au premier refus.
    `room` : octets encore permis au compte, vérifiés au fil de la lecture (mémoire du serveur)."""
    out, seen = [], set()
    for f in files or []:
        name = _clean_name(getattr(f, "filename", "") or "")
        if not name:
            continue
        data = f.stream.read(MAX_FILE_MB * 1024 * 1024 + 1)
        if len(data) > MAX_FILE_MB * 1024 * 1024:
            raise Refused("proj.err_size", name=name, mb=MAX_FILE_MB)
        room -= len(data)
        if room < 0:
            raise Refused("proj.err_quota", mb=ACCOUNT_MB)
        data = _checked(name, data)
        if name.lower() in seen:
            out = [x for x in out if x[0].lower() != name.lower()]
        seen.add(name.lower())
        out.append((name, data))
        if len(out) > MAX_FILES:
            raise Refused("proj.err_count", n=MAX_FILES)
    return out


def used_bytes(user_id: int) -> int:
    """Place prise par un compte : chaque fichier compte une fois, même gardé par dix versions."""
    row = db.fetchone(
        "SELECT COALESCE(SUM(size), 0) AS n FROM (SELECT f.sha256, MAX(f.size) AS size FROM project_files f "
        "JOIN project_versions v ON v.id=f.version_id JOIN projects p ON p.id=v.project_id WHERE p.owner_id=? GROUP BY f.sha256)",
        (user_id,))
    return int(row["n"])


def room(user_id: int) -> int:
    return ACCOUNT_MB * 1024 * 1024 - used_bytes(user_id)


def _store(data: bytes) -> str:
    sha = hashlib.sha256(data).hexdigest()
    path = blob_path(sha)
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=os.path.dirname(path), delete=False) as tmp:
            tmp.write(data)
        os.chmod(tmp.name, 0o640)
        os.replace(tmp.name, path)
    return sha


def _sweep(shas) -> None:
    """Efface du disque les fichiers dont plus aucune version ne se sert."""
    for sha in set(shas):
        if not db.fetchone("SELECT 1 FROM project_files WHERE sha256=? LIMIT 1", (sha,)):
            try:
                os.remove(blob_path(sha))
            except OSError:
                pass


def _check_room(user_id: int, uploads: list) -> None:
    new = sum(len(d) for _, d in uploads)
    if used_bytes(user_id) + new > ACCOUNT_MB * 1024 * 1024:
        raise Refused("proj.err_quota", mb=ACCOUNT_MB)
    total = db.fetchone("SELECT COALESCE(SUM(size), 0) AS n FROM (SELECT MAX(size) AS size FROM project_files GROUP BY sha256)")["n"]
    if new and total + new > STORE_GB * 1024 ** 3:
        log.error("projets : la place réservée (%s Go) est pleine", STORE_GB)
        raise Refused("proj.err_quota", mb=ACCOUNT_MB)


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------

def validate(form) -> dict:
    """Champs nettoyés ; Refused si le nom est trop court."""
    out = {
        "title": _line(form.get("title"), TITLE_MAX),
        "summary": _line(form.get("summary"), SUMMARY_MAX),
        "category": form.get("category") if form.get("category") in CATEGORIES else "other",
        "readme": (form.get("readme") or "").replace("\r\n", "\n").strip()[:README_MAX],
        "licence": form.get("licence") if form.get("licence") in LICENCES else "cc-by-4.0",
        "is_public": 1 if form.get("is_public") else 0,
    }
    if len(out["title"]) < TITLE_MIN:
        raise Refused("proj.err_title", n=TITLE_MIN)
    return out


def _add_version(project_id: int, name: str, notes: str, uploads: list, keep: list) -> int:
    """Nouvelle version : les fichiers gardés de la précédente, plus les envois
    (un même nom remplace)."""
    new_names = {n.lower() for n, _ in uploads}
    kept = [f for f in keep if f["name"].lower() not in new_names]
    if len(kept) + len(uploads) > MAX_FILES:
        raise Refused("proj.err_count", n=MAX_FILES)
    stored = [(n, _store(d), len(d)) for n, d in uploads]
    with db.transaction():
        number = db.fetchone("SELECT COALESCE(MAX(number), 0) + 1 AS n FROM project_versions WHERE project_id=?", (project_id,))["n"]
        vid = db.execute("INSERT INTO project_versions (project_id, number, name, notes) VALUES (?, ?, ?, ?)",
                         (project_id, number, name or f"{number}.0", notes), commit=False).lastrowid
        for n, sha, size in [(f["name"], f["sha256"], f["size"]) for f in kept] + stored:
            db.execute("INSERT INTO project_files (version_id, name, sha256, size) VALUES (?, ?, ?, ?)", (vid, n, sha, size), commit=False)
        db.execute("UPDATE projects SET updated_at=datetime('now') WHERE id=?", (project_id,), commit=False)
    return vid


def create(user_id: int, fields: dict, uploads: list, cover: str = "", version: str = "", notes: str = "") -> int:
    if not uploads and not fields["readme"]:
        raise Refused("proj.err_files")
    _check_room(user_id, uploads)
    pid = db.execute(
        "INSERT INTO projects (owner_id, title, summary, category, readme, licence, is_public, cover) VALUES (?,?,?,?,?,?,?,?)",
        (user_id, fields["title"], fields["summary"], fields["category"], fields["readme"], fields["licence"],
         fields["is_public"], cover)).lastrowid
    if uploads:
        _add_version(pid, _line(version, VERSION_MAX), (notes or "").strip()[:NOTES_MAX], uploads, [])
    return pid


def update(project: dict, fields: dict, cover: Optional[str] = None) -> None:
    db.execute("UPDATE projects SET title=?, summary=?, category=?, readme=?, licence=?, is_public=?, cover=?, "
               "updated_at=datetime('now') WHERE id=?",
               (fields["title"], fields["summary"], fields["category"], fields["readme"], fields["licence"],
                fields["is_public"], project["cover"] if cover is None else cover, project["id"]))
    if cover is not None and project["cover"] not in ("", cover):
        _remove_cover(project["cover"])


def new_version(project: dict, name: str, notes: str, uploads: list, removed: set) -> None:
    last = latest(project["id"])
    old = last["files"] if last else []
    keep = [f for f in old if str(f["id"]) not in removed]
    if not uploads and len(keep) == len(old):
        raise Refused("proj.err_files")
    _check_room(project["owner_id"], uploads)
    _add_version(project["id"], _line(name, VERSION_MAX), (notes or "").strip()[:NOTES_MAX], uploads, keep)


def _remove_cover(rel: str) -> None:
    if rel.startswith("uploads/projet_u"):
        try:
            os.remove(os.path.join(UPLOAD_DIR, rel[len("uploads/"):]))
        except OSError:
            pass


def delete(project: dict) -> None:
    shas = [r["sha256"] for r in db.fetchall(
        "SELECT f.sha256 FROM project_files f JOIN project_versions v ON v.id=f.version_id WHERE v.project_id=?", (project["id"],))]
    with db.transaction():
        db.execute("DELETE FROM project_files WHERE version_id IN (SELECT id FROM project_versions WHERE project_id=?)",
                   (project["id"],), commit=False)
        for table in ("project_versions", "project_stars", "project_comments"):
            db.execute(f"DELETE FROM {table} WHERE project_id=?", (project["id"],), commit=False)
        db.execute("UPDATE projects SET copied_from=NULL WHERE copied_from=?", (project["id"],), commit=False)
        db.execute("DELETE FROM projects WHERE id=?", (project["id"],), commit=False)
    _sweep(shas)
    if project["cover"]:
        _remove_cover(project["cover"])


def delete_for_user(user_id: int) -> None:
    """Suppression de compte : ses projets, ses étoiles et ses questions."""
    for row in db.fetchall("SELECT * FROM projects WHERE owner_id=?", (user_id,)):
        delete(dict(row))
    db.execute("DELETE FROM project_stars WHERE user_id=?", (user_id,))
    db.execute("DELETE FROM project_comments WHERE user_id=?", (user_id,))


def may_copy(project: dict, user_id: int) -> bool:
    return project["owner_id"] != user_id and LICENCES[project["licence"]][2] and is_public(project)


def copy(project: dict, user_id: int) -> int:
    """Copie en brouillon chez un autre compte, avec la dernière version et le
    lien vers l'original. Les fichiers ne sont pas dupliqués sur le disque."""
    last = latest(project["id"])
    size = sum(f["size"] for f in last["files"]) if last else 0
    if used_bytes(user_id) + size > ACCOUNT_MB * 1024 * 1024:
        raise Refused("proj.err_quota", mb=ACCOUNT_MB)
    cover = ""
    if project["cover"]:
        src = os.path.join(UPLOAD_DIR, project["cover"][len("uploads/"):])
        cover = f"uploads/projet_u{user_id}_{hashlib.sha256(os.urandom(16)).hexdigest()[:12]}.{_ext(src)}"
        try:
            shutil.copyfile(src, os.path.join(UPLOAD_DIR, cover[len("uploads/"):]))
        except OSError:
            cover = ""
    pid = db.execute(
        "INSERT INTO projects (owner_id, title, summary, category, readme, licence, is_public, cover, copied_from) "
        "VALUES (?,?,?,?,?,?,0,?,?)",
        (user_id, project["title"], project["summary"], project["category"], project["readme"], project["licence"],
         cover, project["id"])).lastrowid
    if last:
        _add_version(pid, last["name"], "", [], last["files"])
    return pid


def toggle_star(project_id: int, user_id: int) -> bool:
    """True si l'étoile est mise, False si elle est retirée."""
    if db.execute("DELETE FROM project_stars WHERE project_id=? AND user_id=?", (project_id, user_id)).rowcount:
        return False
    db.execute("INSERT OR IGNORE INTO project_stars (project_id, user_id) VALUES (?, ?)", (project_id, user_id))
    return True


def add_comment(project: dict, user_id: int, body: str) -> Optional[int]:
    import services
    text = (body or "").strip()[:COMMENT_MAX]
    if not text or services.is_blocked_between(user_id, project["owner_id"]):
        return None
    return db.execute("INSERT INTO project_comments (project_id, user_id, body) VALUES (?, ?, ?)",
                      (project["id"], user_id, text)).lastrowid


def delete_comment(comment_id: int, user: dict) -> bool:
    """L'auteur de la question, le propriétaire du projet ou l'administrateur."""
    row = db.fetchone("SELECT c.user_id, p.owner_id FROM project_comments c JOIN projects p ON p.id=c.project_id WHERE c.id=?", (comment_id,))
    if not row or not (user["id"] in (row["user_id"], row["owner_id"]) or user.get("is_admin")):
        return False
    db.execute("DELETE FROM project_comments WHERE id=?", (comment_id,))
    return True


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------

_SELECT = ("SELECT p.*, u.full_name AS owner_name, u.username AS owner_username, u.avatar_path AS owner_avatar, u.country AS owner_country, "
           "(SELECT COUNT(*) FROM project_stars s WHERE s.project_id=p.id) AS stars, "
           "(SELECT COUNT(*) FROM projects c WHERE c.copied_from=p.id AND c.is_public=1 AND c.status='ok') AS copies "
           "FROM projects p JOIN users u ON u.id=p.owner_id ")
_OPEN = "p.is_public=1 AND p.status='ok' AND u.deleted_at IS NULL"


def get(project_id: int) -> Optional[dict]:
    row = db.fetchone(_SELECT + "WHERE p.id=? AND u.deleted_at IS NULL", (project_id,))
    return dict(row) if row else None


def is_public(project: Optional[dict]) -> bool:
    return bool(project) and bool(project["is_public"]) and project["status"] == "ok"


def _filters(category: str, text: str) -> tuple:
    q, args = " WHERE " + _OPEN, []
    if category in CATEGORIES:
        q += " AND p.category=?"
        args.append(category)
    for word in (text or "").split()[:5]:
        like = "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        q += " AND (p.title LIKE ? ESCAPE '\\' OR p.summary LIKE ? ESCAPE '\\' OR p.readme LIKE ? ESCAPE '\\')"
        args += [like] * 3
    return q, args


def count(category: str = "", text: str = "") -> int:
    q, args = _filters(category, text)
    return db.fetchone("SELECT COUNT(*) AS n FROM projects p JOIN users u ON u.id=p.owner_id" + q, args)["n"]


def explore(category: str = "", text: str = "", sort: str = "stars", limit: int = 24, offset: int = 0) -> list:
    q, args = _filters(category, text)
    order = "p.updated_at DESC" if sort == "recent" else "stars DESC, p.updated_at DESC"
    return [dict(r) for r in db.fetchall(_SELECT + q + f" ORDER BY {order}, p.id DESC LIMIT ? OFFSET ?", [*args, limit, offset])]


def of_user(user_id: int, public_only: bool = True) -> list:
    q = _SELECT + "WHERE p.owner_id=? AND u.deleted_at IS NULL" + (" AND p.is_public=1 AND p.status='ok'" if public_only else "")
    return [dict(r) for r in db.fetchall(q + " ORDER BY p.updated_at DESC, p.id DESC", (user_id,))]


def sitemap() -> list:
    return [dict(r) for r in db.fetchall(
        "SELECT p.id, p.updated_at AS lastmod FROM projects p JOIN users u ON u.id=p.owner_id WHERE " + _OPEN + " ORDER BY p.id")]


def _files(version_id: int) -> list:
    out = []
    for r in db.fetchall("SELECT * FROM project_files WHERE version_id=? ORDER BY name COLLATE NOCASE", (version_id,)):
        f, ext = dict(r), _ext(r["name"])
        f["ext"] = ext
        f["view"] = "image" if ext in IMAGES else "stl" if ext == "stl" else "text" if ext in TEXTS and f["size"] <= TEXT_VIEW_KB * 1024 else ""
        out.append(f)
    return out


def versions(project_id: int) -> list:
    """Les versions, la plus récente d'abord, chacune avec ce qui a changé."""
    rows = [dict(r) for r in db.fetchall("SELECT * FROM project_versions WHERE project_id=? ORDER BY number DESC", (project_id,))]
    for v in rows:
        v["files"] = _files(v["id"])
    for v, old in zip(rows, rows[1:] + [None]):
        before = {f["name"]: f for f in old["files"]} if old else {}
        after = {f["name"]: f for f in v["files"]}
        v["previous"] = old["name"] if old else ""
        v["added"] = [f for n, f in after.items() if n not in before] if old else []
        v["removed"] = [f for n, f in before.items() if n not in after]
        v["changed"] = [dict(f, before=before[n]["id"]) for n, f in after.items() if n in before and before[n]["sha256"] != f["sha256"]]
    return rows


def latest(project_id: int) -> Optional[dict]:
    row = db.fetchone("SELECT * FROM project_versions WHERE project_id=? ORDER BY number DESC LIMIT 1", (project_id,))
    return dict(row, files=_files(row["id"])) if row else None


def file_of(project_id: int, file_id: int) -> Optional[dict]:
    row = db.fetchone("SELECT f.*, v.name AS version FROM project_files f JOIN project_versions v ON v.id=f.version_id "
                      "WHERE f.id=? AND v.project_id=?", (file_id, project_id))
    return dict(row, ext=_ext(row["name"])) if row else None


def text_of(f: dict) -> str:
    if f["ext"] not in TEXTS or f["size"] > TEXT_VIEW_KB * 1024:
        return ""
    with open(blob_path(f["sha256"]), "rb") as fh:
        raw = fh.read()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def diff(old: dict, new: dict) -> list:
    """[(signe, ligne)] entre deux versions d'un fichier texte ; vide si illisible."""
    a, b = text_of(old), text_of(new)
    if not a or not b:
        return []
    out = []
    for line in difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=2):
        if line.startswith(("---", "+++")) and len(out) < 2:
            continue
        out.append((line[0] if line[:1] in "+-@" else " ", line[1:] if line[:1] in "+- " else line))
        if len(out) >= DIFF_LINES:
            break
    return out


def zip_of(version: dict):
    """Archive d'une version, sur le disque dès 5 Mo : la mémoire du serveur est comptée."""
    out = tempfile.SpooledTemporaryFile(max_size=5 * 1024 * 1024)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        for f in version["files"]:
            z.write(blob_path(f["sha256"]), f["name"])
    out.seek(0)
    return out


def comments(project_id: int) -> list:
    return [dict(r) for r in db.fetchall(
        "SELECT c.*, u.full_name, u.avatar_path, u.role FROM project_comments c JOIN users u ON u.id=c.user_id "
        "WHERE c.project_id=? AND u.deleted_at IS NULL ORDER BY c.id", (project_id,))]


def starred(project_id: int, user_id: int) -> bool:
    return bool(db.fetchone("SELECT 1 FROM project_stars WHERE project_id=? AND user_id=?", (project_id, user_id)))


def set_hidden(project_id: int, hidden: bool) -> bool:
    return db.execute("UPDATE projects SET status=? WHERE id=?", ("hidden" if hidden else "ok", project_id)).rowcount > 0


_md = None


def readme_html(text: str) -> str:
    """Présentation en Markdown : ni HTML ni image externe, titres sous ceux de la page, liens sans caution."""
    global _md
    if _md is None:
        from markdown_it import MarkdownIt
        _md = MarkdownIt("commonmark", {"html": False, "breaks": True}).enable("table").disable("image")

        def link_open(self, tokens, idx, options, env):
            tokens[idx].attrSet("rel", "nofollow ugc noopener")
            tokens[idx].attrSet("target", "_blank")
            return self.renderToken(tokens, idx, options, env)
        _md.add_render_rule("link_open", link_open)
    tokens = _md.parse(text or "")
    for tok in tokens:
        if tok.type in ("heading_open", "heading_close"):
            tok.tag = f"h{min(6, int(tok.tag[1]) + 2)}"
    return _md.renderer.render(tokens, _md.options, {})


# ---------------------------------------------------------------------------
# Logiciels libres de référence (chez eux, sur GitHub : nous ne copions rien)
# ---------------------------------------------------------------------------

REFERENCES = (
    ("ArduPilot/ardupilot", "software"), ("PX4/PX4-Autopilot", "software"), ("betaflight/betaflight", "software"),
    ("iNavFlight/inav", "software"), ("mavlink/qgroundcontrol", "ground"), ("ArduPilot/MissionPlanner", "ground"),
    ("EdgeTX/edgetx", "ground"), ("ExpressLRS/ExpressLRS", "ground"), ("OpenDroneMap/ODM", "software"),
    ("OpenDroneMap/WebODM", "software"), ("mavlink/MAVSDK", "software"), ("bitcraze/crazyflie-firmware", "multirotor"),
)


_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]")


def refresh_references() -> dict:
    """Étoiles, licence et description lues sur l'API publique de GitHub, la nuit. Une panne garde l'ancienne liste."""
    from concurrent.futures import ThreadPoolExecutor

    def read(repo: str) -> dict:
        req = urllib.request.Request("https://api.github.com/repos/" + repo,
                                     headers={"User-Agent": "drone-projects-index/1.0", "Accept": "application/vnd.github+json"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read(400_000))
        except Exception as exc:
            log.warning("référence %s : %s", repo, exc)
            return {}

    items = []
    with ThreadPoolExecutor(4) as pool:
        found = list(pool.map(read, [repo for repo, _ in REFERENCES]))
    for (repo, category), r in zip(REFERENCES, found):
        if not r.get("html_url"):
            continue
        lic = (r.get("license") or {}).get("spdx_id") or ""
        items.append({"name": r["name"], "owner": r["owner"]["login"], "url": r["html_url"], "category": category,
                      "stars": int(r["stargazers_count"]), "licence": "" if lic == "NOASSERTION" else lic,
                      "description": _line(_EMOJI.sub("", r.get("description") or ""), 160)})
    if len(items) < len(REFERENCES) // 2:
        return {"error": f"{len(items)} lus"}
    tmp = REFS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"date": date.today().isoformat(), "items": sorted(items, key=lambda i: -i["stars"])}, f, ensure_ascii=False)
    os.replace(tmp, REFS_FILE)
    return {"references": len(items)}


def references(category: str = "") -> dict:
    try:
        with open(REFS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {"date": "", "items": []}
    if category:
        data["items"] = [i for i in data["items"] if i["category"] == category]
    return data
