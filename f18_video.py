#!/usr/bin/env python3
"""Voz de los reels de fotos de Coordenada 18 Farándula (f18_clip.reel_de_fotos la usa).

Voz: es-DO-RamonaNeural (Microsoft, dominicana; la variable VOZ la cambia). Si falla, la voz de Gemini.
"""
import asyncio
import base64
import os
import subprocess
import wave

import requests

VOZ = os.getenv("VOZ", "").strip() or "es-DO-RamonaNeural"
VOZ_GEMINI = "Kore"
MODELOS_TTS = ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"]
MAX_SEG = 19.0  # la gente se va entre el segundo 3 y el 9: el reel tiene que ser corto


def log(*a):
    print(*a, flush=True)


def duracion(ruta):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", ruta], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


# ----------------------------------------------------------------------------- voz

async def _edge(texto, ruta, velocidad):
    import edge_tts
    try:
        com = edge_tts.Communicate(texto, VOZ, rate=velocidad, boundary="WordBoundary")
    except TypeError:  # versiones viejas de edge-tts
        com = edge_tts.Communicate(texto, VOZ, rate=velocidad)
    palabras = []
    with open(ruta, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                ini = ch["offset"] / 1e7
                palabras.append((ch["text"], ini, ini + ch["duration"] / 1e7))
    return palabras


def voz_microsoft(texto, ruta):
    palabras = asyncio.run(_edge(texto, ruta, "+10%"))
    if duracion(ruta) > MAX_SEG:
        palabras = asyncio.run(_edge(texto, ruta, "+20%"))
    if os.path.getsize(ruta) < 2000:
        raise RuntimeError("la voz de Microsoft no devolvió audio")
    return palabras


def voz_gemini(texto, ruta_wav):
    clave = os.environ["GEMINI_API_KEY"]
    ultimo = ""
    for modelo in MODELOS_TTS:
        cuerpo = {
            "contents": [{"parts": [{"text": "Lee esto como una presentadora dominicana de farándula, "
                                             "con energía, picardía y ritmo ágil:\n\n" + texto}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": VOZ_GEMINI}}},
            },
        }
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                          json=cuerpo, timeout=(10, 120),
                          headers={"x-goog-api-key": clave, "Content-Type": "application/json"})
        if r.status_code != 200:
            ultimo = f"{modelo} HTTP {r.status_code}: {r.text[:150]}"
            continue
        try:
            datos = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
        except (KeyError, IndexError, ValueError):
            ultimo = f"{modelo}: respuesta sin audio"
            continue
        with wave.open(ruta_wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(base64.b64decode(datos))
        return
    raise RuntimeError(f"voz de Gemini: {ultimo}")


def tiempos_aproximados(texto, total, inicio=0.15):
    palabras = texto.split()
    pesos = [len(p) + 2 for p in palabras]
    escala = (total - inicio - 0.2) / max(1, sum(pesos))
    t, out = inicio, []
    for p, w in zip(palabras, pesos):
        out.append((p, t, t + w * escala))
        t += w * escala
    return out


def preparar_voz(texto, carpeta):
    """Devuelve (ruta_audio o None, palabras con tiempos, duración del video)."""
    mp3 = os.path.join(carpeta, "voz.mp3")
    try:
        palabras = voz_microsoft(texto, mp3)
        dur = duracion(mp3)
        if not palabras:
            palabras = tiempos_aproximados(texto, dur)
        log(f"    voz: {VOZ} ({dur:.1f} s)")
        return mp3, palabras, dur + 0.9
    except Exception as e:  # noqa: BLE001
        log(f"    voz de Microsoft falló: {e}")
    wav = os.path.join(carpeta, "voz.wav")
    try:
        voz_gemini(texto, wav)
        dur = duracion(wav)
        log(f"    voz: Gemini ({dur:.1f} s)")
        return wav, tiempos_aproximados(texto, dur), dur + 0.9
    except Exception as e:  # noqa: BLE001
        log(f"    voz de Gemini falló: {e}")
    dur = min(40.0, max(15.0, len(texto.split()) / 2.6))
    log("    sin voz: subtítulos a ritmo de lectura")
    return None, tiempos_aproximados(texto, dur), dur
