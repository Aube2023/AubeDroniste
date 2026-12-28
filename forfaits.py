"""Forfaits à niveaux et page de service, façon place de marché (2026-12-28).

Mode d'emploi
-------------
Un forfait (table pilot_packages) est un SERVICE du pilote. Son prix, sa
description, son délai de livraison et ses retouches forment le niveau de base
(« Basique » dès qu'il y a d'autres niveaux). Le pilote peut ajouter un niveau
« Standard » et un niveau « Premium » : prix, ce que le niveau ajoute, délai
de livraison en jours, retouches incluses (colonnes std_* et pre_*).

- Page publique du service : /pilotes/<pilote>/services/<forfait>
  (app.service_detail, gabarit service_detail.html) : galerie, description,
  tableau « Comparer les forfaits », boîte de réservation collée à droite avec
  un onglet par niveau.
- Réserver un niveau : /missions/nouvelle?package=<forfait>&pilot=<pilote>&tier=<niveau>
  (le budget et la description de la demande reprennent ceux du niveau).
- Éditeur : /espace/pilote/forfaits (pilot_packages.html), champs lus par
  parse_form().

Colonnes ajoutées à pilot_packages par db._ADD_COLUMNS (COLUMNS ci-dessous),
sans rien changer aux forfaits existants : un forfait sans niveau s'affiche
comme avant, avec un seul onglet.
"""

TIERS = ("basic", "standard", "premium")
_PREFIX = {"standard": "std_", "premium": "pre_"}

COLUMNS = [
    ("pilot_packages", "delivery_days", "INTEGER"),
    ("pilot_packages", "revisions", "INTEGER"),
]
for _p in ("std_", "pre_"):
    COLUMNS += [
        ("pilot_packages", _p + "price", "REAL"),
        ("pilot_packages", _p + "description", "TEXT"),
        ("pilot_packages", _p + "delivery_days", "INTEGER"),
        ("pilot_packages", _p + "revisions", "INTEGER"),
    ]
FIELDS = tuple(c for _, c, _ in COLUMNS)
# Textes des niveaux traduits comme le reste du forfait (autotranslate.localize_fields).
TRANSLATED = ("std_description", "pre_description")

MAX_DAYS = 365
MAX_REVISIONS = 99


def _int(v, hi):
    try:
        n = int(float(str(v).strip().replace(",", ".")))
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= hi else None


def _price(v):
    try:
        n = round(float(str(v).strip().replace(" ", "").replace(",", ".")), 2)
    except (TypeError, ValueError):
        return None
    return n if 0 <= n < 10_000_000 else None


def parse_form(form) -> dict:
    """Champs des niveaux lus dans le formulaire de l'éditeur. Un niveau sans
    description ni prix est retiré (toutes ses colonnes à NULL)."""
    out: dict = {
        "delivery_days": _int(form.get("delivery_days"), MAX_DAYS),
        "revisions": _int(form.get("revisions"), MAX_REVISIONS),
    }
    for p in _PREFIX.values():
        desc = (form.get(p + "description") or "").strip()[:2000]
        price = _price(form.get(p + "price"))
        if not desc and not price:
            out.update({p + "price": None, p + "description": None,
                        p + "delivery_days": None, p + "revisions": None})
            continue
        out.update({
            p + "price": price or 0,
            p + "description": desc or None,
            p + "delivery_days": _int(form.get(p + "delivery_days"), MAX_DAYS),
            p + "revisions": _int(form.get(p + "revisions"), MAX_REVISIONS),
        })
    return out


def _tr(pkg, field):
    """Texte traduit d'un champ (localize_fields ajoute <champ>_tr), sinon brut."""
    tr = pkg.get(field + "_tr")
    if isinstance(tr, dict):
        return tr
    text = pkg.get(field) or ""
    return {"text": text, "lang": None, "original": None}


def tiers(pkg: dict) -> list:
    """Niveaux offerts par un forfait, dans l'ordre Basique, Standard, Premium.
    Toujours au moins le niveau de base."""
    out = [{
        "key": "basic",
        "price": pkg.get("price") or 0,
        "description": _tr(pkg, "description"),
        "delivery_days": pkg.get("delivery_days"),
        "revisions": pkg.get("revisions"),
    }]
    for key, p in _PREFIX.items():
        if not ((pkg.get(p + "description") or "").strip() or (pkg.get(p + "price") or 0) > 0):
            continue
        out.append({
            "key": key,
            "price": pkg.get(p + "price") or 0,
            "description": _tr(pkg, p + "description"),
            "delivery_days": pkg.get(p + "delivery_days"),
            "revisions": pkg.get(p + "revisions"),
        })
    for t in out:
        t["currency"] = pkg.get("currency") or ""
        t["duration_hours"] = pkg.get("duration_hours")
    return out


def tier(pkg: dict, key: str):
    """Le niveau `key` du forfait, ou None s'il n'est pas offert."""
    return next((t for t in tiers(pkg) if t["key"] == key), None)


def from_price(pkg: dict) -> float:
    """Plus petit prix affiché (0 = sur devis pour tous les niveaux)."""
    prices = [t["price"] for t in tiers(pkg) if t["price"]]
    return min(prices) if prices else 0
