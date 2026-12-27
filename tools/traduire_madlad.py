#!/usr/bin/env python3
"""Moteur de traduction automatique libre (MADLAD-400 3B de Google, licence Apache 2.0,
donc utilisable commercialement ; NLLB est NON commercial), sans quota ni service extérieur.
Tourne sur l'OVH (ubuntu@15.235.81.76, ~/aube-traduction : venv avec ctranslate2,
sentencepiece, sacrebleu).

MESURÉ le 2026-12-27 : ~50 textes/min avec la note (4 cœurs, 5,8 Go de mémoire).
Bon en espagnol, serbe, géorgien ; faux sur les mots du métier ailleurs (« pilote de drone »
-> « passager » en amharique, « dispute » -> « procès » en allemand, « net du pilote » ->
« réseau du pilote ») et la note ne les attrape pas tous. À NE PAS publier sans relecture :
c'est un outil de brouillon. Le modèle (3 Go) a été retiré du disque (95 % plein) ;
pour le remettre :
    cd ~/aube-traduction/madlad400-3b-ct2 && curl -sSLO \
      https://huggingface.co/santhosh/madlad400-3b-ct2/resolve/main/model.bin

Usage :
    venv/bin/python traduire.py entree.json sortie.json [--fils 4]
entree.json = [{"id": "...", "text": "texte anglais", "lang": "de"}, ...]
sortie.json = {"id": {"t": "traduction", "note": 0-100}}  (écrit au fur et à mesure : relancer reprend
où on en était). La note est le chrF entre l'anglais d'origine et la retraduction en anglais
de la traduction : sous ~45, la traduction est douteuse et ne doit pas aller sur le site.

Les {variables}, balises HTML, URL et adresses sont remplacées par des jetons
numérotés avant la traduction puis remises : le modèle ne peut pas les abîmer.
Une traduction qui perd un jeton est rendue vide (le site garde alors l'anglais).
"""
import json
import os
import re
import sys
import time

import ctranslate2
import sacrebleu
import sentencepiece as spm

ICI = os.path.dirname(os.path.abspath(__file__))
MODELE = os.path.join(ICI, "madlad400-3b-ct2")
# codes du site -> jeton de langue MADLAD
JETON = {"tl": "fil", "nb": "no", "zh-hant": "zh_Hant"}
PROTEGE = re.compile(r"\{[^{}]*\}|<[^<>]+>|https?://\S+|[\w.+-]+@[\w-]+\.[\w.]+|&[a-z]+;")

# Serbe : le site l'écrit en latin, MADLAD en cyrillique ; translittération 1 pour 1.
_SR = dict(zip("абвгдђежзијклљмнњопрстћуфхцчџшАБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШ",
               ["a", "b", "v", "g", "d", "đ", "e", "ž", "z", "i", "j", "k", "l", "lj", "m", "n", "nj", "o",
                "p", "r", "s", "t", "ć", "u", "f", "h", "c", "č", "dž", "š",
                "A", "B", "V", "G", "D", "Đ", "E", "Ž", "Z", "I", "J", "K", "L", "Lj", "M", "N", "Nj", "O",
                "P", "R", "S", "T", "Ć", "U", "F", "H", "C", "Č", "Dž", "Š"]))


def proteger(texte):
    pieces = []

    def remplace(m):
        pieces.append(m.group(0))
        return f"[{len(pieces) - 1}]"
    return PROTEGE.sub(remplace, texte), pieces


def restaurer(texte, pieces):
    for i, p in enumerate(pieces):
        jeton = f"[{i}]"
        if texte.count(jeton) != 1:
            return None
        texte = texte.replace(jeton, p)
    if re.search(r"\[\d+\]", texte):
        return None
    return texte


def _traduire(tr, lots):
    if not lots:
        return []
    longueur = max(len(x) for x in lots)
    return tr.translate_batch(lots, beam_size=2, max_input_length=0, no_repeat_ngram_size=4,
                              repetition_penalty=1.1, max_decoding_length=min(512, 3 * longueur + 12))


def sans_doublon(texte):
    """MADLAD répète parfois toute la phrase : « A. A. » ou « A A A » -> « A »."""
    t = texte.strip()
    mots = t.split()
    for u in range(1, len(mots) // 2 + 1):
        if len(mots) % u == 0 and mots == mots[:u] * (len(mots) // u):
            return " ".join(mots[:u])
    moitie = len(t) // 2
    for i in range(max(1, moitie - 2), moitie + 3):
        gauche, droite = t[:i].strip(), t[i:].strip()
        if gauche and gauche == droite:
            return gauche
    return t


def main():
    entree, sortie = sys.argv[1], sys.argv[2]
    fils = int(sys.argv[sys.argv.index("--fils") + 1]) if "--fils" in sys.argv else 4
    travaux = json.load(open(entree, encoding="utf-8"))
    fait = json.load(open(sortie, encoding="utf-8")) if os.path.exists(sortie) else {}
    reste = [t for t in travaux if t["id"] not in fait]
    sp = spm.SentencePieceProcessor(model_file=os.path.join(MODELE, "sentencepiece.model"))
    tr = ctranslate2.Translator(MODELE, device="cpu", compute_type="int8", intra_threads=fils)
    debut, n = time.time(), 0
    # par langue, phrases de longueur voisine ensemble
    reste.sort(key=lambda t: (t["lang"], len(t["text"])))
    lot = 12
    for i in range(0, len(reste), lot):
        paquet = reste[i:i + lot]
        sources, morceaux = [], []
        for t in paquet:
            # un texte sur plusieurs lignes : chaque ligne à part, recollées ensuite
            lignes = t["text"].split("\n")
            morceaux.append(len(lignes))
            for ligne in lignes:
                p, pieces = proteger(ligne)
                code = JETON.get(t["lang"], t["lang"])
                sources.append((sp.encode(f"<2{code}> {p}", out_type=str), pieces, ligne))
        a_traduire = [s for s, _, ligne in sources if ligne.strip()]
        res = _traduire(tr, a_traduire)
        res_it = iter(res)
        sorties = []
        for toks, pieces, ligne in sources:
            if not ligne.strip():
                sorties.append(ligne)
                continue
            brut = sans_doublon(sp.decode(next(res_it).hypotheses[0]))
            sorties.append(restaurer(brut, pieces))
        # retraduction en anglais de chaque ligne traduite, pour la note
        retour_src = [sp.encode("<2en> " + PROTEGE.sub("", x), out_type=str) for x in sorties if x]
        retour = iter(sp.decode(r.hypotheses[0]) for r in _traduire(tr, retour_src))
        retours = [next(retour) if x else None for x in sorties]
        k = 0
        for t, nb in zip(paquet, morceaux):
            lignes, rets = sorties[k:k + nb], retours[k:k + nb]
            k += nb
            if any(x is None for x in lignes):
                fait[t["id"]] = {"t": "", "note": 0}
                continue
            texte = "\n".join(lignes)
            if t["lang"] == "sr":
                texte = "".join(_SR.get(c, c) for c in texte)
            ref = PROTEGE.sub("", t["text"]).replace("\n", " ")
            hyp = " ".join(r for r in rets if r)
            note = sacrebleu.sentence_chrf(hyp, [ref]).score if ref.strip() else 100.0
            fait[t["id"]] = {"t": texte, "note": round(note, 1), "retour": hyp}
        n += len(paquet)
        with open(sortie + ".tmp", "w", encoding="utf-8") as f:
            json.dump(fait, f, ensure_ascii=False)
        os.replace(sortie + ".tmp", sortie)
        ecoule = time.time() - debut
        print(f"{n}/{len(reste)} textes, {ecoule / 60:.1f} min, reste ~{ecoule / n * (len(reste) - n) / 60:.0f} min",
              flush=True)


if __name__ == "__main__":
    main()
