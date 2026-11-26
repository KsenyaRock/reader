"""Розвідка (тимчасово): як ukrainian-word-stress ставить наголоси на тексті з пастками і яка будова serving_manifest.json crossencoder."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from text import TEXT  # noqa: E402


def note(m):
    print("::notice::" + m.replace("\n", " ")[:1800], flush=True)


from ukrainian_word_stress import Stressifier  # noqa: E402
st = Stressifier()
for p in TEXT:
    note("STRESS " + st(p).replace("́", "'"))
from huggingface_hub import hf_hub_download  # noqa: E402
m = json.load(open(hf_hub_download("aloudreader/uk-stress-crossencoder", "serving_manifest.json")))


def shape(x, d=0):
    if isinstance(x, dict):
        ks = list(x)[:8]
        return "{" + ", ".join(f"{k!r}: {shape(x[k], d + 1) if d < 3 else '…'}" for k in ks) + (f", …(+{len(x) - 8})" if len(x) > 8 else "") + "}"
    if isinstance(x, list):
        return f"[{len(x)}× " + (shape(x[0], d + 1) if x and d < 3 else "") + "]"
    return repr(x)[:80]


note("MANIFEST " + shape(m))
blob = json.dumps(m, ensure_ascii=False)
for w in ("замок", "атлас", "мука", "заплачу", "дорогою", "дорогу", "договір", "хаос", "ребуси"):
    i = blob.find('"' + w + '"')
    note(f"WORD {w}: " + (blob[i:i + 700] if i >= 0 else "немає"))
cfg = hf_hub_download("aloudreader/uk-stress-crossencoder", "training_run.json")
note("TRAINING " + open(cfg).read()[:1500])
