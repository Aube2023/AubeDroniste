#!/usr/bin/env python3
"""fond_aube.py : dessine le fond « aube » des pages de connexion et d'inscription.

Ciel d'aube, relief en trois plans, courbes de niveau, trajet de vol pointillé et
un quadricoptère, en SVG : aucune image tierce, donc aucune licence à suivre, et
12 à 18 Ko par fichier. Deux versions, pour le thème clair et le thème sombre.

Mode d'emploi (depuis la racine du projet) :
    .venv/bin/python tools/fond_aube.py
écrit static/img/fonds/aube-clair.svg et static/img/fonds/aube-sombre.svg.
La feuille de style les pose derrière toute page qui contient un élément
.fond-aube (login.html, register.html). Pour déplacer le drone ou le trajet,
changer TRAJET (coordonnées dans un cadre de 1600 x 1000, ancré en bas au
centre : sur grand écran, le formulaire couvre à peu près x 700 à 1450).
"""
import math
import os
import random

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H = 1600, 1000
# Trajet : part en bas à gauche, monte vers la zone libre sous le texte de gauche.
TRAJET = [(40, 950), (160, 915), (280, 930), (380, 885), (470, 895), (560, 830)]


def collines(base, amp, freq, phase, couleur, op):
    pts = []
    for x in range(0, W + 41, 40):
        y = base - amp * (0.55 * math.sin(x / freq + phase) + 0.3 * math.sin(x / (freq * 0.43) + phase * 2.1)
                          + 0.15 * math.sin(x / (freq * 0.19) + phase * 3.7))
        pts.append(f"{x},{y:.1f}")
    return f'<path d="M0,{H} L{" L".join(pts)} L{W},{H} Z" fill="{couleur}" opacity="{op}"/>'


def courbes_niveau(cx, cy, n, couleur, op):
    out = []
    for i in range(1, n + 1):
        rx, ry = 70 * i + 30, 38 * i + 16
        pts = []
        for k in range(73):
            a = k / 72 * 2 * math.pi
            r = 1 + 0.08 * math.sin(3 * a + i) + 0.05 * math.sin(5 * a + 2 * i)
            pts.append(f"{cx + rx * r * math.cos(a):.1f},{cy + ry * r * math.sin(a):.1f}")
        out.append(f'<path d="M{" L".join(pts)} Z" fill="none" stroke="{couleur}" stroke-width="1" '
                   f'opacity="{op * (1 - i / (n + 2)):.3f}"/>')
    return "\n".join(out)


def drone(x, y, s, couleur, rotor_op):
    g = [f'<g transform="translate({x},{y}) rotate(-12) scale({s})" fill="{couleur}" stroke="{couleur}">',
         '<rect x="-14" y="-10" width="28" height="20" rx="7"/>']
    for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        g.append(f'<line x1="0" y1="0" x2="{34 * dx}" y2="{24 * dy}" stroke-width="5" stroke-linecap="round"/>')
        g.append(f'<circle cx="{34 * dx}" cy="{24 * dy}" r="5"/>')
        g.append(f'<ellipse cx="{34 * dx}" cy="{24 * dy}" rx="19" ry="19" fill="none" stroke-width="1.5" opacity="{rotor_op}"/>')
    g += ['<circle cx="0" cy="13" r="4"/>', '</g>']
    return "\n".join(g)


def trajet(couleur, op):
    d = f"M{TRAJET[0][0]},{TRAJET[0][1]}"
    for (x0, y0), (x1, y1) in zip(TRAJET, TRAJET[1:]):
        mx = (x0 + x1) / 2
        d += f" C{mx},{y0} {mx},{y1} {x1},{y1}"
    out = [f'<path d="{d}" fill="none" stroke="{couleur}" stroke-width="2" stroke-dasharray="2 9" '
           f'stroke-linecap="round" opacity="{op}"/>']
    for i, (x, y) in enumerate(TRAJET[:-1]):
        out.append(f'<circle cx="{x}" cy="{y}" r="{5 if i else 7}" fill="none" stroke="{couleur}" stroke-width="2" opacity="{op}"/>')
    return "\n".join(out)


def fond(c, doux=False):
    random.seed(7)
    etoiles = "".join(
        f'<circle cx="{random.uniform(0, W):.0f}" cy="{random.uniform(0, H * 0.45):.0f}" '
        f'r="{random.choice((0.8, 1, 1.3)):.1f}" fill="{c["etoile"]}" opacity="{random.uniform(0.25, 0.8):.2f}"/>'
        for _ in range(c["n_etoiles"]))
    stops = "".join(f'<stop offset="{o}" stop-color="{col}"/>' for o, col in c["ciel"])
    dx, dy = TRAJET[-1]
    # « doux » : ciel et courbes de niveau seulement, pour les pages où le
    # texte n'est pas posé sur une carte (montagnes et drone passeraient dessous).
    paysage = f'''{collines(760, 60, 210, 0.4, c["c1"], c["c1_op"])}
{collines(830, 48, 160, 2.2, c["c2"], c["c2_op"])}
{collines(905, 36, 120, 4.1, c["c3"], 1)}
'''
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMax slice">
<!-- Fond « aube » d'AubePilot, dessiné par tools/fond_aube.py : ne pas modifier à la main. -->
<defs>
<linearGradient id="ciel" x1="0" y1="0" x2="0" y2="1">{stops}</linearGradient>
<radialGradient id="soleil" cx="0.8" cy="0.78" r="0.45"><stop offset="0" stop-color="{c["soleil"]}" stop-opacity="{c["soleil_op"]}"/><stop offset="1" stop-color="{c["soleil"]}" stop-opacity="0"/></radialGradient>
</defs>
<rect width="{W}" height="{H}" fill="url(#ciel)"/>
<rect width="{W}" height="{H}" fill="url(#soleil)"/>
{etoiles}
{courbes_niveau(1240, 300, 7, c["niveau"], c["niveau_op"])}
{"" if doux else paysage}
</svg>
'''


CLAIR = dict(ciel=[(0, "#f6f7fc"), (0.55, "#eef0fa"), (0.82, "#fbe8d8"), (1, "#f8dcc6")], soleil="#ffb46b", soleil_op=0.35,
             etoile="#4257b2", n_etoiles=0, niveau="#4257b2", niveau_op=0.16,
             c1="#c9cfe6", c1_op=0.55, c2="#b3bbdb", c2_op=0.55, c3="#9aa4cc",
             trajet="#4257b2", trajet_op=0.5, drone="#2c3566", rotor_op=0.35)
SOMBRE = dict(ciel=[(0, "#07080c"), (0.5, "#0e1226"), (0.8, "#2a1f36"), (1, "#4a2a2a")], soleil="#f0a35a", soleil_op=0.28,
              etoile="#ffffff", n_etoiles=90, niveau="#8b9cf0", niveau_op=0.14,
              c1="#1a1f38", c1_op=0.9, c2="#13172b", c2_op=0.95, c3="#0b0d18",
              trajet="#8b9cf0", trajet_op=0.6, drone="#c9d1ff", rotor_op=0.4)

# Le drone et son trajet ne sont plus dans le fond (fixe, il passait sur le texte
# des écrans peu hauts) : ils forment une illustration posée DANS la page, sous
# le texte de la connexion (templates/_drone_vol.html, couleur = currentColor).
TRAJET_VIGNETTE = [(14, 190), (110, 150), (200, 168), (290, 110), (370, 122), (450, 58)]


def vignette():
    global TRAJET
    garde, TRAJET = TRAJET, TRAJET_VIGNETTE
    try:
        corps = trajet("currentColor", 0.45) + "\n" + drone(486, 38, 0.62, "currentColor", 0.35)
    finally:
        TRAJET = garde
    return ('{# Dessiné par tools/fond_aube.py : ne pas modifier à la main. #}\n'
            '<svg class="drone-vol" viewBox="0 0 540 210" role="img" aria-hidden="true" focusable="false" '
            'xmlns="http://www.w3.org/2000/svg">\n' + corps + "\n</svg>\n")


if __name__ == "__main__":
    with open(os.path.join(RACINE, "templates", "_drone_vol.html"), "w", encoding="utf-8") as f:
        f.write(vignette())
    dossier = os.path.join(RACINE, "static", "img", "fonds")
    os.makedirs(dossier, exist_ok=True)
    for nom, c, doux in (("aube-clair", CLAIR, False), ("aube-sombre", SOMBRE, False),
                         ("aube-clair-doux", CLAIR, True), ("aube-sombre-doux", SOMBRE, True)):
        chemin = os.path.join(dossier, nom + ".svg")
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(fond(c, doux))
        print("écrit :", chemin, os.path.getsize(chemin), "octets")
