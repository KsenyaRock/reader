"""Три способи розставити наголоси для HolosTTS (тест 26.11.2026):
base   — словник ukrainian-word-stress (як зараз; на неоднозначних словах ставить обидва наголоси або вгадує);
cross  — те саме, але омографи зі словника aloudreader/uk-stress-crossencoder вибираються за змістом абзацу;
manual — те саме, але пастки виправлено вручну (TEXT_MANUAL): межа того, що голос може дати з ідеальними наголосами."""
import re
import unicodedata

ACUTE = "́"
WORD = re.compile(r"[\w'’ʼ" + ACUTE + r"-]+", re.UNICODE)


def plain(s):
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", s).replace(ACUTE, ""))


def tokens(s):
    """Слова з позиціями (апостроф і дефіс усередині слова)."""
    return [(m.start(), m.end(), m.group()) for m in WORD.finditer(s)]


def merge(base, fixes):
    """base: абзац з наголосами словника; fixes: {номер слова: слово з наголосом}. Замінює слова за номером,
    зберігаючи велику літеру й розділові знаки."""
    out, last = [], 0
    for i, (a, b, w) in enumerate(tokens(base)):
        out.append(base[last:a])
        f = fixes.get(i)
        if f and plain(f).lower() != plain(w).lower():   # інше слово (зсув нумерації): не чіпаємо
            f = None
        if f:
            f = f[0].upper() + f[1:] if w[:1].isupper() else f
        out.append(f or w)
        last = b
    out.append(base[last:])
    return "".join(out)


def manual_fixes(manual):
    """Слова, в яких у TEXT_MANUAL стоїть наголос."""
    return {i: w for i, (_, _, w) in enumerate(tokens(manual)) if ACUTE in unicodedata.normalize("NFD", w)}


class Cross:
    def __init__(self, note):
        import json
        from huggingface_hub import hf_hub_download
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        rid = "aloudreader/uk-stress-crossencoder"
        self.tok = AutoTokenizer.from_pretrained(rid)
        self.model = AutoModelForSequenceClassification.from_pretrained(rid).eval()
        man = json.load(open(hf_hub_download(rid, "serving_manifest.json"), encoding="utf-8"))
        self.forms, self.thr, self.log = man["forms"], float(man.get("threshold", 0.5)), []

    def fixes(self, par):
        import torch
        par = plain(par)
        toks = tokens(par)
        res = {}
        for i, (a, b, w) in enumerate(toks):
            form = self.forms.get(w.lower())
            if not form:
                continue
            ctx = par[:a] + "⟦" + w + "⟧" + par[b:]
            cands = form["candidates"]
            enc = self.tok([ctx] * len(cands), [f"{c['stressed']}: {c.get('definition', '')}" for c in cands],
                           padding=True, truncation=True, max_length=192, return_tensors="pt")
            with torch.inference_mode():
                logits = self.model(**enc).logits.squeeze(-1).tolist()
            if isinstance(logits, float):
                logits = [logits]
            best = {}
            for c, s in zip(cands, logits):
                if c["signature"] not in best or s > best[c["signature"]][0]:
                    best[c["signature"]] = (s, c["stressed"])
            ranked = sorted(best.values(), reverse=True)
            if len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= self.thr:
                res[i] = ranked[0][1]
                self.log.append(f"{w}->{ranked[0][1].replace(ACUTE, chr(39))} ({ranked[0][0] - (ranked[1][0] if len(ranked) > 1 else 0):.1f})")
            else:
                self.log.append(f"{w}->?({ranked[0][1].replace(ACUTE, chr(39))}/{ranked[1][1].replace(ACUTE, chr(39))})")
        return res


def variants(text, manual, note, want=("base", "cross", "manual")):
    from ukrainian_word_stress import Stressifier
    st = Stressifier()
    base = [st(p) for p in text]
    out = {"base": base}
    if "cross" in want:
        try:
            cx = Cross(note)
            out["cross"] = [merge(b, cx.fixes(p)) for b, p in zip(base, text)]
            note("notice", "crossencoder вибрав: " + "; ".join(cx.log))
        except Exception as e:  # noqa: BLE001
            note("warning", f"crossencoder не вдався: {type(e).__name__}: {str(e)[:300]}")
    if "manual" in want:
        out["manual"] = [merge(b, manual_fixes(m)) for b, m in zip(base, manual)]
    for k, v in out.items():
        note("notice", f"НАГОЛОСИ {k}: " + " ".join(v).replace(ACUTE, "'")[:1500])
    return out
