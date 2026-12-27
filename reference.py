"""La « référence du pilote » : ce que le pilote emporte hors d'AubePilot.

- badge_svg()   : badge à coller sur son site ou dans sa signature de courriel
                  (« Pilote vérifié » + brevet / assurance contrôlés), image SVG
                  qui se met à jour seule puisqu'elle est servie par le site ;
- qr_svg/png()  : QR code vers sa fiche publique (cartes, véhicule, rapports) ;
- cv_pdf()      : CV d'une page en PDF (brevets, assurance, aéronefs,
                  spécialités, réalisations, avis) avec un QR code vers la fiche ;
- expiry_reminders_due() : brevets et attestations qui expirent dans 30 ou
                  7 jours, pour le courriel de rappel (scripts/remind_expiries.py).

Tout ce qui sort d'ici est déjà public sur la fiche (/pilotes/<id>) : aucun
courriel, téléphone ni justificatif. Reportlab seulement, aucune dépendance
de plus (le QR vient de reportlab.graphics.barcode.qrencoder).
"""
from __future__ import annotations

import os
import re
from datetime import date, timedelta
from io import BytesIO
from typing import Optional
from xml.sax.saxutils import escape

import i18n

HERE = os.path.dirname(os.path.abspath(__file__))
_FONT_DIRS = (os.path.join(HERE, "pdf_fonts"), "/usr/share/fonts/truetype/dejavu")

# Langues dont l'écriture se rend correctement dans le PDF (DejaVu Sans, sans
# mise en forme contextuelle ni sens de droite à gauche). Les autres
# (arabe, hindi, chinois...) reçoivent le CV en anglais.
PDF_LANGS = ("fr", "en", "es", "ru", "uk", "tr", "pt", "de", "vi", "id", "it", "sw", "tl",
             "pl", "nl", "el", "ro", "sv", "cs", "hu", "da", "fi", "nb", "sk", "bg", "hr",
             "sl", "lt", "lv", "et", "ha",
             # 2026-12-11 : latin, cyrillique, géorgien (tools/audit_polices_pdf.py le contrôle)
             "sr", "ms", "ca", "sq", "mk", "is", "af", "kk", "ka",
             "mn", "tg", "ky", "tk", "az", "uz", "hy",
             # 2026-12-27 : yoruba, igbo, somali, zoulou (latin)
             "yo", "ig", "so", "zu")


def _upper(text: str, lang: str) -> str:
    """Titre en capitales, sauf là où cela trahit la langue : l'allemand garde
    ses majuscules de noms, et le géorgien n'a pas de capitales d'usage
    (str.upper() donne du mtavruli, que les polices n'ont pas : des carrés)."""
    return text if lang in ("de", "ka") else text.upper()

REMINDER_DAYS = (30, 7)
Q = {"\"": "&quot;"}


def _t(key: str, lang: str, **kw) -> str:
    return i18n.t(key, lang=lang, **kw)


def badge_lang(requested: Optional[str], fallback: Optional[str]) -> str:
    for code in (requested, fallback, "en"):
        if code and code in i18n.SUPPORTED:
            return code
    return "en"


def pdf_lang(requested: Optional[str]) -> str:
    return requested if requested in PDF_LANGS else "en"


def profile_url(base: str, user_id: int, src: str = "") -> str:
    url = f"{base.rstrip('/')}/pilotes/{int(user_id)}"
    return url + (f"?src={src}" if src else "")


def trust(profile: dict, insurance: dict) -> dict:
    """Ce que le badge et le CV affirment, d'après les contrôles faits."""
    certs = profile.get("certifications") or []
    licence_ok = any(c.get("is_verified") and not c.get("is_expired") for c in certs)
    return {
        "licence": licence_ok,
        "insured": bool((insurance or {}).get("is_valid")),
        "verified": bool(profile.get("is_verified")) or licence_ok,
    }


# ---------------------------------------------------------------------------
# Badge SVG
# ---------------------------------------------------------------------------

def _logo_inner() -> str:
    try:
        with open(os.path.join(HERE, "static", "brand", "logo-mark.svg"), encoding="utf-8") as f:
            raw = f.read()
    except OSError:
        return ""
    m = re.search(r"<svg[^>]*>(.*)</svg>", raw, re.S)
    # Préfixe des id : deux badges sur la même page ne doivent pas se mélanger.
    inner = m.group(1) if m else ""
    for ident in set(re.findall(r'id="([^"]+)"', inner)):
        inner = inner.replace(f'id="{ident}"', f'id="apb-{ident}"')
        inner = inner.replace(f"#{ident}", f"#apb-{ident}")
    return inner


def _text_width(text: str, size: float) -> float:
    """Largeur approchée : les écritures larges (CJK, hangul) comptent double."""
    wide = sum(1 for ch in text if ord(ch) >= 0x2E80)
    return (len(text) - wide) * size * 0.58 + wide * size * 1.0


def badge_svg(profile: dict, insurance: dict, lang: str) -> str:
    tr = trust(profile, insurance)
    name = (profile.get("full_name") or "").strip()[:40]
    title = _t("ref.badge_verified" if tr["verified"] else "ref.badge_member", lang)
    checks = []
    if tr["licence"]:
        checks.append("✓ " + _t("ref.badge_licence", lang))
    if tr["insured"]:
        checks.append("✓ " + _t("ref.badge_insured", lang))
    line3 = "  ·  ".join(checks) or "pilot.aubeetoilee.com"
    accent = "#1e6f5e" if tr["verified"] else "#082744"
    width = int(max(240, 76 + max(_text_width(title, 11) * 1.15, _text_width(name, 15),
                                  _text_width(line3, 11)) + 18))
    height = 72
    rtl = i18n.lang_dir(lang) == "rtl"
    x = width - 76 if rtl else 76
    # Avec direction="rtl", « start » est le bord droit : le texte part de x vers la gauche.
    anchor = "start"
    logo_x = width - 62 if rtl else 10
    font = "-apple-system,'Segoe UI',Helvetica,Arial,sans-serif"
    direction = ' direction="rtl"' if rtl else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title, Q)}: {escape(name, Q)}">'
        f'<title>{escape(title)}: {escape(name)} · AubePilot</title>'
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10" fill="#ffffff" stroke="#d9d4c7"/>'
        f'<rect x="{0 if not rtl else width - 4}" y="0" width="4" height="{height}" rx="2" fill="{accent}"/>'
        f'<svg x="{logo_x}" y="10" width="52" height="52" viewBox="0 0 256 256">{_logo_inner()}</svg>'
        f'<g font-family="{font}" text-anchor="{anchor}"{direction}>'
        f'<text x="{x}" y="23" font-size="11" font-weight="700" fill="{accent}" letter-spacing="0.06em">'
        f'{escape(_upper(title, lang))}</text>'
        f'<text x="{x}" y="43" font-size="15" font-weight="700" fill="#15181f">{escape(name)}</text>'
        f'<text x="{x}" y="61" font-size="11" fill="#3b414e" xml:space="preserve">{escape(line3)}</text>'
        f'</g></svg>'
    )


def badge_png(profile: dict, insurance: dict, lang: str, scale: int = 2) -> bytes:
    """Le meme badge en PNG : Gmail et Outlook n'affichent pas le SVG dans une
    signature. Dessine avec DejaVu ; les ecritures qu'elle ne sait pas
    composer (arabe, hindi, chinois...) passent en anglais, comme le CV."""
    from PIL import Image, ImageDraw, ImageFont
    lang = pdf_lang(lang)
    tr = trust(profile, insurance)
    name = (profile.get("full_name") or "").strip()[:40]
    title = _t("ref.badge_verified" if tr["verified"] else "ref.badge_member", lang)
    title = _upper(title, lang)
    checks = [("✓ " + _t(k, lang)) for k, ok in (("ref.badge_licence", tr["licence"]),
                                                  ("ref.badge_insured", tr["insured"])) if ok]
    line3 = "  ·  ".join(checks) or "pilot.aubeetoilee.com"
    accent = (0x1e, 0x6f, 0x5e) if tr["verified"] else (0x08, 0x27, 0x44)

    def font(bold, size):
        for d in _FONT_DIRS:
            path = os.path.join(d, "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")
            if os.path.exists(path):
                return ImageFont.truetype(path, size * scale)
        return ImageFont.load_default()

    f_title, f_name, f_line = font(True, 10), font(True, 15), font(False, 10)
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    text_w = max(probe.textlength(title, font=f_title), probe.textlength(name, font=f_name),
                 probe.textlength(line3, font=f_line)) / scale
    w, h = int(max(240, 76 + text_w + 18)), 72
    img = Image.new("RGB", (w * scale, h * scale), "white")
    d = ImageDraw.Draw(img)
    # Fond de la couleur d'accent, puis carte blanche decalee de 4 px : le
    # liseré gauche suit l'arrondi des coins.
    d.rounded_rectangle((0, 0, w * scale - 1, h * scale - 1), radius=10 * scale, fill=accent)
    d.rounded_rectangle((4 * scale, 0, w * scale - 1, h * scale - 1), radius=10 * scale,
                        fill="white", outline=(0xd9, 0xd4, 0xc7), width=scale)
    try:
        with Image.open(os.path.join(HERE, "static", "brand", "logo-mark-512.png")) as logo:
            logo = logo.convert("RGBA").resize((52 * scale, 52 * scale), Image.Resampling.LANCZOS)
            img.paste(logo, (10 * scale, 10 * scale), logo)
    except OSError:
        pass
    x = 76 * scale
    d.text((x, 13 * scale), title, font=f_title, fill=accent)
    d.text((x, 28 * scale), name, font=f_name, fill=(0x15, 0x18, 0x1f))
    d.text((x, 50 * scale), line3, font=f_line, fill=(0x3b, 0x41, 0x4e))
    out = BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


def linkedin_add_url(profile: dict, base_url: str, lang: str) -> str:
    """Lien « Ajouter a mon profil » de LinkedIn : inscrit « Pilote verifie »
    delivre par AubePilot dans Licences et certifications, avec la fiche
    comme adresse de verification (date = premiere verification)."""
    from urllib.parse import urlencode
    issued = ""
    for c in profile.get("certifications") or []:
        if c.get("is_verified") and c.get("reviewed_at"):
            stamp = str(c["reviewed_at"])[:7]
            issued = min(issued, stamp) if issued else stamp
    params = {"startTask": "CERTIFICATION_NAME",
              "name": _t("ref.badge_verified", lang),
              "organizationName": "AubePilot",
              "certUrl": profile_url(base_url, profile["id"], "linkedin"),
              "certId": f"AP-{int(profile.get('pilot_no') or profile['id'])}"}
    if issued:
        params["issueYear"], params["issueMonth"] = issued[:4], str(int(issued[5:7]))
    return "https://www.linkedin.com/profile/add?" + urlencode(params)


# ---------------------------------------------------------------------------
# QR code
# ---------------------------------------------------------------------------

def _qr_matrix(data: str) -> list:
    from reportlab.graphics.barcode import qrencoder
    qr = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.M)
    qr.addData(data)
    qr.make()
    n = qr.getModuleCount()
    return [[bool(qr.isDark(r, c)) for c in range(n)] for r in range(n)]


def qr_svg(data: str, module: int = 8, border: int = 4) -> str:
    m = _qr_matrix(data)
    n = len(m)
    size = (n + 2 * border) * module
    path = "".join(
        f"M{(c + border) * module} {(r + border) * module}h{module}v{module}h-{module}z"
        for r in range(n) for c in range(n) if m[r][c]
    )
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
            f'viewBox="0 0 {size} {size}" shape-rendering="crispEdges">'
            f'<rect width="{size}" height="{size}" fill="#fff"/>'
            f'<path d="{path}" fill="#000"/></svg>')


def qr_png(data: str, module: int = 16, border: int = 4) -> bytes:
    from PIL import Image
    m = _qr_matrix(data)
    n = len(m)
    img = Image.new("1", (n + 2 * border, n + 2 * border), 1)
    for r in range(n):
        for c in range(n):
            if m[r][c]:
                img.putpixel((c + border, r + border), 0)
    side = (n + 2 * border) * module
    img = img.resize((side, side), Image.Resampling.NEAREST)
    out = BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


# ---------------------------------------------------------------------------
# CV PDF
# ---------------------------------------------------------------------------

_FONTS = None


def _fonts() -> tuple:
    """(normale, grasse) : DejaVu si disponible (accents d'Europe centrale,
    grec, cyrillique), sinon Helvetica."""
    global _FONTS
    if _FONTS:
        return _FONTS
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    for d in _FONT_DIRS:
        reg, bold = os.path.join(d, "DejaVuSans.ttf"), os.path.join(d, "DejaVuSans-Bold.ttf")
        if os.path.exists(reg) and os.path.exists(bold):
            try:
                pdfmetrics.registerFont(TTFont("APSans", reg))
                pdfmetrics.registerFont(TTFont("APSans-Bold", bold))
                _FONTS = ("APSans", "APSans-Bold")
                return _FONTS
            except Exception:  # police illisible : on tente le dossier suivant
                continue
    _FONTS = ("Helvetica", "Helvetica-Bold")
    return _FONTS


def _qr_flowable(data: str, size_mm: float = 30):
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    from reportlab.lib.units import mm
    w = QrCodeWidget(data)
    x0, y0, x1, y1 = w.getBounds()
    s = size_mm * mm
    d = Drawing(s, s, transform=[s / (x1 - x0), 0, 0, s / (y1 - y0), 0, 0])
    d.add(w)
    return d


def _avatar_flowable(profile: dict, upload_dir: Optional[str], size_mm: float = 26):
    from reportlab.lib.units import mm
    from reportlab.platypus import Image
    rel = (profile.get("avatar_path") or "").strip()
    if not upload_dir or not rel.startswith("uploads/"):
        return None
    path = os.path.join(upload_dir, rel[len("uploads/"):])
    if not os.path.exists(path):
        return None
    try:
        from PIL import Image as PILImage
        with PILImage.open(path) as im:
            im = im.convert("RGB")
            side = min(im.size)
            left, top = (im.width - side) // 2, (im.height - side) // 2
            im = im.crop((left, top, left + side, top + side)).resize((300, 300))
            buf = BytesIO()
            im.save(buf, "JPEG", quality=85)
        buf.seek(0)
        return Image(buf, width=size_mm * mm, height=size_mm * mm)
    except Exception:
        return None


def cv_pdf(profile: dict, insurance: dict, *, lang: str, base_url: str,
           mission_label=None, drone_label=None, auth_label=None,
           portfolio_titles: Optional[list] = None, today: Optional[date] = None,
           upload_dir: Optional[str] = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    reg, bold = _fonts()
    ink, muted, accent, ok = (colors.HexColor(c) for c in ("#15181f", "#5a6170", "#b87519", "#1e6f5e"))
    st = {
        "name": ParagraphStyle("n", fontName=bold, fontSize=20, leading=24, textColor=ink),
        "sub": ParagraphStyle("s", fontName=reg, fontSize=10.5, leading=14, textColor=muted),
        "eyebrow": ParagraphStyle("e", fontName=bold, fontSize=8, leading=10, textColor=accent),
        "h": ParagraphStyle("h", fontName=bold, fontSize=10, leading=13, textColor=accent,
                            spaceBefore=10, spaceAfter=3),
        "p": ParagraphStyle("p", fontName=reg, fontSize=9.5, leading=13, textColor=ink),
        "small": ParagraphStyle("sm", fontName=reg, fontSize=7.5, leading=10, textColor=muted),
        "ok": ParagraphStyle("ok", fontName=bold, fontSize=9.5, leading=13, textColor=ok),
    }
    e = lambda s: escape(str(s or ""))  # noqa: E731
    mission_label = mission_label or (lambda c: c)
    drone_label = drone_label or (lambda c: c)
    auth_label = auth_label or (lambda c: c)
    tr = trust(profile, insurance)
    url = profile_url(base_url, profile["id"])
    verified_word = _t("tpl.verifie", lang)

    story = []
    # En-tête : photo · nom et accroche · QR
    head = [
        Paragraph(e(_upper(_t("ref.cv_title", lang), lang)), st["eyebrow"]),
        Spacer(1, 3),
        Paragraph(e(profile.get("full_name")), st["name"]),
    ]
    business = (profile.get("business_name") or "").strip()
    if business and business.lower() != (profile.get("full_name") or "").strip().lower():
        head.append(Paragraph(e(business), st["sub"]))
    if profile.get("headline"):
        head.append(Paragraph(e(profile["headline"]), st["sub"]))
    place = ", ".join(x for x in (profile.get("city"), i18n.country_name(profile.get("country") or "", lang)) if x)
    if place:
        head.append(Paragraph(e(place), st["sub"]))
    if tr["verified"]:
        head.append(Spacer(1, 3))
        head.append(Paragraph("✓ " + e(_t("ref.badge_verified", lang)), st["ok"]))
    qr_cell = [_qr_flowable(profile_url(base_url, profile["id"], "cv"), 28),
               Paragraph(e(url.replace("https://", "")), st["small"])]
    avatar = _avatar_flowable(profile, upload_dir)
    cols = ([avatar] if avatar else []) + [head, qr_cell]
    widths = ([30 * mm] if avatar else []) + [None, 34 * mm]
    t = Table([cols], colWidths=widths)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-2, -1), 8)]))
    story += [t, Spacer(1, 6)]

    def section(title: str, rows: list):
        if not rows:
            return
        story.append(Paragraph(e(title), st["h"]))
        for r in rows:
            story.append(Paragraph(r, st["p"]))

    # Vérifications
    ver = []
    ver.append(("✓ " if tr["licence"] else "– ") + e(_t("ref.badge_licence", lang)))
    ver.append(("✓ " if tr["insured"] else "– ") + e(_t("ref.badge_insured", lang)))
    section(_t("ref.cv_verifications", lang), ["  ·  ".join(ver)])

    # Brevets
    rows = []
    for c in profile.get("certifications") or []:
        bits = [f"<b>{e(c.get('title'))}</b>", e(auth_label(c.get("authority") or ""))]
        if c.get("reference"):
            bits.append(f"{e(_t('tpl.n', lang))} {e(c['reference'])}")
        if c.get("expires_at"):
            bits.append(f"{e(_t('tpl.jusqu_au', lang))} {e(str(c['expires_at'])[:10])}")
        if c.get("is_expired"):
            status = _t("tpl.expire_2", lang)
        elif c.get("is_verified"):
            status = "✓ " + verified_word
        else:
            status = _t("ref.cv_declared", lang)
        rows.append(" · ".join(b for b in bits if b) + f" — <i>{e(status)}</i>")
    section(_t("tpl.brevets", lang), rows)

    # Assurance
    ins = insurance or {}
    if ins.get("declared") or ins.get("status") not in (None, "none"):
        bits = [e(profile.get("insurance_company") or "")]
        if profile.get("insurance_expires_at"):
            bits.append(f"{e(_t('tpl.jusqu_au', lang))} {e(str(profile['insurance_expires_at'])[:10])}")
        status = ("✓ " + verified_word if ins.get("is_valid")
                  else _t("tpl.expire_2", lang) if ins.get("is_expired") and ins.get("status") == "verified"
                  else _t("ref.cv_declared", lang))
        section(_t("tpl.assurance_rc_pro", lang),
                [" · ".join(b for b in bits if b) + f" — <i>{e(status)}</i>"])

    # Expérience
    colon = "\u00a0: " if lang == "fr" else ": "
    exp = []
    if profile.get("years_experience"):
        exp.append(f"{e(_t('tpl.annees_d_experience', lang))}{colon}<b>{int(profile['years_experience'])}</b>")
    if profile.get("languages"):
        exp.append(f"{e(_t('tpl.langues', lang))}{colon}{e(profile['languages'])}")
    if profile.get("travel_radius_km"):
        exp.append(f"{e(_t('tpl.rayon', lang))}{colon}{int(profile['travel_radius_km'])} km")
    rating = profile.get("rating") or {}
    if rating.get("count"):
        exp.append(e(_t("ref.cv_reviews", lang, avg=f"{rating['avg']:.1f}", n=rating["count"])))
    section(_t("tpl.experience", lang), exp)

    # Spécialités
    specs = [mission_label(s) for s in (profile.get("specialties") or [])]
    if specs:
        section(_t("tpl.specialites", lang), [e(" · ".join(specs))])

    # Aéronefs
    drones = []
    for d in profile.get("drones") or []:
        label = " ".join(x for x in (d.get("brand"), d.get("model")) if x) or drone_label(d.get("category") or "")
        # Les categories d'appareil ne sont libellees qu'en francais (config).
        extra = (drone_label(d.get("category") or "")
                 if lang == "fr" and (d.get("brand") or d.get("model")) else "")
        drones.append(e(label) + (f" <font color='#5a6170'>({e(extra)})</font>" if extra else ""))
    if drones:
        section(_t("tpl.aeronefs", lang), [e(" · ").join(drones)])

    # Réalisations
    titles = [x for x in (portfolio_titles or []) if x][:8]
    if titles:
        section(_t("gallery.nav", lang), [e(" · ".join(titles))])

    # Bio (coupée : une page)
    bio = re.sub(r"\s+", " ", profile.get("bio") or "").strip()
    if bio:
        story.append(Spacer(1, 4))
        story.append(Paragraph(e(bio[:900] + ("…" if len(bio) > 900 else "")), st["p"]))

    story.append(Spacer(1, 10))
    day = (today or date.today()).isoformat()
    story.append(Paragraph(e(_t("ref.cv_footer", lang, date=day, url=url)), st["small"]))

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=14 * mm, bottomMargin=12 * mm,
                            title=f"{profile.get('full_name') or ''} · AubePilot",
                            author="AubePilot", lang=lang)
    doc.build(story)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Rappels d'échéance
# ---------------------------------------------------------------------------

def reminder_step(expires_at, today: Optional[date] = None) -> Optional[int]:
    """30 ou 7 si l'échéance tombe dans 30 ou 7 jours (au jour près, avec un
    jour de rattrapage si la minuterie a sauté une nuit), sinon None."""
    raw = str(expires_at or "").strip()[:10]
    try:
        exp = date.fromisoformat(raw)
    except ValueError:
        return None
    left = (exp - (today or date.today())).days
    for step in REMINDER_DAYS:
        if step - 1 <= left <= step:
            return step
    return None


def expiry_reminders_due(today: Optional[date] = None) -> list:
    """[{user, kind: 'cert'|'insurance', ref_id, title, expires_at, step}] à
    envoyer aujourd'hui, sans ceux déjà envoyés (table expiry_reminders)."""
    import db
    today = today or date.today()
    lo, hi = (today + timedelta(days=6)).isoformat(), (today + timedelta(days=30)).isoformat()
    out = []
    certs = db.fetchall(
        "SELECT c.id, c.title, c.authority, c.expires_at, u.id AS uid, u.email, u.full_name "
        "FROM pilot_certifications c JOIN users u ON u.id = c.pilot_user_id "
        "WHERE u.deleted_at IS NULL AND c.review_status != 'rejected' "
        "AND substr(c.expires_at, 1, 10) BETWEEN ? AND ?", (lo, hi))
    for r in certs:
        step = reminder_step(r["expires_at"], today)
        if step:
            out.append({"user": {"id": r["uid"], "email": r["email"], "full_name": r["full_name"]},
                        "kind": "cert", "ref_id": r["id"],
                        "title": " ".join(x for x in (r["authority"], r["title"]) if x),
                        "expires_at": str(r["expires_at"])[:10], "step": step})
    ins = db.fetchall(
        "SELECT p.user_id AS uid, p.insurance_company, p.insurance_expires_at, u.email, u.full_name "
        "FROM pilot_profiles p JOIN users u ON u.id = p.user_id "
        "WHERE u.deleted_at IS NULL AND p.insurance_status IN ('verified', 'pending') "
        "AND substr(p.insurance_expires_at, 1, 10) BETWEEN ? AND ?", (lo, hi))
    for r in ins:
        step = reminder_step(r["insurance_expires_at"], today)
        if step:
            out.append({"user": {"id": r["uid"], "email": r["email"], "full_name": r["full_name"]},
                        "kind": "insurance", "ref_id": r["uid"],
                        "title": r["insurance_company"] or "",
                        "expires_at": str(r["insurance_expires_at"])[:10], "step": step})
    sent = {(r["kind"], r["ref_id"], r["expires_at"], r["step"]) for r in db.fetchall(
        "SELECT kind, ref_id, expires_at, step FROM expiry_reminders")}
    return [x for x in out if (x["kind"], x["ref_id"], x["expires_at"], x["step"]) not in sent]


def mark_reminder_sent(item: dict) -> None:
    import db
    db.execute("INSERT OR IGNORE INTO expiry_reminders(kind, ref_id, expires_at, step, user_id) "
               "VALUES(?, ?, ?, ?, ?)",
               (item["kind"], item["ref_id"], item["expires_at"], item["step"], item["user"]["id"]))
