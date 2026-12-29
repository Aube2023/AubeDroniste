"""Image d'un site web par Chrome sans fenêtre, pour l'aperçu des fiches.

Bibliothèque standard seulement, sans Flask, ni base, ni config : le même fichier
sert au serveur de développement (site_preview.py) et, copié à part, à la tâche
du Mac qui fait les images de la production (tools/apercus_prod.py).

Chrome est piloté par ses tuyaux (--remote-debugging-pipe) : aucun port ouvert.
Chaque requête de la page (images, scripts, redirections) est refusée si elle
vise une adresse privée ou locale : l'adresse de départ vient d'un membre.
"""
import base64
import fcntl
import ipaddress
import json
import os
import re
import select
import shutil
import socket
import subprocess
import tempfile
import time
from typing import Optional
from urllib.parse import urlsplit

VIEW_W, VIEW_H, SCALE = 1280, 800, 1.5
LOAD_TIMEOUT_S = 25      # chargement de la page
SETTLE_S = 6             # polices, images, animations d'entrée et écrans de chargement après « load »
TOTAL_TIMEOUT_S = 60     # au-delà, Chrome est arrêté

# Page de blocage d'un pare-feu : l'image n'aurait rien à voir avec le site.
_BLOCKED_TITLE = re.compile(
    r"just a moment|attention required|access denied|forbidden|captcha|are you (a )?human|"
    r"un instant|checking your browser|error 5\d\d|bad gateway", re.I)


class PreviewError(Exception):
    """Capture impossible ; le message est un code court, gardé en base."""


# ---------------------------------------------------------------------------
# Adresses
# ---------------------------------------------------------------------------

def _host(url: str) -> str:
    try:
        return (urlsplit(url or "").hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def public_host(host: str, cache: Optional[dict] = None) -> bool:
    """Vrai si TOUTES les adresses de `host` sont publiques (jamais 127.0.0.1,
    10.x, les métadonnées d'un hébergeur, ni un nom du réseau local)."""
    if cache is not None and host in cache:
        return cache[host]
    ok = False
    if host:
        try:
            infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
            ok = bool(infos) and all(ipaddress.ip_address(str(i[4][0]).split("%")[0]).is_global for i in infos)
        except (OSError, ValueError, UnicodeError):
            ok = False
    if cache is not None:
        cache[host] = ok
    return ok


def can_embed(url: str, status: int, headers: dict, ours: str = "") -> bool:
    """Le site accepte-t-il d'être affiché dans une page de `ours` (notre adresse) ?"""
    h = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    if not url.startswith("https://") or not 200 <= status < 400:
        return False
    if _host(url) == _host(ours):
        return False
    # Plusieurs en-têtes CSP arrivent séparés par des retours à la ligne ou des
    # virgules : chacun doit nous accepter.
    ancestors = re.findall(r"frame-ancestors([^;,\n]*)", h.get("content-security-policy", ""), re.I)
    ours = ours.rstrip("/").lower()      # un site peut n'accepter que nous
    if ancestors:      # frame-ancestors l'emporte sur X-Frame-Options
        accepted = {"*", "https:"} | ({ours, "https://*." + ours.split(".", 1)[-1]} if ours else set())
        return all(accepted & set(a.lower().split()) for a in ancestors)
    return not h.get("x-frame-options", "").strip()


# ---------------------------------------------------------------------------
# Chrome sans fenêtre, par ses tuyaux
# ---------------------------------------------------------------------------

def _high_pipe() -> tuple:
    """Un tuyau dont les numéros sont au-dessus de 9 : le relais « sh » occupe 3 et 4."""
    ends = []
    for fd in os.pipe():
        ends.append(fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 10))
        os.close(fd)
    return tuple(ends)


class _Chrome:
    """Un Chrome jetable : messages JSON séparés par un octet nul, commandes sur
    le descripteur 3, réponses et événements sur le descripteur 4."""

    def __init__(self, binary: str):
        self.profile = tempfile.mkdtemp(prefix="aubepilot-apercu-")
        self.deadline = time.monotonic() + TOTAL_TIMEOUT_S
        to_child_r, self._w = _high_pipe()
        self._r, from_child_w = _high_pipe()
        args = [binary, "--headless=new", "--remote-debugging-pipe", f"--user-data-dir={self.profile}",
                "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync",
                "--disable-background-networking", "--disable-component-update", "--hide-scrollbars",
                "--mute-audio", "--use-mock-keychain", "--password-store=basic", "--disable-dev-shm-usage",
                "about:blank"]
        try:
            # Le petit relais « sh » pose nos deux tuyaux sur 3 et 4 sans preexec_fn
            # (interdit de fait dans un programme à plusieurs fils).
            self.proc = subprocess.Popen(
                ["/bin/sh", "-c", f'exec "$0" "$@" 3<&{to_child_r} 4>&{from_child_w}', *args],
                pass_fds=(to_child_r, from_child_w), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as exc:
            os.close(self._w)
            os.close(self._r)
            shutil.rmtree(self.profile, ignore_errors=True)
            raise PreviewError("chrome_missing") from exc
        finally:
            os.close(to_child_r)
            os.close(from_child_w)
        self._buf = b""
        self._id = 0
        self.session = None
        self.on_event = lambda _msg: None

    def _send(self, method: str, params: Optional[dict] = None) -> int:
        self._id += 1
        msg = {"id": self._id, "method": method, "params": params or {}}
        if self.session:
            msg["sessionId"] = self.session
        try:
            os.write(self._w, json.dumps(msg).encode() + b"\0")
        except OSError as exc:
            raise PreviewError("chrome_stopped") from exc
        return self._id

    def _next(self, until: float) -> Optional[dict]:
        """Prochain message, ou None si `until` est passé."""
        while b"\0" not in self._buf:
            left = min(until, self.deadline) - time.monotonic()
            if left <= 0:
                if time.monotonic() >= self.deadline:
                    raise PreviewError("timeout")
                return None
            if not select.select([self._r], [], [], left)[0]:
                continue
            chunk = os.read(self._r, 1 << 16)
            if not chunk:
                raise PreviewError("chrome_stopped")
            self._buf += chunk
        raw, self._buf = self._buf.split(b"\0", 1)
        return json.loads(raw)

    def call(self, method: str, params: Optional[dict] = None) -> dict:
        want = self._send(method, params)
        while True:
            msg = self._next(self.deadline)
            if msg is None:
                raise PreviewError("timeout")
            if msg.get("id") == want:
                if "error" in msg:
                    raise PreviewError("chrome:" + str(msg["error"].get("message"))[:80])
                return msg.get("result") or {}
            self.on_event(msg)

    def pump(self, seconds: float, stop=lambda: False) -> None:
        """Traite les événements pendant `seconds`, ou jusqu'à ce que stop() soit vrai."""
        until = time.monotonic() + seconds
        while not stop():
            msg = self._next(until)
            if msg is None:
                return
            self.on_event(msg)

    def close(self) -> None:
        try:
            os.killpg(self.proc.pid, 15)
        except OSError:
            pass
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(self.proc.pid, 9)
            except OSError:
                pass
            self.proc.wait()
        os.close(self._w)
        os.close(self._r)
        shutil.rmtree(self.profile, ignore_errors=True)


_READ_PAGE = """(() => {
  const m = n => (document.querySelector(`meta[name="${n}"],meta[property="${n}"]`) || {}).content || '';
  return JSON.stringify({title: m('og:site_name') && document.title.length > 90 ? m('og:site_name') : document.title,
                         description: m('description') || m('og:description'), url: location.href});
})()"""


def _tidy(text: str, limit: int) -> Optional[str]:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:|-·") + "…"
    return text or None


def capture(url: str, binary: str, ours: str = "") -> dict:
    """Ouvre `url` et rend {final_url, title, description, can_embed, image}
    (image : octets WebP) avec le Chrome `binary`. Lève PreviewError si le site ne se montre pas."""
    if not binary:
        raise PreviewError("chrome_missing")
    hosts: dict = {}
    if not public_host(_host(url), hosts):
        raise PreviewError("address")
    chrome = _Chrome(binary)
    try:
        page = {"loaded": False, "doc": None, "frame": None}

        def on_event(msg):
            method, p = msg.get("method"), msg.get("params") or {}
            if method == "Fetch.requestPaused":
                target = p["request"]["url"]
                ok = target.startswith(("data:", "blob:")) or (
                    target.startswith(("http://", "https://")) and public_host(_host(target), hosts))
                if ok:
                    chrome._send("Fetch.continueRequest", {"requestId": p["requestId"]})
                else:
                    chrome._send("Fetch.failRequest", {"requestId": p["requestId"], "errorReason": "AccessDenied"})
            elif method == "Page.loadEventFired":
                page["loaded"] = True
            elif method == "Page.javascriptDialogOpening":
                chrome._send("Page.handleJavaScriptDialog", {"accept": False})
            elif method == "Network.responseReceived" and p.get("type") == "Document" \
                    and p.get("frameId") == page["frame"]:
                page["doc"] = p["response"]

        chrome.on_event = on_event
        target = chrome.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        chrome.session = chrome.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        page["frame"] = target      # le cadre principal porte le numéro de l'onglet
        version = chrome.call("Browser.getVersion")
        chrome.call("Network.enable")
        chrome.call("Page.enable")
        chrome.call("Fetch.enable", {"patterns": [{"urlPattern": "*"}]})
        # « HeadlessChrome » fait refuser la page par beaucoup de sites ; on garde
        # un nom d'aperçu, sans rien d'autre sur nous.
        chrome.call("Network.setUserAgentOverride", {
            "userAgent": version["userAgent"].replace("HeadlessChrome", "Chrome") + " SitePreview/1.0"})
        chrome.call("Emulation.setDeviceMetricsOverride", {
            "width": VIEW_W, "height": VIEW_H, "deviceScaleFactor": SCALE, "mobile": False})
        nav = chrome.call("Page.navigate", {"url": url})
        if nav.get("errorText"):
            raise PreviewError("unreachable")
        chrome.pump(LOAD_TIMEOUT_S, lambda: page["loaded"])
        chrome.pump(SETTLE_S)
        doc = page["doc"]
        if not doc:
            raise PreviewError("unreachable")
        status = int(doc.get("status") or 0)
        info = json.loads(chrome.call("Runtime.evaluate", {"expression": _READ_PAGE, "returnByValue": True})
                          .get("result", {}).get("value") or "{}")
        if status >= 400 or _BLOCKED_TITLE.search(info.get("title") or ""):
            raise PreviewError(f"http_{status}" if status >= 400 else "blocked")
        shot = base64.b64decode(chrome.call("Page.captureScreenshot", {"format": "webp", "quality": 80})["data"])
        final = info.get("url") or doc["url"]
        if not final.startswith(("http://", "https://")):
            raise PreviewError("unreachable")
        return {"final_url": final[:500], "title": _tidy(info.get("title"), 110),
                "description": _tidy(info.get("description"), 220),
                "can_embed": can_embed(final, status, doc.get("headers") or {}, ours),
                "image": shot}
    finally:
        chrome.close()
