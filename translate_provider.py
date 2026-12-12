"""Fournisseur de traduction automatique : un seul point d'entrée.

Tout ce qu'AubePilot fait traduire (titres des réalisations, présentation des
pilotes, forfaits) passe par `translate_text(text, src, dst)`. Le moteur est
choisi par la variable d'environnement AUBEPILOT_TRANSLATE_PROVIDER :

- `mymemory` (défaut) : MyMemory (Translated, Italie), gratuit, sans clé ;
  traduction machine seule (`onlyprivate=1`, cf. autotranslate.py).

Brancher un moteur maison (Argos Translate, LibreTranslate hébergé chez nous) :
écrire une fonction `def _mon_moteur(text, src, dst) -> str` qui respecte le
même contrat, l'ajouter à PROVIDERS, puis poser
AUBEPILOT_TRANSLATE_PROVIDER=<nom>. Rien d'autre à toucher : cache, file
d'attente, affichage et ménage restent dans autotranslate.py.

Contrat d'un moteur :
- retourne la traduction, ou '' quand il n'en a pas (le texte d'origine est
  alors gardé et mis en cache, pour ne pas le redemander) ;
- lève `Unavailable(pause)` en cas de panne ou de quota : le service se tait
  `pause` secondes ;
- ne reçoit que le texte, déjà public, et les deux codes de langue (ceux
  d'i18n.SUPPORTED) : ni compte, ni nom, ni adresse IP de visiteur.
"""
import html
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from config import MYMEMORY_URL, TRANSLATE_PROVIDER
from geocode import CONTACT, USER_AGENT

log = logging.getLogger("aubepilot.translate")

TIMEOUT_S = 8.0
BACKOFF_S = 600               # panne réseau : on se tait 10 minutes
MAX_LEN = 200                 # plancher de longueur d'une traduction (titres)
_MYMEMORY_CODES = {"zh": "zh-CN", "zh-hant": "zh-TW"}   # codes MyMemory qui diffèrent des nôtres


class Unavailable(Exception):
    """Le moteur ne répond pas ou refuse (quota) : se taire `pause` secondes."""

    def __init__(self, pause: float):
        super().__init__(pause)
        self.pause = pause


def until_tomorrow() -> float:
    """Secondes jusqu'à minuit UTC passé de cinq minutes (remise du quota)."""
    now = datetime.now(timezone.utc)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
    return (tomorrow - now).total_seconds()


def tidy(src: str, out: str) -> str:
    """MyMemory rend sa traduction en minuscules (« rem bridge ») : on remet
    les mots que le pilote a écrits avec une majuscule (« Rem », « Crémazie »,
    des noms propres) et la casse de la première lettre de l'original."""
    out = html.unescape(out).strip()
    for word in set(re.findall(r"\w+", src)):
        if word != word.lower():
            out = re.sub(r"\b" + re.escape(word.lower()) + r"\b", word, out)
    if out and src[:1].isupper():
        out = out[:1].upper() + out[1:]
    return out[:max(MAX_LEN, 3 * len(src))]


def _mymemory(text: str, src: str, dst: str) -> str:
    params = {"q": text,
              "langpair": f"{_MYMEMORY_CODES.get(src, src)}|{_MYMEMORY_CODES.get(dst, dst)}",
              "mt": "1", "onlyprivate": "1"}
    if CONTACT:
        params["de"] = CONTACT
    req = urllib.request.Request(MYMEMORY_URL + "?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        log.warning("MyMemory HTTP %s pour %s|%s", exc.code, src, dst)
        raise Unavailable(until_tomorrow() if exc.code == 429 else BACKOFF_S)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        log.warning("MyMemory indisponible : %s", exc)
        raise Unavailable(BACKOFF_S)
    status = str(data.get("responseStatus"))
    if data.get("quotaFinished") or status == "429":
        log.warning("MyMemory : quota du jour épuisé")
        raise Unavailable(until_tomorrow())
    if status != "200":
        # 403 : paire de langues refusée, texte invalide. Rien à traduire.
        log.info("MyMemory %s pour %s|%s : %s", status, src, dst, data.get("responseDetails"))
        return ""
    for match in data.get("matches") or []:
        if match.get("created-by") == "MT!" and match.get("translation"):
            return tidy(text, str(match["translation"]))
    return ""


PROVIDERS = {
    "mymemory": _mymemory,
}


def translate_text(text: str, src: str, dst: str) -> str:
    """Traduit `text` de `src` vers `dst` avec le moteur choisi par
    AUBEPILOT_TRANSLATE_PROVIDER. Voir le contrat en tête du module."""
    engine = PROVIDERS.get(TRANSLATE_PROVIDER)
    if engine is None:
        log.error("moteur de traduction inconnu : %r (AUBEPILOT_TRANSLATE_PROVIDER)", TRANSLATE_PROVIDER)
        raise Unavailable(BACKOFF_S)
    return engine(text, src, dst)
