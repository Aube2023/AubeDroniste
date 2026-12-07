"""Archive ZIP fabriquee a la volee, sans fichier temporaire.

zipfile sait ecrire dans un flux non positionnable (descripteurs de donnees
apres chaque fichier, ZIP64 force pour les gros fichiers) : on lui donne un
tampon que l'on vide au fur et a mesure vers la reponse HTTP. Sans
compression (ZIP_STORED) : photos et videos le sont deja, et le processeur du
serveur reste libre.
"""
import os
import zipfile

CHUNK = 1024 * 1024


class _Sink:
    """Flux en ecriture seule que zipfile remplit et que l'on vide."""

    def __init__(self):
        self.buf = bytearray()
        self.pos = 0

    def write(self, b):
        self.buf += b
        self.pos += len(b)
        return len(b)

    def tell(self):
        return self.pos

    def flush(self):
        pass

    def take(self) -> bytes:
        out = bytes(self.buf)
        self.buf.clear()
        return out


def _unique(name: str, seen: set) -> str:
    base, ext = os.path.splitext(name or "fichier")
    cand, n = name or "fichier", 2
    while cand.lower() in seen:
        cand = f"{base} ({n}){ext}"
        n += 1
    seen.add(cand.lower())
    return cand


def stream(files):
    """files : [(chemin_disque, nom_dans_l_archive), ...] -> morceaux bytes."""
    sink = _Sink()
    seen: set = set()
    with zipfile.ZipFile(sink, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
        for path, arcname in files:
            arcname = _unique(os.path.basename(arcname or os.path.basename(path)), seen)
            info = zipfile.ZipInfo.from_file(path, arcname)
            info.compress_type = zipfile.ZIP_STORED
            with open(path, "rb") as src, zf.open(info, "w", force_zip64=True) as dst:
                while True:
                    chunk = src.read(CHUNK)
                    if not chunk:
                        break
                    dst.write(chunk)
                    if len(sink.buf) >= CHUNK:
                        yield sink.take()
            yield sink.take()
    rest = sink.take()
    if rest:
        yield rest
