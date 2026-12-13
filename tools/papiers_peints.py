#!/usr/bin/env python3
"""Images toutes faites pour les fiches pilotes : couvertures paysage et avatars.

Mode d'emploi :
    python3 tools/papiers_peints.py
Écrit les SVG dans static/img/preset/couvertures/ (1920x600) et
static/img/preset/avatars/ (256x256). Tirages aléatoires à graine fixe :
relancer donne exactement les mêmes fichiers. Ne pas retoucher les SVG à la
main ; changer ce script puis le relancer.

La liste des noms (COVERS, AVATARS) est relue par presets.py : un nom ajouté
ici devient choisissable dans l'espace pilote après relance du script.
"""
import math
import os
import random

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "static", "img", "preset")
W, H = 1920, 600


def _ridge(rng, base, amp, step=40, rough=0.5, w=W, h=H):
    """Ligne de crête : bruit lissé, retourne un chemin fermé vers le bas."""
    pts, y = [], base
    for x in range(0, w + step, step):
        y += rng.uniform(-amp, amp) * rough
        y = max(base - amp, min(base + amp, y))
        pts.append((x, y))
    d = f"M0,{h} " + " ".join(f"L{x},{y:.1f}" for x, y in pts) + f" L{w},{h} Z"
    return d


def _peaks(rng, base, height, n, w=W, h=H):
    """Montagnes pointues : sommets en dents de scie."""
    xs = sorted(rng.uniform(0, w) for _ in range(n))
    pts = [(0, base - rng.uniform(0, height * 0.4))]
    for x in xs:
        pts.append((x, base - rng.uniform(height * 0.4, height)))
        pts.append((x + rng.uniform(140, 320), base - rng.uniform(0, height * 0.35)))
    pts.append((w, base - rng.uniform(0, height * 0.4)))
    pts.sort()
    return f"M0,{h} " + " ".join(f"L{x:.0f},{y:.1f}" for x, y in pts) + f" L{w},{h} Z"


def _stars(rng, n, ymax, color="#ffffff"):
    out = []
    for _ in range(n):
        out.append(f'<circle cx="{rng.uniform(0, W):.0f}" cy="{rng.uniform(0, ymax):.0f}" '
                   f'r="{rng.uniform(0.6, 1.8):.1f}" fill="{color}" opacity="{rng.uniform(0.3, 0.95):.2f}"/>')
    return "".join(out)


def _sky(stops, gid="ciel"):
    s = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in stops)
    return f'<linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1">{s}</linearGradient>'


def _svg(defs, body, w=W, h=H, title=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'preserveAspectRatio="xMidYMid slice">\n'
            f'<!-- {title} : dessiné par tools/papiers_peints.py, ne pas modifier à la main. -->\n'
            f'<defs>{defs}</defs>\n{body}\n</svg>\n')


def _trees(rng, base, n, hmin, hmax, color):
    out = []
    for _ in range(n):
        x = rng.uniform(-20, W + 20)
        hh = rng.uniform(hmin, hmax)
        wd = hh * 0.32
        y = base + rng.uniform(-8, 8)
        out.append(f'<path d="M{x:.0f},{y - hh:.0f} L{x + wd:.0f},{y:.0f} L{x - wd:.0f},{y:.0f} Z" fill="{color}"/>')
    return "".join(out)


# ---------------------------------------------------------------- couvertures

def cover_aube(rng):
    defs = _sky([(0, "#1b2350"), (0.45, "#5a4a8a"), (0.75, "#e08a6a"), (1, "#f6c27a")])
    defs += '<radialGradient id="sol" cx="0.7" cy="0.78" r="0.35"><stop offset="0" stop-color="#fff2c0" stop-opacity="0.9"/><stop offset="1" stop-color="#fff2c0" stop-opacity="0"/></radialGradient>'
    body = '<rect width="1920" height="600" fill="url(#ciel)"/><rect width="1920" height="600" fill="url(#sol)"/>'
    body += '<circle cx="1344" cy="470" r="46" fill="#fff4d6"/>'
    body += _stars(rng, 60, 160)
    for base, amp, col in ((430, 50, "#7a4f78"), (480, 40, "#4f3560"), (540, 30, "#2a1f3d")):
        body += f'<path d="{_ridge(rng, base, amp)}" fill="{col}"/>'
    return _svg(defs, body, title="Aube")


def cover_nuit(rng):
    defs = _sky([(0, "#03050d"), (0.6, "#0d1838"), (1, "#1d2f5c")])
    defs += '<linearGradient id="voie" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8fa8ff" stop-opacity="0"/><stop offset="0.5" stop-color="#b8c6ff" stop-opacity="0.22"/><stop offset="1" stop-color="#8fa8ff" stop-opacity="0"/></linearGradient>'
    body = '<rect width="1920" height="600" fill="url(#ciel)"/>'
    body += '<path d="M200,0 L760,0 L1500,600 L1000,600 Z" fill="url(#voie)"/>'
    body += _stars(rng, 380, 520)
    body += '<circle cx="1620" cy="110" r="34" fill="#f3f1e6"/><circle cx="1606" cy="102" r="34" fill="#0b1430"/>'
    body += f'<path d="{_peaks(rng, 600, 260, 7)}" fill="#0a1024"/>'
    body += f'<path d="{_ridge(rng, 560, 25)}" fill="#050812"/>'
    return _svg(defs, body, title="Nuit étoilée")


def cover_montagnes(rng):
    defs = _sky([(0, "#8ec5ea"), (1, "#e6f2fa")])
    body = '<rect width="1920" height="600" fill="url(#ciel)"/>'
    for base, hh, n, col in ((560, 380, 5, "#a9c2d8"), (590, 300, 6, "#7d9bb8"), (610, 220, 8, "#4f6f8f"), (620, 140, 10, "#2f4a66")):
        body += f'<path d="{_peaks(rng, base, hh, n)}" fill="{col}"/>'
    return _svg(defs, body, title="Montagnes")


def cover_lac(rng):
    defs = _sky([(0, "#2a4f7a"), (0.5, "#9fc0d8"), (0.52, "#3c6a8c"), (1, "#16344f")])
    body = '<rect width="1920" height="600" fill="url(#ciel)"/>'
    body += '<circle cx="520" cy="190" r="40" fill="#fff6e0" opacity="0.9"/>'
    body += f'<path d="{_peaks(rng, 314, 170, 5, h=314)}" fill="#4a7390"/>'
    body += f'<path d="{_peaks(rng, 314, 170, 5, h=314)}" fill="#4a7390" opacity="0.35" transform="translate(0,628) scale(1,-1)"/>'
    body += '<rect y="312" width="1920" height="288" fill="#2b5675" opacity="0.4"/>'
    body += _trees(rng, 314, 140, 30, 80, "#1c3446")
    for _ in range(26):
        y = rng.uniform(330, 590)
        x = rng.uniform(0, 1800)
        body += f'<rect x="{x:.0f}" y="{y:.0f}" width="{rng.uniform(60, 260):.0f}" height="2" fill="#cfe3f2" opacity="{rng.uniform(0.15, 0.4):.2f}"/>'
    body += '<rect x="480" y="330" width="80" height="240" fill="#fff6e0" opacity="0.12"/>'
    return _svg(defs, body, title="Lac")


def cover_foret(rng):
    defs = _sky([(0, "#cfe6d4"), (1, "#f2efe0")])
    body = '<rect width="1920" height="600" fill="url(#ciel)"/>'
    for base, hmin, hmax, n, col in ((360, 60, 120, 120, "#9cc3a6"), (440, 80, 160, 110, "#5f9372"),
                                     (520, 100, 200, 90, "#356b4e"), (610, 140, 260, 60, "#1c4532")):
        body += f'<path d="{_ridge(rng, base, 10)}" fill="{col}"/>'
        body += _trees(rng, base + 5, n, hmin, hmax, col)
    return _svg(defs, body, title="Forêt")


def cover_desert(rng):
    defs = _sky([(0, "#f0b77a"), (0.6, "#f7d9a8"), (1, "#fbe9c8")])
    body = '<rect width="1920" height="600" fill="url(#ciel)"/>'
    body += '<circle cx="1500" cy="200" r="70" fill="#fff3d8" opacity="0.95"/>'
    for base, amp, col in ((420, 60, "#e3a467"), (480, 70, "#d08a4f"), (550, 60, "#b46d3a")):
        body += f'<path d="{_ridge(rng, base, amp, step=120, rough=0.9)}" fill="{col}"/>'
    return _svg(defs, body, title="Désert")


def cover_ocean(rng):
    defs = _sky([(0, "#4a90c8"), (0.55, "#bfe0f2"), (0.56, "#2a7fb0"), (1, "#0d3f63")])
    body = '<rect width="1920" height="600" fill="url(#ciel)"/>'
    body += '<circle cx="960" cy="300" r="60" fill="#fff8e6" opacity="0.85"/>'
    body += '<rect y="336" width="1920" height="264" fill="#1f6a98"/>'
    for i in range(60):
        y = 340 + (i / 60) ** 1.5 * 250
        x = rng.uniform(-100, 1900)
        body += f'<rect x="{x:.0f}" y="{y:.0f}" width="{rng.uniform(40, 220):.0f}" height="{1 + i / 30:.1f}" fill="#e8f6ff" opacity="{rng.uniform(0.2, 0.5):.2f}"/>'
    for i in range(5):
        x = rng.uniform(100, 1800)
        y = rng.uniform(120, 260)
        body += f'<path d="M{x:.0f},{y:.0f} q8,-8 16,0 q8,-8 16,0" stroke="#2b4a62" stroke-width="2" fill="none"/>'
    return _svg(defs, body, title="Océan")


def cover_ville(rng):
    defs = _sky([(0, "#1a1c3c"), (0.5, "#5b3e74"), (0.85, "#e07a5f"), (1, "#f2b880")])
    body = '<rect width="1920" height="600" fill="url(#ciel)"/>'
    body += _stars(rng, 50, 180)
    for layer, (col, hmin, hmax, wmin, wmax) in enumerate((("#4a3460", 120, 300, 60, 140),
                                                           ("#2a1f3d", 80, 260, 50, 120),
                                                           ("#15112a", 50, 200, 40, 100))):
        x = -20
        while x < W:
            bw = rng.uniform(wmin, wmax)
            bh = rng.uniform(hmin, hmax)
            body += f'<rect x="{x:.0f}" y="{600 - bh:.0f}" width="{bw:.0f}" height="{bh:.0f}" fill="{col}"/>'
            if layer == 2:
                for _ in range(int(bh / 25)):
                    if rng.random() < 0.45:
                        wx = x + rng.uniform(6, bw - 12)
                        wy = 600 - bh + rng.uniform(10, bh - 10)
                        body += f'<rect x="{wx:.0f}" y="{wy:.0f}" width="5" height="7" fill="#ffd98a" opacity="0.8"/>'
            x += bw + rng.uniform(0, 12)
    return _svg(defs, body, title="Ville au crépuscule")


def cover_champs(rng):
    """Vue de drone : champs en damier."""
    cols = ["#9bbf5a", "#c9b95a", "#7aa04a", "#d8c690", "#5e8a3c", "#b6c97a", "#a7834f", "#8db36a"]
    defs = ""
    body = '<rect width="1920" height="600" fill="#6e9446"/>'
    body += '<g transform="rotate(-12 960 300)">'
    y = -400
    while y < 1000:
        hh = rng.uniform(80, 200)
        x = -400
        while x < 2400:
            ww = rng.uniform(120, 360)
            c = rng.choice(cols)
            body += f'<rect x="{x:.0f}" y="{y:.0f}" width="{ww:.0f}" height="{hh:.0f}" fill="{c}" stroke="#4d6b30" stroke-width="3"/>'
            if rng.random() < 0.5:
                for k in range(int(ww / 14)):
                    body += f'<line x1="{x + 7 + k * 14:.0f}" y1="{y + 4:.0f}" x2="{x + 7 + k * 14:.0f}" y2="{y + hh - 4:.0f}" stroke="#000" stroke-opacity="0.07" stroke-width="3"/>'
            x += ww
        y += hh
    body += '</g>'
    body += '<path d="M-20,420 C500,360 900,520 1940,300" stroke="#d9d4c4" stroke-width="16" fill="none"/>'
    return _svg(defs, body, title="Champs vus du ciel")


def cover_topo(rng):
    """Courbes de niveau, façon carte."""
    defs = _sky([(0, "#0f2236"), (1, "#16324d")])
    body = '<rect width="1920" height="600" fill="url(#ciel)"/>'
    centers = [(rng.uniform(200, 1700), rng.uniform(80, 520), rng.uniform(0.8, 1.4)) for _ in range(4)]
    for cx, cy, s in centers:
        for k in range(1, 16):
            r = k * 26 * s
            pts = []
            for a in range(0, 361, 8):
                t = math.radians(a)
                rr = r * (1 + 0.12 * math.sin(3 * t + k * 0.3) + 0.06 * math.cos(5 * t))
                pts.append((cx + rr * math.cos(t) * 1.4, cy + rr * math.sin(t)))
            d = "M" + " L".join(f"{x:.0f},{y:.0f}" for x, y in pts) + " Z"
            op = 0.5 if k % 5 == 0 else 0.22
            body += f'<path d="{d}" stroke="#7fc4e8" stroke-opacity="{op}" stroke-width="{1.6 if k % 5 == 0 else 1}" fill="none"/>'
    return _svg(defs, body, title="Courbes de niveau")


COVERS = {
    "aube": cover_aube, "nuit": cover_nuit, "montagnes": cover_montagnes, "lac": cover_lac,
    "foret": cover_foret, "desert": cover_desert, "ocean": cover_ocean, "ville": cover_ville,
    "champs": cover_champs, "topo": cover_topo,
}

# ---------------------------------------------------------------- avatars

ICONS = {
    # tracé blanc sur fond dégradé, viewBox 256, centré
    "drone": '<g stroke="#fff" stroke-width="10" stroke-linecap="round" fill="none">'
             '<line x1="80" y1="80" x2="176" y2="176"/><line x1="176" y1="80" x2="80" y2="176"/></g>'
             '<rect x="104" y="104" width="48" height="48" rx="12" fill="#fff"/>'
             + "".join(f'<ellipse cx="{x}" cy="{y}" rx="34" ry="8" fill="#fff" opacity="0.9"/>'
                       for x, y in ((72, 72), (184, 72), (72, 184), (184, 184))),
    "helice": '<g fill="#fff">' + "".join(
        f'<path d="M128,128 C118,90 120,58 128,48 C136,58 138,90 128,128 Z" transform="rotate({a} 128 128)"/>'
        for a in (0, 120, 240)) + '<circle cx="128" cy="128" r="14"/></g>',
    "camera": '<rect x="56" y="88" width="144" height="100" rx="16" fill="#fff"/>'
              '<rect x="100" y="70" width="56" height="26" rx="6" fill="#fff"/>'
              '<circle cx="128" cy="138" r="32" fill="none" stroke="currentColor" stroke-width="10"/>',
    "montagne": '<path d="M40,190 L104,90 L140,140 L164,110 L216,190 Z" fill="#fff"/>'
                '<path d="M104,90 L90,112 L104,106 L118,112 Z" fill="currentColor" opacity="0.35"/>',
    "etoile": '<path d="M128,48 L148,106 L210,108 L160,144 L178,204 L128,168 L78,204 L96,144 L46,108 L108,106 Z" fill="#fff"/>',
    "boussole": '<circle cx="128" cy="128" r="76" fill="none" stroke="#fff" stroke-width="10"/>'
                '<path d="M128,68 L146,128 L128,188 L110,128 Z" fill="#fff"/>'
                '<path d="M128,128 L146,128 L128,188 L110,128 Z" fill="currentColor" opacity="0.4"/>',
    "repere": '<path d="M128,44 C92,44 68,70 68,104 C68,148 128,212 128,212 C128,212 188,148 188,104 C188,70 164,44 128,44 Z" fill="#fff"/>'
              '<circle cx="128" cy="104" r="22" fill="currentColor"/>',
    "vent": '<g stroke="#fff" stroke-width="12" stroke-linecap="round" fill="none">'
            '<path d="M48,100 H160 A24,24 0 1 0 136,76"/><path d="M48,136 H188 A24,24 0 1 1 164,160"/>'
            '<path d="M48,172 H120"/></g>',
    "avion": '<path d="M128,40 C136,40 140,52 140,64 L140,108 L212,148 L212,166 L140,146 L140,186 L164,204 L164,218 L128,208 L92,218 L92,204 L116,186 L116,146 L44,166 L44,148 L116,108 L116,64 C116,52 120,40 128,40 Z" fill="#fff"/>',
    "satellite": '<g fill="#fff"><rect x="108" y="108" width="40" height="40" rx="6" transform="rotate(45 128 128)"/>'
                 '<rect x="40" y="114" width="56" height="28" rx="4" transform="rotate(45 128 128)"/>'
                 '<rect x="160" y="114" width="56" height="28" rx="4" transform="rotate(45 128 128)"/></g>'
                 '<path d="M168,192 A40,40 0 0 0 192,168 M176,212 A64,64 0 0 0 212,176" stroke="#fff" stroke-width="8" fill="none" stroke-linecap="round"/>',
    "soleil": '<circle cx="128" cy="128" r="40" fill="#fff"/><g stroke="#fff" stroke-width="10" stroke-linecap="round">'
              + "".join(f'<line x1="128" y1="56" x2="128" y2="72" transform="rotate({a} 128 128)"/>' for a in range(0, 360, 45))
              + '</g>',
    "aurore": '<path d="M40,176 C80,96 120,160 152,96 C176,56 200,80 216,64" stroke="#fff" stroke-width="12" fill="none" stroke-linecap="round" opacity="0.9"/>'
              '<path d="M40,204 C88,140 128,196 168,132 C188,104 204,116 216,104" stroke="#fff" stroke-width="8" fill="none" stroke-linecap="round" opacity="0.6"/>'
              '<circle cx="80" cy="72" r="5" fill="#fff"/><circle cx="196" cy="168" r="4" fill="#fff"/><circle cx="120" cy="56" r="3" fill="#fff"/>',
}

AVATAR_COLORS = {
    "drone": ("#2f9bdb", "#0b4e7b"), "helice": ("#6b7fd0", "#2a3580"), "camera": ("#1e7a6a", "#0d3f37"),
    "montagne": ("#4f6f8f", "#1f3349"), "etoile": ("#7a5fc4", "#3b2a73"), "boussole": ("#c0413a", "#6a1f1b"),
    "repere": ("#e08a3a", "#8a4512"), "vent": ("#3aa6a0", "#14514e"), "avion": ("#3f5fbf", "#142a6a"),
    "satellite": ("#555c78", "#1c1f2e"), "soleil": ("#f0a35a", "#b8572a"), "aurore": ("#2bb37a", "#0f3d4f"),
}


# Organisations (entreprise, école, boutique) : des bâtiments, pas une personne.
ORG_ICONS = {
    'immeuble': '<rect x="84" y="44" width="88" height="172" rx="6" fill="#fff"/><rect x="98" y="60" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="122" y="60" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="146" y="60" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="98" y="80" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="122" y="80" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="146" y="80" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="98" y="100" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="122" y="100" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="146" y="100" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="98" y="120" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="122" y="120" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="146" y="120" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="98" y="140" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="122" y="140" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="146" y="140" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="98" y="160" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="122" y="160" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="146" y="160" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="98" y="180" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="122" y="180" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="146" y="180" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="116" y="192" width="24" height="24" fill="currentColor" opacity="0.6"/>',
    'bureaux': '<rect x="40" y="96" width="72" height="120" rx="6" fill="#fff"/><rect x="120" y="56" width="96" height="160" rx="6" fill="#fff"/><rect x="52" y="110" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="80" y="110" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="52" y="130" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="80" y="130" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="52" y="150" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="80" y="150" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="52" y="170" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="80" y="170" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="52" y="190" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="80" y="190" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="134" y="70" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="160" y="70" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="186" y="70" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="134" y="90" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="160" y="90" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="186" y="90" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="134" y="110" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="160" y="110" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="186" y="110" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="134" y="130" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="160" y="130" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="186" y="130" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="134" y="150" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="160" y="150" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="186" y="150" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="134" y="170" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="160" y="170" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="186" y="170" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="134" y="190" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="160" y="190" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/><rect x="186" y="190" width="12" height="14" rx="2" fill="currentColor" opacity="0.55"/>',
    'usine': '<path d="M36,216 L36,120 L84,148 L84,120 L132,148 L132,120 L180,148 L180,64 L212,64 L212,216 Z" fill="#fff"/><rect x="52" y="170" width="14" height="20" rx="2" fill="currentColor" opacity="0.55"/><rect x="78" y="170" width="14" height="20" rx="2" fill="currentColor" opacity="0.55"/><rect x="104" y="170" width="14" height="20" rx="2" fill="currentColor" opacity="0.55"/><rect x="130" y="170" width="14" height="20" rx="2" fill="currentColor" opacity="0.55"/><rect x="156" y="170" width="14" height="20" rx="2" fill="currentColor" opacity="0.55"/><rect x="182" y="170" width="14" height="20" rx="2" fill="currentColor" opacity="0.55"/>',
    'hangar': '<path d="M32,216 L32,140 C32,80 224,80 224,140 L224,216 Z" fill="#fff"/><rect x="80" y="140" width="96" height="76" fill="currentColor" opacity="0.5"/><line x1="80" y1="150" x2="176" y2="150" stroke="#fff" stroke-width="3" opacity="0.6"/><line x1="80" y1="164" x2="176" y2="164" stroke="#fff" stroke-width="3" opacity="0.6"/><line x1="80" y1="178" x2="176" y2="178" stroke="#fff" stroke-width="3" opacity="0.6"/><line x1="80" y1="192" x2="176" y2="192" stroke="#fff" stroke-width="3" opacity="0.6"/><line x1="80" y1="206" x2="176" y2="206" stroke="#fff" stroke-width="3" opacity="0.6"/>',
    'ecole': '<path d="M128,48 L216,104 L40,104 Z" fill="#fff"/><rect x="56" y="108" width="144" height="108" fill="#fff"/><rect x="112" y="160" width="32" height="56" fill="currentColor" opacity="0.6"/><rect x="72" y="124" width="14" height="16" rx="2" fill="currentColor" opacity="0.55"/><rect x="96" y="124" width="14" height="16" rx="2" fill="currentColor" opacity="0.55"/><rect x="72" y="152" width="14" height="16" rx="2" fill="currentColor" opacity="0.55"/><rect x="96" y="152" width="14" height="16" rx="2" fill="currentColor" opacity="0.55"/><rect x="156" y="124" width="14" height="16" rx="2" fill="currentColor" opacity="0.55"/><rect x="180" y="124" width="14" height="16" rx="2" fill="currentColor" opacity="0.55"/><rect x="156" y="152" width="14" height="16" rx="2" fill="currentColor" opacity="0.55"/><rect x="180" y="152" width="14" height="16" rx="2" fill="currentColor" opacity="0.55"/>',
    'boutique': '<rect x="48" y="112" width="160" height="104" fill="#fff"/><path d="M48,80 h32 v32 a16,16 0 0 1 -32,0 Z" fill="#fff" opacity="0.95"/><path d="M80,80 h32 v32 a16,16 0 0 1 -32,0 Z" fill="#fff" opacity="0.7"/><path d="M112,80 h32 v32 a16,16 0 0 1 -32,0 Z" fill="#fff" opacity="0.95"/><path d="M144,80 h32 v32 a16,16 0 0 1 -32,0 Z" fill="#fff" opacity="0.7"/><path d="M176,80 h32 v32 a16,16 0 0 1 -32,0 Z" fill="#fff" opacity="0.95"/><rect x="64" y="140" width="64" height="48" fill="currentColor" opacity="0.5"/><rect x="144" y="140" width="44" height="76" fill="currentColor" opacity="0.6"/>',
}
ORG_COLORS = {
    "immeuble": ("#4257b2", "#1a2560"), "bureaux": ("#2f9bdb", "#0b3a5e"), "usine": ("#6a7388", "#262b38"),
    "hangar": ("#1e7a6a", "#0b3a32"), "ecole": ("#c0413a", "#5e1a16"), "boutique": ("#e08a3a", "#7a3a0e"),
}


def avatar(name):
    a, b = AVATAR_COLORS.get(name) or ORG_COLORS[name]
    icon = ICONS.get(name) or ORG_ICONS[name]
    defs = (f'<linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{a}"/>'
            f'<stop offset="1" stop-color="{b}"/></linearGradient>')
    body = f'<rect width="256" height="256" fill="url(#g)"/><g color="{b}">{icon}</g>'
    return _svg(defs, body, 256, 256, title=f"Avatar {name}")


AVATARS = list(ICONS)
ORG_AVATARS = list(ORG_ICONS)


def main():
    os.makedirs(os.path.join(ROOT, "couvertures"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "avatars"), exist_ok=True)
    for i, (name, fn) in enumerate(COVERS.items()):
        with open(os.path.join(ROOT, "couvertures", name + ".svg"), "w", encoding="utf-8") as f:
            f.write(fn(random.Random(1000 + i)))
    for name in AVATARS + ORG_AVATARS:
        with open(os.path.join(ROOT, "avatars", name + ".svg"), "w", encoding="utf-8") as f:
            f.write(avatar(name))
    print(f"{len(COVERS)} couvertures, {len(AVATARS) + len(ORG_AVATARS)} avatars dans {ROOT}")


if __name__ == "__main__":
    main()
