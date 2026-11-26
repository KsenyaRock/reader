#!/usr/bin/env python3
"""Тест голосів HolosTTS (patriotyk, MIT): озвучує текст з пастками всіма готовими голосами моделі,
додає Edge Polina як еталон і кладе результат у читалку книгою «Тест голосів HolosTTS» (розділ = голос).
Лише для домашнього прослуховування. Запуск: workflow holos-test.yml (push у dev). Секрети ті самі, що в voice.yml."""
import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import wave
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from text import TEXT, TEXT_MANUAL  # noqa: E402

SR = 24000
OUT = Path(os.environ.get("VT_OUT", tempfile.mkdtemp(prefix="holos_")))
OUT.mkdir(parents=True, exist_ok=True)


def note(kind, msg):
    print(f"::{kind}::{msg}", flush=True)


def ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return "ffmpeg"


def to_mp3(src, dst):
    """Той самий формат, що в книгах читалки: 24 кГц, 48 кбіт/с, моно (чесне порівняння)."""
    subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "24000", "-b:a", "48k", "-write_xing", "0", "-id3v2_version", "0", str(dst)], check=True)


def sentences(par):
    """Автор моделі радить синтезувати довгий текст по реченню."""
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+", par) if s.strip()]


def write_wav(path, chunks, pause_s=0.35, par_pause_s=0.7):
    import numpy as np
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        for kind, data in chunks:
            if kind == "pause":
                w.writeframes(b"\x00\x00" * int(SR * (par_pause_s if data else pause_s)))
            else:
                a = np.clip(np.asarray(data, dtype="float32").reshape(-1), -1, 1)
                w.writeframes((a * 32767).astype("<i2").tobytes())


def edge_reference(results):
    try:
        import edge_tts
        dst = OUT / "000_edge.mp3"
        tmp = OUT / "edge_raw.mp3"
        asyncio.run(edge_tts.Communicate("\n\n".join(TEXT), "uk-UA-PolinaNeural").save(str(tmp)))
        to_mp3(tmp, dst)
        results.append((dst, "Еталон · Edge Polina (як зараз)"))
        note("notice", "OK Edge Polina")
    except Exception as e:  # noqa: BLE001
        note("warning", f"Edge-еталон не вдався: {type(e).__name__}: {str(e)[:200]}")


def holos(results):
    import torch
    from holos.models import HolosTTS
    from ipa_uk import ipa
    from ukrainian_word_stress import Stressifier

    torch.set_num_threads(os.cpu_count() or 4)
    t0 = time.time()
    model = HolosTTS("patriotyk/HolosTTS", device="cpu")
    note("notice", f"HolosTTS завантажено за {time.time() - t0:.0f} с")
    import stress
    want = [v.strip() for v in os.environ.get("HOLOS_VARIANTS", "base,cross,manual").split(",") if v.strip()]
    texts = stress.variants(TEXT, TEXT_MANUAL, note, want)
    label = {"base": "як зараз", "cross": "наголоси crossencoder", "manual": "ідеальні наголоси"}
    voices = list(model.list_voices())
    only = [v.strip() for v in os.environ.get("HOLOS_VOICES", "").split(",") if v.strip()]
    if only:
        voices = [v for v in voices if str(v) in only or str(v).split("_")[-1] in only]
    note("notice", f"Голоси: {', '.join(map(str, voices))}; варіанти: {', '.join(texts)}")
    n = 0
    for v in voices:
        for var in [w for w in want if w in texts]:
            n += 1
            try:
                t1 = time.time()
                chunks = []
                for pi, par in enumerate(texts[var]):
                    if pi:
                        chunks.append(("pause", True))
                    for si, sent in enumerate(sentences(par)):
                        if si:
                            chunks.append(("pause", False))
                        with torch.inference_mode():
                            a = model.generate(ipa(sent), voice=v, speed=1.0)
                        a = a.squeeze().cpu().numpy() if hasattr(a, "cpu") else a
                        chunks.append(("audio", a))
                wav = OUT / f"{n:03d}.wav"
                write_wav(wav, chunks)
                with wave.open(str(wav)) as w:
                    dur = w.getnframes() / SR
                spent = time.time() - t1
                dst = OUT / f"{n:03d}_holos.mp3"
                to_mp3(wav, dst)
                wav.unlink()
                short = str(v).split("_")[-1]
                results.append((dst, f"Holos {short} · {label[var]}"))
                note("notice", f"OK {v} {var}: звук {dur:.0f} с, синтез {spent:.0f} с")
            except Exception as e:  # noqa: BLE001
                note("warning", f"FAIL {v} {var}: {type(e).__name__}: {str(e)[:200]}")


def mp3_dur(path):
    from mutagen.mp3 import MP3
    return MP3(str(path)).info.length


def build(results, zip_path):
    if not results:
        raise SystemExit("Жоден голос не озвучився")
    chapters = []
    stamp = time.strftime("%d.%m %H:%M")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as z:
        for n, (src, title) in enumerate(results, 1):
            fname = f"{n:03d}.mp3"
            from audiobook_tool import strip_mp3_tags   # як у справжній озвучці: без ID3 і Xing, інакше Safari збивається на розділах
            z.writestr(fname, strip_mp3_tags(Path(src).read_bytes()))
            chapters.append({"file": fname, "title": title, "duration": round(mp3_dur(src), 1)})
        man = {"id": hashlib.sha1(("holos" + stamp).encode()).hexdigest()[:10], "title": f"Тест наголосів HolosTTS ({stamp})",
               "author": "Тест", "created": time.strftime("%Y-%m-%d"), "chapters": chapters}
        z.writestr("manifest.json", json.dumps(man, ensure_ascii=False, indent=1))
    return man


def main():
    results = []
    edge_reference(results)
    try:
        holos(results)
    except Exception as e:  # noqa: BLE001
        import traceback
        tb = traceback.format_exc().strip().splitlines()
        note("error", f"HolosTTS: {type(e).__name__}: {str(e)[:300]} | " + " / ".join(x.strip() for x in tb[-6:])[:900])
        try:
            import importlib
            import pkgutil
            hp = importlib.import_module("holos")
            note("notice", "holos modules: " + ",".join(m.name for m in pkgutil.walk_packages(hp.__path__, "holos."))[:600])
        except Exception as e2:  # noqa: BLE001
            note("notice", f"holos не імпортується: {e2}")
    if not any(t.startswith("Holos") for _, t in results):
        raise SystemExit("Жоден голос HolosTTS не озвучився, книгу не публікую")
    zip_path = OUT / "holos-test.audiobook.zip"
    man = build(results, zip_path)
    note("notice", f"Книга: {len(man['chapters'])} розділів")
    if os.environ.get("R2_ENDPOINT"):
        import audiobook_tool as T
        import cloud_job as C
        link = T.publish(zip_path, cfg=C.storage_from_env(), nc=C.notify_from_env(), clipboard=False)
        if not link:
            raise SystemExit("Завантажити в сховище не вдалося")
        note("notice", "Книгу завантажено, сповіщення надіслано")


if __name__ == "__main__":
    main()
