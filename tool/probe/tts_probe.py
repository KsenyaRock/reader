"""Тимчасова проба 09.12.2026: швидкість Edge TTS для різних голосів (без секретів)."""
import asyncio, sys, time
import edge_tts

TEXT_EN = ("“When you’re being an absolute asshole !” She shoved his shoulder. He pities me, the friendless Slytherin. "
           "My eyes are cold when I look at him, and I say nothing at all. ") * 6
TEXT_UK = "Це перевірка швидкості озвучки. Він прийшов додому дуже пізно ввечері, коли всі вже спали. " * 6

async def one(voice, text, n):
    t = time.time()
    try:
        await asyncio.wait_for(edge_tts.Communicate(text, voice).save(f"/tmp/p_{voice}_{n}.mp3"), 90)
        return f"ok {time.time() - t:5.1f}s"
    except Exception as e:
        return f"FAIL {type(e).__name__} {time.time() - t:5.1f}s"

async def main():
    print("edge-tts", edge_tts.__version__ if hasattr(edge_tts, "__version__") else "?", flush=True)
    for voice, text in [("en-GB-SoniaNeural", TEXT_EN), ("en-US-AvaNeural", TEXT_EN), ("en-US-JennyNeural", TEXT_EN), ("uk-UA-PolinaNeural", TEXT_UK)]:
        seq = [await one(voice, text, i) for i in range(3)]
        par = await asyncio.gather(*(one(voice, text, 10 + i) for i in range(6)))
        print(f"{voice:22s} послідовно: {seq} | 6 паралельно: {par}", flush=True)

asyncio.run(main())
