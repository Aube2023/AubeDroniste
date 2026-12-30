"""Prix dans la monnaie du visiteur, à titre indicatif.

Les pilotes fixent leurs prix dans leur monnaie ; un visiteur d'un autre pays
lit « ≈ 25 CAD » au lieu de « 16 EUR ». Le devis, la réservation et le paiement
restent dans la monnaie du pilote : rien ici ne sert à facturer.

Taux : Banque centrale européenne (une trentaine de monnaies), complétée par
currency-api (domaine public CC0, 200 monnaies) pour les autres. `refresh()`
est appelé chaque nuit par scripts/collect_opportunities.py. Un taux de plus
de MAX_AGE_DAYS jours ne sert plus : on montre alors le prix d'origine.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import urllib.request
from datetime import date
from typing import Optional

from config import DATA_DIR

log = logging.getLogger("aubepilot.fx")

ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
WORLD_URLS = ("https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/eur.min.json",
              "https://latest.currency-api.pages.dev/v1/currencies/eur.min.json")
RATES_FILE = os.path.join(DATA_DIR, "fx_rates.json")
MAX_AGE_DAYS = 8
MAX_GAP = 0.05       # deux sources qui s'écartent de plus de 5 % : une des deux se trompe

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "geodata", "currency_by_country.json"),
          encoding="utf-8") as _f:
    CURRENCY_OF: dict = json.load(_f)

_cache: dict = {"mtime": None, "rates": {}}


def currency_for(iso2: Optional[str]) -> str:
    """Monnaie d'un pays (code à deux lettres), '' si on ne sait pas."""
    return CURRENCY_OF.get((iso2 or "").upper(), "")


# ---------------------------------------------------------------------------
# Taux
# ---------------------------------------------------------------------------

def parse_ecb(raw: bytes) -> dict:
    text = raw.decode("utf-8", "replace")
    out = {"EUR": 1.0}
    for cur, rate in re.findall(r"currency='([A-Z]{3})'\s+rate='([0-9.]+)'", text):
        out[cur] = float(rate)
    day = re.search(r"time='(\d{4}-\d\d-\d\d)'", text)
    return {"date": day.group(1) if day else "", "rates": out if len(out) > 1 else {}}


def parse_world(raw: bytes) -> dict:
    data = json.loads(raw.decode("utf-8"))
    wanted = set(CURRENCY_OF.values())
    rates = {k.upper(): float(v) for k, v in (data.get("eur") or {}).items()
             if k.upper() in wanted and isinstance(v, (int, float)) and v > 0}
    return {"date": str(data.get("date") or ""), "rates": rates}


def merge(ecb: dict, world: dict) -> dict:
    """La BCE fait foi ; les autres monnaies viennent de la seconde source,
    seulement si elle est d'accord avec la BCE là où les deux répondent."""
    base = dict(ecb.get("rates") or {})
    other = world.get("rates") or {}
    shared = [c for c in base if c in other and c != "EUR"]
    off = [c for c in shared if abs(other[c] / base[c] - 1) > MAX_GAP]
    if shared and len(off) * 4 > len(shared):
        log.warning("taux : la seconde source s'écarte de la BCE sur %s", off)
        other = {}
    return {"date": max(ecb.get("date") or "", world.get("date") or "") if other else ecb.get("date") or "",
            "rates": {**other, **base}}


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "AubePilot-taux/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read(2_000_000)


def refresh() -> dict:
    """Relit les taux et les garde. Une source en panne n'efface rien."""
    ecb: dict = {}
    world: dict = {}
    try:
        ecb = parse_ecb(_get(ECB_URL))
    except Exception as exc:
        log.warning("taux BCE : %s", exc)
    for url in WORLD_URLS:
        try:
            world = parse_world(_get(url))
            break
        except Exception as exc:
            log.warning("taux %s : %s", url, exc)
    got = merge(ecb, world)
    if not got["rates"] or not got["date"]:
        return {"error": "aucun taux"}
    tmp = RATES_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(got, f)
    os.replace(tmp, RATES_FILE)
    return {"date": got["date"], "currencies": len(got["rates"])}


def rates() -> dict:
    """{monnaie: valeur d'un euro}, vide si les taux manquent ou sont trop vieux."""
    try:
        mtime = os.stat(RATES_FILE).st_mtime
        if _cache["mtime"] != mtime:
            with open(RATES_FILE, encoding="utf-8") as f:
                data = json.load(f)
            _cache.update(mtime=mtime, rates=data.get("rates") or {}, date=data.get("date") or "")
        if (date.today() - date.fromisoformat(_cache["date"])).days > MAX_AGE_DAYS:
            return {}
    except (OSError, ValueError, KeyError):
        return {}
    return _cache["rates"]


# ---------------------------------------------------------------------------
# Affichage
# ---------------------------------------------------------------------------

def convert(amount, source: str, target: str) -> Optional[float]:
    r = rates()
    a, b = r.get((source or "").upper()), r.get((target or "").upper())
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return None
    return value / a * b if a and b and value > 0 else None


def rounded(value: float) -> float:
    """Trois chiffres qui comptent : 24,53 donne 25 ; 10 495,3 donne 10 500."""
    if value < 10:
        return round(value, 1)
    if value < 100:
        return float(round(value))
    step = 10 ** (int(math.floor(math.log10(value))) - 2)
    return float(round(value / step) * step)


def local_text(amount, source: str, target: str) -> str:
    """« 25 CAD » pour 16 EUR ; '' si la monnaie est la même ou si on ne sait pas."""
    if not source or not target or source.upper() == target.upper():
        return ""
    value = convert(amount, source, target)
    if value is None:
        return ""
    v = rounded(value)
    if v <= 0:
        return ""
    text = f"{v:,.0f}".replace(",", "\u202f") if v == int(v) else f"{v:.1f}"
    return f"{text}\u00a0{target.upper()}"
