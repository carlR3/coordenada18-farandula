"""Reels de Coordenada 18 Farándula con Remotion (carpeta reel/).

Mismo estilo que los reels del noticiero de Coordenada 18, con los colores de Farándula:
gancho en el primer segundo, un cambio de imagen cada ~2 segundos, la foto a pantalla completa
en movimiento, subtítulos palabra por palabra (los nombres resaltados en magenta), la cifra
un cierre que empalma con el inicio. Entre 25 y 35 segundos, con hasta 6 fotos.

Reemplaza al reel viejo (f18_video.render_reel), que eran las láminas del carrusel en video.
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata

from PIL import ImageEnhance, ImageFilter

import f18_clip
import f18_render
import f18_video

AQUI = os.path.dirname(os.path.abspath(__file__))
CARPETA = os.path.join(AQUI, "reel")
MAX_SEG = 36.0          # el reel debe quedar entre 25 y 35 segundos
VELOCIDAD = "+15%"      # Ramona con energía de presentadora
VELOCIDAD_MAX = "+25%"  # si aun así pasa de 36 segundos
PORTADA_SEG = 0.8       # segundo en que el gancho ya está quieto en pantalla: sirve de portada


def log(*a):
    print(*a, flush=True)


def ruta_portada(ruta_video):
    """Saca del reel el cuadro del gancho (PORTADA_SEG) como portada JPG.
    Devuelve la ruta, o None si no se pudo: el reel se publica igual, sin portada propia."""
    if not ruta_video or not os.path.exists(ruta_video):
        return None
    salida = os.path.splitext(ruta_video)[0] + "_portada.jpg"
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(PORTADA_SEG), "-i", ruta_video,
                        "-frames:v", "1", "-q:v", "2", salida], check=True, timeout=60)
    except (subprocess.SubprocessError, OSError) as e:
        log(f"    no se pudo sacar la portada del reel ({e})")
        return None
    return salida if os.path.exists(salida) else None


def disponible():
    """¿Se puede armar el reel? (hay Node y ffmpeg en la máquina)"""
    return bool(shutil.which("npx")) and bool(shutil.which("ffmpeg"))


SONIDOS = {
    # golpe del gancho, barrido de cada corte, campanita de la cifra y pulso de fondo (hechos con ffmpeg)
    "impacto.wav": ("aevalsrc='0.9*sin(2*PI*(42+70*exp(-9*t))*t)*exp(-3.5*t)+0.35*(random(0)*2-1)*exp(-28*t)'"
                    ":s=48000:d=1.3", "lowpass=f=4000,alimiter=limit=0.95"),
    "whoosh.wav": ("anoisesrc=d=0.55:c=pink:r=48000:a=0.9",
                   "bandpass=f=1500:width_type=o:w=2.5,afade=t=in:d=0.3:curve=exp,afade=t=out:st=0.3:d=0.25,"
                   "volume=2.2,alimiter=limit=0.9"),
    "ding.wav": ("aevalsrc='0.55*sin(2*PI*1320*t)*exp(-8*t)+0.25*sin(2*PI*1980*t)*exp(-11*t)"
                 "+0.2*sin(2*PI*660*t)*exp(-6*t)':s=48000:d=0.8", "anull"),
    "pulso.wav": ("aevalsrc='0.55*sin(2*PI*(48+110*exp(-30*mod(t,0.5)))*mod(t,0.5))*exp(-10*mod(t,0.5))"
                  "+0.07*(random(0)*2-1)*exp(-70*mod(t+0.25,0.5))+0.05*sin(2*PI*110*t)*(0.6+0.4*sin(2*PI*0.25*t))'"
                  ":s=48000:d=8", "lowpass=f=6000,alimiter=limit=0.9"),
}


def preparar_carpeta():
    """Pone en reel/public la marca de Farándula, la letra y los sonidos (lo que no está en el repositorio)."""
    publico = os.path.join(CARPETA, "public")
    os.makedirs(os.path.join(publico, "fonts"), exist_ok=True)
    os.makedirs(os.path.join(publico, "sfx"), exist_ok=True)
    f18_render.R.asegurar_fuentes()
    letra = os.path.join(publico, "fonts", "Montserrat.ttf")
    if not os.path.exists(letra):
        shutil.copy(os.path.join(AQUI, "c18_fonts", "Montserrat.ttf"), letra)
    if not os.path.exists(os.path.join(publico, "marca_f18.png")):
        f18_render.marca(150).save(os.path.join(publico, "marca_f18.png"))
    if not os.path.exists(os.path.join(publico, "emblema_f18.png")):
        f18_render.emblema(110).save(os.path.join(publico, "emblema_f18.png"))
    for nombre, (fuente, filtro) in SONIDOS.items():
        destino = os.path.join(publico, "sfx", nombre)
        if not os.path.exists(destino):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", fuente, "-af", filtro,
                            "-ac", "2", destino], check=True, timeout=60)


_LISTO = []


def asegurar():
    """Instala Remotion y su navegador la primera vez que hace falta en la ronda."""
    if _LISTO:
        return
    preparar_carpeta()
    if not os.path.isdir(os.path.join(CARPETA, "node_modules", "remotion")):
        log("    instalando Remotion…")
        orden = ["npm", "ci"] if os.path.isfile(os.path.join(CARPETA, "package-lock.json")) else ["npm", "install"]
        r = subprocess.run(orden + ["--no-audit", "--no-fund"], cwd=CARPETA, capture_output=True, text=True,
                           timeout=400)
        if r.returncode != 0:
            raise RuntimeError("no se pudo instalar Remotion: " + (r.stderr or r.stdout)[-400:])
    if not os.getenv("REMOTION_BROWSER") and not shutil.which("google-chrome") and shutil.which("sudo"):
        # librerías que pide el navegador de Remotion en Ubuntu (si la máquina no trae Chrome)
        subprocess.run("sudo apt-get update -qq && sudo apt-get install -y -qq libnss3 libdbus-1-3 libatk1.0-0 libgbm-dev libxrandr2 "
                       "libxkbcommon-dev libxfixes3 libxcomposite1 libxdamage1 libpango-1.0-0 libcairo2 libcups2 "
                       "libatk-bridge2.0-0 && (sudo apt-get install -y -qq libasound2t64 || "
                       "sudo apt-get install -y -qq libasound2)", shell=True, capture_output=True, timeout=300)
    if not os.getenv("REMOTION_BROWSER"):
        r = subprocess.run(["npx", "remotion", "browser", "ensure"], cwd=CARPETA, capture_output=True, text=True,
                           timeout=300)
        if r.returncode != 0:
            raise RuntimeError("no se pudo bajar el navegador de Remotion: " + (r.stderr or r.stdout)[-400:])
    _LISTO.append(True)


# ----------------------------------------------------------------------------- voz

def _norm(t):
    t = unicodedata.normalize("NFD", t.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in t if unicodedata.category(c) != "Mn"))


def alinear(guion, limites):
    """Pone a cada palabra del guion (con sus puntos y comas) el tiempo que dio la voz."""
    fichas = guion.split()
    tiempos = [None] * len(fichas)
    j, ultimo = 0, None
    for texto, ini, fin in limites:
        n = _norm(texto)
        if not n:
            continue
        hallado = None
        for k in range(j, min(j + 4, len(fichas))):
            f = _norm(fichas[k])
            if f and (f == n or f.startswith(n) or n.startswith(f)):
                hallado = k
                break
        if hallado is None:
            if ultimo is not None:  # la voz partió una palabra en dos
                tiempos[ultimo][1] = fin
            continue
        tiempos[hallado] = [ini, fin]
        ultimo, j = hallado, hallado + 1
    # las palabras que la voz no marcó se reparten entre sus vecinas
    for k in range(len(fichas)):
        if tiempos[k] is None:
            a = next((tiempos[x][1] for x in range(k - 1, -1, -1) if tiempos[x]), 0.1)
            m = next((x for x in range(k + 1, len(fichas)) if tiempos[x]), None)
            b = tiempos[m][0] if m is not None else a + 0.3 * (len(fichas) - k)
            huecos = (m if m is not None else len(fichas)) - k
            paso = max(0.08, (b - a) / max(1, huecos))
            tiempos[k] = [a, a + paso]
    return [{"t": f, "ini": round(t[0], 3), "fin": round(t[1], 3)} for f, t in zip(fichas, tiempos)]


def _aprox(guion, dur):
    return [{"t": t, "ini": round(a, 3), "fin": round(b, 3)}
            for t, a, b in f18_video.tiempos_aproximados(guion, dur)]


def preparar_voz(guion, carpeta):
    """Devuelve (archivo de audio, palabras con tiempos, duración de la voz) o lanza error si no hay voz."""
    mp3 = os.path.join(carpeta, "voz.mp3")
    try:
        limites = asyncio.run(f18_video._edge(guion, mp3, VELOCIDAD))
        dur = f18_video.duracion(mp3)
        if dur > MAX_SEG:
            limites = asyncio.run(f18_video._edge(guion, mp3, VELOCIDAD_MAX))
            dur = f18_video.duracion(mp3)
        if os.path.getsize(mp3) < 2000:
            raise RuntimeError("la voz de Microsoft no devolvió audio")
        palabras = alinear(guion, limites) if len(limites) >= len(guion.split()) * 0.6 else []
        log(f"    voz: {f18_video.VOZ} ({dur:.1f} s)")
        return mp3, palabras or _aprox(guion, dur), dur
    except Exception as e:  # noqa: BLE001
        log(f"    voz de Microsoft falló: {e}")
    wav = os.path.join(carpeta, "voz.wav")
    f18_video.voz_gemini(guion, wav)  # si también falla, no se hace el reel
    dur = f18_video.duracion(wav)
    log(f"    voz: Gemini ({dur:.1f} s)")
    return wav, _aprox(guion, dur), dur


# ----------------------------------------------------------------------------- fotos

def preparar_foto(img, carpeta, n, fx=0.5, fy=0.4):
    """Guarda la foto (máx. 1600 px) y su fondo borroso ya hecho, que es mucho más rápido de animar."""
    img = img.convert("RGB")
    img.thumbnail((1600, 1600))
    nombre, fondo = f"foto{n}.jpg", f"foto{n}_fondo.jpg"
    img.save(os.path.join(carpeta, nombre), "JPEG", quality=90)
    w, h = img.size
    W, H = 360, 640
    esc = max(W / w, H / h)
    chica = img.resize((int(w * esc) + 1, int(h * esc) + 1))
    x = min(max(int(fx * chica.width - W / 2), 0), chica.width - W)
    y = min(max(int(fy * chica.height - H / 2), 0), chica.height - H)
    chica = chica.crop((x, y, x + W, y + H)).filter(ImageFilter.GaussianBlur(14))
    chica = ImageEnhance.Color(ImageEnhance.Brightness(chica).enhance(0.45)).enhance(1.2)
    chica.save(os.path.join(carpeta, fondo), "JPEG", quality=80)
    return nombre, fondo


def momento_cifra(cifra, palabras, dur):
    """Segundo en que la presentadora dice la cifra (para que el cartel salga justo ahí)."""
    digitos = re.sub(r"\D", "", cifra.get("valor", ""))
    if digitos:
        for p in palabras:
            d = re.sub(r"\D", "", p["t"])
            if d and (d == digitos or digitos.startswith(d) or d.startswith(digitos)):
                return p["ini"]
    return dur * 0.35


# ----------------------------------------------------------------------------- render

def render(fotos, nota, salida, voz=None):
    """Reel de fotos en la plantilla de Farándula (4:5): las fotos en movimiento arriba, con el gancho
    y los subtítulos, y encima la banda con el título, la pestaña y el logo (la misma capa de los
    reels con video real).
    fotos: lista de (imagen PIL, foco_x, foco_y), la principal primero.
    nota: dict con guion_reel, gancho, categoria, claves y portada (el titular con <a>).
    voz: (audio, palabras, duración) ya hecha; si falta, se hace aquí.
    Devuelve (ruta del video, duración en segundos)."""
    if not disponible():
        raise RuntimeError("falta Node o ffmpeg en la máquina")
    asegurar()
    run = tempfile.mkdtemp(prefix="run_", dir=os.path.join(CARPETA, "public"))
    rel = os.path.basename(run)
    capa = os.path.join(run, "capa.png")
    zona = f18_clip.capa(nota.get("portada") or nota.get("titulo_limpio", ""), nota["categoria"], capa)
    sin_capa = salida.replace(".mp4", "_sin_capa.mp4")
    try:
        if voz:
            audio, palabras, dur_voz = voz
            if audio:
                shutil.copy(audio, os.path.join(run, os.path.basename(audio)))
        else:
            audio, palabras, dur_voz = preparar_voz(nota["guion_reel"], run)
        lista = []
        for n, (img, fx, fy) in enumerate(fotos[:6], 1):
            nombre, fondo = preparar_foto(img, run, n, fx, fy)
            lista.append({"src": f"{rel}/{nombre}", "fondo": f"{rel}/{fondo}", "fx": fx, "fy": fy})
        props = {
            "voz": f"{rel}/{os.path.basename(audio)}" if audio else None,
            "fotos": lista,
            "palabras": palabras,
            "gancho": nota.get("gancho", ""),
            "categoria": nota["categoria"],
            "alerta": False,
            "cifra": None,
            "claves": nota.get("claves", []),
            "musica": os.getenv("REEL_MUSICA", "si").strip().lower() not in ("no", "0", "false"),
            "duracion": round(dur_voz + 1.0, 2),
            "alto": f18_clip.H,
            "zona": zona,
        }
        ruta_props = os.path.join(run, "props.json")
        with open(ruta_props, "w", encoding="utf-8") as f:
            json.dump(props, f, ensure_ascii=False)
        cmd = ["npx", "remotion", "render", "src/index.ts", "Reel", os.path.abspath(sin_capa),
               f"--props={ruta_props}", f"--concurrency={os.cpu_count() or 2}", "--crf=23",
               "--x264-preset=veryfast", "--log=error"]
        navegador = os.getenv("REMOTION_BROWSER", "").strip()
        if navegador:
            cmd.append(f"--browser-executable={navegador}")
        log(f"    armando el reel ({len(lista)} foto(s), {dur_voz:.1f} s de voz)…")
        r = subprocess.run(cmd, cwd=CARPETA, capture_output=True, text=True, timeout=900)
        if r.returncode != 0 or not os.path.exists(sin_capa):
            raise RuntimeError(("Remotion: " + (r.stderr or r.stdout)[-600:]).strip())
        # encima: la banda con el título, la pestaña y el logo
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", sin_capa, "-i", capa, "-filter_complex",
                        "[0:v][1:v]overlay=0:0:format=auto,format=yuv420p[v]", "-map", "[v]", "-map", "0:a?",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "copy",
                        "-movflags", "+faststart", salida], check=True, timeout=600)
    finally:
        shutil.rmtree(run, ignore_errors=True)
        if os.path.exists(sin_capa):
            os.remove(sin_capa)
    if os.path.getsize(salida) > 18_000_000:  # Telegram deja bajar hasta 20 MB
        menor = salida.replace(".mp4", "_c.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", salida, "-c:v", "libx264", "-preset",
                        "veryfast", "-crf", "28", "-c:a", "copy", "-movflags", "+faststart", menor], check=True)
        os.replace(menor, salida)
    return salida, f18_video.duracion(salida)
