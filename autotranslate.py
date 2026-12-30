"""Traduction automatique des textes publics : missions ouvertes (titre,
description ; 2026-12-16, jamais les demandes privees ni les devis), titres des
réalisations (2026-10-22), présentation (bio) et forfaits (titre,
description, inclus ; 2026-12-07).

Le pilote nomme ses photos et vidéos dans sa langue (« toiture », « pont
Rem ») ; un visiteur qui lit le site dans une autre langue voit le titre
traduit (« paa », « daraja la Rem »), avec la mention « traduit
automatiquement » et l'original en infobulle. Galerie /realisations, accueil
et fiche du pilote.

Implémentation :
- MyMemory (Translated, Italie), gratuit, sans clé : 5 000 caractères par
  jour, 50 000 avec une adresse de contact (paramètre `de`, la même que le
  User-Agent du géocodage). Traduction machine seule (`onlyprivate=1` :
  sans clé, aucune mémoire partagée n'est consultée) : ces mémoires
  renvoient n'importe quoi, même notées 100 % (« Ua », une fleur, pour
  « photo » en swahili ; « Defi » en chinois ; « Disc. » pour « pont Rem »).
- Jamais d'appel réseau pendant l'affichage d'une page : la page lit le
  cache (table `text_translations`) et confie les titres manquants à un fil
  de fond ; les pages suivantes les montrent traduits. Seules les langues
  réellement visitées sont demandées, ce qui ménage le quota.
- Seul le texte du titre, déjà public, part chez MyMemory, depuis notre
  serveur : ni l'adresse IP du visiteur, ni son compte, ni le nom du pilote.
- Ne lève jamais : panne ou quota épuisé, le titre reste dans sa langue et
  le service se tait un moment (10 min, ou jusqu'au lendemain pour le quota).

Langue de l'original : celle du compte du pilote (users.lang), le français
sinon. `AUBEPILOT_AUTO_TRANSLATE=0` éteint tout (titres d'origine partout).

Le moteur lui-même est dans translate_provider.py (une seule fonction,
translate_text, choisie par AUBEPILOT_TRANSLATE_PROVIDER) : MyMemory
aujourd'hui, un moteur maison demain, sans toucher à ce module. Les textes
longs (bio, description) sont coupés en morceaux de quelques phrases
(CHUNK_BYTES, MyMemory refuse au-delà de 500 octets) ; chaque morceau a sa
ligne de cache, et le texte ne s'affiche traduit que quand tous ses morceaux
le sont.
"""
import logging
import re
import threading
import time
from collections import deque
from typing import Optional

import db
import i18n
import translate_provider
from config import AUTO_TRANSLATE_ENABLED

log = logging.getLogger("aubepilot.autotranslate")

ENABLED = AUTO_TRANSLATE_ENABLED
MIN_INTERVAL_S = 0.5          # un appel à la fois, une demi-seconde d'écart
MAX_LEN = translate_provider.MAX_LEN
CHUNK_BYTES = 450             # morceau envoyé au moteur (MyMemory : 500 octets au plus)

_lock = threading.Lock()      # protège tout ce qui suit
_queue: deque = deque()       # (src_lang, texte, lang) à traduire
_pending: set = set()         # les mêmes, pour ne pas les demander deux fois
_paused_until = 0.0
_worker: Optional[threading.Thread] = None

# Repris du module fournisseur (noms historiques, utilisés par les tests).
_Unavailable = translate_provider.Unavailable
_until_tomorrow = translate_provider.until_tomorrow
_tidy = translate_provider.tidy


def _fetch(text: str, src: str, lang: str) -> str:
    """Un appel au moteur de traduction (translate_provider.translate_text).
    Isolé pour être mocké en test. Retourne la traduction, '' quand le moteur
    n'en propose pas ; lève _Unavailable en cas de panne ou de quota."""
    return translate_provider.translate_text(text, src, lang)


# ---------------------------------------------------------------------------
# Découpage des textes longs
# ---------------------------------------------------------------------------

def _fits(s: str) -> bool:
    return len(s.encode("utf-8")) <= CHUNK_BYTES


def _hard_split(s: str) -> list:
    """Phrase trop longue : coupée entre les mots (et un mot géant, au
    caractère)."""
    out, cur = [], ""
    for w in s.split(" "):
        cand = f"{cur} {w}" if cur else w
        if _fits(cand):
            cur = cand
            continue
        if cur:
            out.append(cur)
        cur = w
        while not _fits(cur):
            i = CHUNK_BYTES // 4
            out.append(cur[:i])
            cur = cur[i:]
    if cur:
        out.append(cur)
    return out


def split_text(text: str) -> list:
    """[(est_texte, morceau)] : les morceaux à traduire (True), chacun de
    CHUNK_BYTES octets au plus, et ce qui les sépare (False : sauts de ligne,
    espaces), pour remonter le texte à l'identique."""
    tokens: list = []
    for part in re.split(r"(\n+)", text or ""):
        if not part:
            continue
        if part.startswith("\n"):
            tokens.append((False, part))
            continue
        core = part.strip()
        lead = part[:len(part) - len(part.lstrip())]
        trail = part[len(part.rstrip()):] if core else ""
        if lead:
            tokens.append((False, lead))
        if not core:
            continue
        if _fits(core):
            pieces = [core]
        else:
            pieces, cur = [], ""
            for sent in re.split(r"(?<=[.!?…。！？])\s+", core):
                cand = f"{cur} {sent}" if cur else sent
                if _fits(cand):
                    cur = cand
                    continue
                if cur:
                    pieces.append(cur)
                    cur = ""
                if _fits(sent):
                    cur = sent
                else:
                    pieces.extend(_hard_split(sent))
            if cur:
                pieces.append(cur)
        for i, piece in enumerate(pieces):
            if i:
                tokens.append((False, " "))
            tokens.append((True, piece))
        if trail:
            tokens.append((False, trail))
    return tokens


def _store(src: str, text: str, lang: str, out: str) -> None:
    """Met la traduction en cache ; l'original lui-même quand MyMemory n'a
    rien, pour ne pas le redemander à chaque page."""
    try:
        with db.standalone() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO text_translations (src_lang, src_text, lang, text) "
                "VALUES (?, ?, ?, ?)", (src, text, lang, out or text),
            )
    except Exception as exc:
        log.warning("traduction non mise en cache : %s", exc)


def _drain() -> None:
    """Fil de fond : traduit la file un titre à la fois, puis fait le ménage
    (un titre supprimé pendant sa traduction) et s'arrête."""
    global _paused_until, _worker
    while True:
        with _lock:
            job = _queue.popleft() if _queue else None
            if job is None:
                _worker = None            # une demande arrivée pendant le ménage relance un fil
        if job is None:
            try:
                with db.standalone() as conn:
                    _prune_with(conn)
            except Exception as exc:
                log.warning("ménage du cache de traduction : %s", exc)
            return
        src, text, lang = job
        try:
            out = _fetch(text, src, lang)
        except _Unavailable as exc:
            with _lock:
                _paused_until = time.time() + exc.pause
                _queue.clear()
                _pending.clear()
            return
        except Exception as exc:          # jamais de fil mort en silence
            log.warning("traduction de %r en %s : %s", text, lang, exc)
            out = ""
        _store(src, text, lang, out)
        with _lock:
            _pending.discard(job)
        time.sleep(MIN_INTERVAL_S)


def _start() -> None:
    """Lance le fil de fond s'il ne tourne pas déjà (appelé sous _lock)."""
    global _worker
    if _worker is None or not _worker.is_alive():
        _worker = threading.Thread(target=_drain, name="autotranslate", daemon=True)
        _worker.start()


def _schedule(pairs: set, lang: str) -> None:
    with _lock:
        if time.time() < _paused_until:
            return
        for src, text in pairs:
            job = (src, text, lang)
            if job not in _pending:
                _pending.add(job)
                _queue.append(job)
        if _queue:
            _start()


def _cached(texts: set, lang: str) -> dict:
    """{(src_lang, texte): traduction} déjà en cache pour `lang`."""
    originals = sorted({t for _, t in texts})
    if not originals:
        return {}
    try:
        rows = db.fetchall(
            f"SELECT src_lang, src_text, text FROM text_translations "
            f"WHERE lang=? AND src_text IN ({','.join('?' * len(originals))})", [lang, *originals],
        )
    except Exception as exc:              # table absente (migration pas passée)
        log.warning("cache de traduction illisible : %s", exc)
        return {}
    return {(r["src_lang"], r["src_text"]): r["text"] for r in rows}


def localize_titles(items: list, lang: str, src_lang: Optional[str] = None) -> list:
    """Pose sur chaque pièce de portfolio `title_shown` (le titre dans la
    langue de la page quand il est traduit, sinon l'original), `title_lang`
    (la langue de ce texte, pour l'attribut lang), `src_lang` (celle du
    pilote) et `title_original` (l'original, seulement s'il est traduit).
    La langue du pilote vient de `it['src_lang']`, sinon de `src_lang`."""
    wanted = []
    for it in items:
        title = (it.get("title") or "").strip()
        src = it.get("src_lang") or src_lang
        src = src if src in i18n.SUPPORTED else i18n.DEFAULT
        it.update(title_shown=title, title_lang=src, src_lang=src, title_original="")
        if title and ENABLED and lang in i18n.SUPPORTED and lang != src:
            wanted.append(it)
    if not wanted:
        return items
    found = _cached({(it["src_lang"], it["title_shown"]) for it in wanted}, lang)
    missing = set()
    for it in wanted:
        key = (it["src_lang"], it["title_shown"])
        out = found.get(key)
        if out is None:
            missing.add(key)
        elif out != key[1]:
            it.update(title_shown=out, title_lang=lang, title_original=key[1])
    if missing:
        _schedule(missing, lang)
    return items


def localize_fields(objs: list, fields: tuple, lang: str, src_lang: Optional[str] = None) -> list:
    """Textes longs (bio, forfaits) : pose sur chaque objet, pour chaque champ
    `f`, `f + '_tr'` = {text, lang, original, src} : le texte dans la langue de la
    page s'il est traduit (tous ses morceaux en cache), sinon l'original ;
    `lang` pour l'attribut lang ; `original` seulement s'il est traduit. La
    langue du pilote vient de `o['src_lang']`, sinon de `src_lang`. Jamais
    d'appel réseau : les morceaux manquants partent au fil de fond."""
    jobs = []
    for o in objs:
        src = o.get("src_lang") or src_lang
        src = src if src in i18n.SUPPORTED else i18n.DEFAULT
        for f in fields:
            raw = o.get(f) or ""
            o[f + "_tr"] = {"text": raw, "lang": src, "original": "", "src": src}
            if raw.strip() and ENABLED and lang in i18n.SUPPORTED and lang != src:
                jobs.append((o, f, raw, src, split_text(raw)))
    if not jobs:
        return objs
    keys = {(src, piece) for *_, src, tokens in jobs for is_text, piece in tokens if is_text}
    found = _cached(keys, lang)
    missing = keys - set(found)
    for o, f, raw, src, tokens in jobs:
        if any(is_text and (src, piece) not in found for is_text, piece in tokens):
            continue
        out = "".join(found[(src, piece)] if is_text else piece for is_text, piece in tokens)
        if out.strip() != raw.strip():
            o[f + "_tr"] = {"text": out, "lang": lang, "original": raw, "src": src}
    if missing:
        _schedule(missing, lang)
    return objs


def _with_client_lang(missions: list) -> None:
    """Pose `src_lang` (langue du compte du client) sur chaque mission."""
    ids = sorted({m["client_user_id"] for m in missions})
    rows = db.fetchall(
        f"SELECT id, lang FROM users WHERE id IN ({','.join('?' * len(ids))})", ids) if ids else []
    langs = {r["id"]: r["lang"] for r in rows}
    for m in missions:
        m["src_lang"] = langs.get(m["client_user_id"])


def localize_missions(missions: list, lang: str) -> list:
    """Titre et description des missions OUVERTES A TOUS dans la langue de la
    page (`title_tr`, `description_tr`, cf. localize_fields). Une demande
    privee n'est jamais envoyee au moteur : son texte reste tel quel."""
    _with_client_lang(missions)
    localize_fields([m for m in missions if not m.get("is_private")], ("title", "description"), lang)
    for m in missions:
        for f in ("title", "description"):
            m.setdefault(f + "_tr", {"text": m.get(f) or "", "lang": m["src_lang"] or i18n.DEFAULT,
                                     "original": "", "src": m["src_lang"] or i18n.DEFAULT})
    return missions


WARM_MAX_CHARS = 15000        # au plus un tiers du quota du jour par mission


def warm_mission(mission: dict) -> None:
    """A la publication d'une mission ouverte : demande d'avance ses
    traductions, pour que le premier visiteur de chaque pays la lise deja dans
    sa langue. Trop longue pour toutes les langues : les premieres
    d'i18n.SUPPORTED seulement, les autres a la premiere visite."""
    if mission.get("is_private"):
        return
    size = max(1, len(mission.get("title") or "") + len(mission.get("description") or ""))
    for lang in list(i18n.SUPPORTED)[:max(1, WARM_MAX_CHARS // size)]:
        localize_missions([dict(mission)], lang)


def _live_sources(conn) -> set:
    """Tous les textes d'origine encore publiés, tels qu'ils sont envoyés au
    moteur : titres des réalisations, morceaux des bios et des forfaits."""
    live = {r[0] for r in conn.execute(
        "SELECT title FROM pilot_portfolio_items WHERE title IS NOT NULL").fetchall()}
    longs = [r[0] for r in conn.execute(
        "SELECT bio FROM users WHERE bio IS NOT NULL AND bio <> '' AND deleted_at IS NULL").fetchall()]
    # Titre d'album : envoyé d'un bloc comme un titre de réalisation ; description : par morceaux.
    for r in conn.execute("SELECT title, description FROM portfolio_albums").fetchall():
        live.add(r[0])
        longs.extend(x for x in r[1:] if x)
    for r in conn.execute("SELECT title, description, deliverables FROM pilot_packages").fetchall():
        longs.extend(x for x in r if x)
    for r in conn.execute("SELECT title, description FROM missions WHERE is_private=0").fetchall():
        longs.extend(x for x in r if x)
    for text in longs:
        live.update(piece for is_text, piece in split_text(text) if is_text)
    return live


def _prune_with(conn) -> None:
    live = _live_sources(conn)
    stale = [r[0] for r in conn.execute("SELECT DISTINCT src_text FROM text_translations").fetchall()
             if r[0] not in live]
    for i in range(0, len(stale), 500):
        part = stale[i:i + 500]
        conn.execute(f"DELETE FROM text_translations WHERE src_text IN ({','.join('?' * len(part))})", part)


def prune() -> None:
    """Oublie les traductions des textes qui n'existent plus (pièce ou forfait
    supprimé, titre ou bio modifié, compte effacé) : rien ne survit à
    l'original."""
    try:
        conn = db.get_db()          # la connexion de la requête, comme db.execute
        _prune_with(conn)
        conn.commit()
    except Exception as exc:
        log.warning("ménage du cache de traduction : %s", exc)
