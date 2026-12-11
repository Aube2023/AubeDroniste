#!/usr/bin/env python3
"""audit_polices_pdf.py : quelles langues le CV en PDF et le badge PNG savent écrire.

Le CV (reference.cv_pdf) et le badge PNG (reference.badge_png) sont dessinés avec
DejaVu Sans, sans mise en forme contextuelle : une langue n'y est lisible que si
la police a tous ses caractères ET si son écriture se pose lettre après lettre,
de gauche à droite (latin, cyrillique, grec, géorgien, arménien). Les autres
(arabe, hébreu, écritures de l'Inde, thaï, chinois…) reçoivent le CV en anglais.

Mode d'emploi (depuis la racine du projet) :
    .venv/bin/python tools/audit_polices_pdf.py
Il lit reference.PDF_LANGS et i18n.SUPPORTED et dit :
  - les langues de PDF_LANGS auxquelles il manque un caractère (défaut à corriger) ;
  - les langues absentes de PDF_LANGS que la police sait écrire (à ajouter).
Sortie 1 s'il y a un défaut.
"""
import os
import sys
import unicodedata

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

import i18n  # noqa: E402
import reference  # noqa: E402

# Écritures qui se dessinent lettre après lettre, de gauche à droite.
SIMPLES = ("LATIN", "CYRILLIC", "GREEK", "GEORGIAN", "ARMENIAN", "MODIFIER")  # MODIFIER : ʻ ʼ de l'ouzbek


def police():
    from reportlab.pdfbase.ttfonts import TTFontFile
    for d in reference._FONT_DIRS:
        chemin = os.path.join(d, "DejaVuSans.ttf")
        if os.path.exists(chemin):
            return chemin, TTFontFile(chemin).charToGlyph
    sys.exit("DejaVuSans.ttf introuvable dans " + ", ".join(reference._FONT_DIRS))


def textes(code):
    """Tout ce que le CV et le badge peuvent écrire dans cette langue."""
    out = [e.get(code, "") for cle, e in i18n._T.items() if cle.startswith(("ref.", "kind.", "mission."))]
    out += list(i18n.MONTHS.get(code, ()))
    out += list((i18n._COUNTRY_NAMES.get(code) or {}).values())
    return "".join(out)


def main():
    chemin, glyphes = police()
    print("police :", chemin)
    defauts, a_ajouter = [], []
    for code in i18n.SUPPORTED:
        lettres = {c for c in textes(code) if c.isalpha()}
        manquants = sorted(c for c in lettres if ord(c) not in glyphes)
        ecritures = {unicodedata.name(c, "?").split(" ")[0] for c in lettres}
        simple = ecritures <= set(SIMPLES)
        if code in reference.PDF_LANGS:
            if manquants or not simple:
                defauts.append(f"{code} : dans PDF_LANGS mais {'caractères absents ' + ''.join(manquants[:20]) if manquants else 'écriture ' + ', '.join(sorted(ecritures - set(SIMPLES)))}")
        elif simple and not manquants:
            a_ajouter.append(code)
    print("langues du PDF :", len(reference.PDF_LANGS), "sur", len(i18n.SUPPORTED))
    print("à ajouter à PDF_LANGS (police complète, écriture simple) :", " ".join(a_ajouter) or "aucune")
    for d in defauts:
        print("DÉFAUT", d)
    sys.exit(1 if defauts else 0)


if __name__ == "__main__":
    main()
