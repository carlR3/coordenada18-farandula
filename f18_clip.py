"""Reel con VIDEO REAL de la historia, en la plantilla de Coordenada 18 Farándula (la de Coordenada 18
con los colores de Farándula): 4:5, el video arriba y, encima, la banda negra con franja dorada, la
pestaña de la sección, el título en blanco con amarillo y el logo de Farándula.

Viene del módulo de clips de Coordenada 18 (c18_clip.py), que ya probó cómo conseguir el video solo:
  1. Los videos incrustados en las noticias que el bot ya leyó (X, Facebook, TikTok, YouTube,
     Instagram) y el que trae la propia página de la noticia.
  2. Videos de TikTok y Facebook del hecho, buscados en Bing, DuckDuckGo o Yahoo (de los últimos días),
     la cuenta de TikTok del famoso y, al final, YouTube.
  3. Gemini lo ve y lo escucha: confirma que es de esta historia, escoge el pedazo más fuerte y revisa
     que no haya menores, desnudos, sangre, marca de agua de TikTok ni material con dueño (tráileres,
     películas, series, videoclips oficiales, programas de televisión, transmisiones deportivas).
     Prefiere los videos donde habla el famoso.
  4. Lo arma en la plantilla con el audio original (los videos con música se quedan con su música).
Si ninguno sirve: reel_de_fotos() hace el reel con varias fotos de la historia en movimiento, la voz y
subtítulos, en la misma plantilla.
"""
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
from urllib.parse import quote_plus, unquote

import requests

from PIL import Image

import c18_render as R
import f18_plantilla as P
import f18_video

W, H = 1080, 1350
MAX_MB = 18               # Telegram deja a los bots bajar hasta 20 MB
MAX_ORIGINAL = 20 * 60    # no se bajan videos de más de 20 minutos
MAX_ANALISIS = 10 * 60    # Gemini ve hasta 10 minutos del video
MAX_INTENTOS = 3          # videos que Gemini revisa por historia
MAX_BAJADAS = 6           # enlaces que se intentan bajar por noticia
DIAS_BUSQUEDA = 7         # los videos encontrados buscando tienen que ser de los últimos días
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
TIEMPO_MAX = 150          # segundos máximos buscando video por noticia: si no aparece, el reel va con fotos
TOPE_ESCENA, TOPE_ARGUMENTO, TOPE_REEL = 20, 45, 60



def log(*a):
    print(*a, flush=True)


# ----------------------------------------------------------------------------- videos dentro de las noticias

_PATRONES = [
    # (red, expresión, cómo armar el enlace limpio)
    ("YouTube", r"(?:youtube(?:-nocookie)?\.com/(?:embed/|watch\?v=|shorts/|live/)|youtu\.be/)([A-Za-z0-9_-]{11})",
     lambda m: f"https://www.youtube.com/watch?v={m.group(1)}"),
    ("Instagram", r"instagram\.com/(?:[A-Za-z0-9_.]+/)?(?:reel|reels|tv|p)/([A-Za-z0-9_-]{6,})",
     lambda m: f"https://www.instagram.com/reel/{m.group(1)}/"),
    ("TikTok", r"tiktok\.com/(?:@([\w.-]+)/video|embed(?:/v2)?|v|share/video)/(\d{8,})",
     lambda m: f"https://www.tiktok.com/@{m.group(1)}/video/{m.group(2)}" if m.group(1)
     else f"https://www.tiktok.com/embed/{m.group(2)}"),
    ("X", r"(?:twitter|x)\.com/([A-Za-z0-9_]{1,15})/status(?:es)?/(\d{8,})",
     lambda m: f"https://x.com/{m.group(1)}/status/{m.group(2)}"),
    ("Facebook", r"facebook\.com/(?:[\w.-]+/videos/(?:[\w.-]+/)?|watch/?\?v=|reel/)(\d{8,})",
     lambda m: f"https://www.facebook.com/watch/?v={m.group(1)}"),
]


def videos_en_pagina(pagina, texto=""):
    """Enlaces limpios de los videos incrustados en la página de una noticia, en el orden en que salen.
    texto: el texto de la noticia (de trafilatura); si se da, solo cuentan los videos que están en el
    cuerpo de la noticia, no los de la barra lateral (los tuits o videos que el medio pone en todas sus
    páginas)."""
    t = html.unescape(pagina or "").replace("\\/", "/")
    t = unquote(unquote(t))  # enlaces escondidos en plugins/video.php?href=… o en los buscadores
    if texto:
        parrafos = [p.strip() for p in texto.split("\n") if len(p.strip()) > 60]
        if parrafos:
            def donde(p):
                # las palabras pueden venir separadas por etiquetas (<b>, <a>…) en la página
                patron = r"\s*(?:<[^>]+>\s*)*".join(re.escape(w) for w in p.split()[:6])
                m = re.search(patron, t)
                return m.start() if m else -1
            ini, fin = donde(parrafos[0]), donde(parrafos[-1])
            if ini >= 0 and fin >= ini:
                t = t[max(0, ini - 3000):fin + 6000]
    hallados = []
    for red, patron, limpio in _PATRONES:
        for m in re.finditer(patron, t, re.I):
            hallados.append((m.start(), red, limpio(m)))
    out, vistos = [], set()
    for _, red, url in sorted(hallados):
        if url not in vistos:
            vistos.add(url)
            out.append((red, url))
    return out[:6]


# ----------------------------------------------------------------------------- bajar

def _cookies(url):
    """Si hay una cuenta secundaria conectada (secreto YT_COOKIES o IG_COOKIES, en formato cookies.txt),
    se usa para YouTube o Instagram, que a las máquinas de GitHub les piden iniciar sesión."""
    if not url:
        return []
    var = "YT_COOKIES" if re.search(r"youtube\.com|youtu\.be|^ytsearch", url) else (
        "IG_COOKIES" if "instagram.com" in url else "")
    contenido = os.getenv(var, "").strip() if var else ""
    if not contenido:
        return []
    ruta = os.path.join("/tmp", f"{var.lower()}.txt")
    if not os.path.exists(ruta):
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(contenido + "\n")
        os.chmod(ruta, 0o600)
    return ["--cookies", ruta]


def _ytdlp(url=""):
    cmd = [sys.executable, "-m", "yt_dlp", "--no-playlist", "--no-warnings", "--no-progress"] + _cookies(url)
    if shutil.which("node"):  # YouTube pide un intérprete de JavaScript
        cmd += ["--js-runtimes", "node"]
    # YouTube les pide "iniciar sesión" a las máquinas de GitHub; con estos clientes a veces deja pasar
    cmd += ["--extractor-args", "youtube:player_client=web_embedded,tv_simply,default"]
    return cmd


def con_youtube():
    """YouTube les pide iniciar sesión a las máquinas de GitHub: sin el secreto YT_COOKIES no vale la pena intentar."""
    return bool(os.getenv("YT_COOKIES", "").strip())


def bajar(url, carpeta, dias_max=None):
    """Baja el video con yt-dlp. Devuelve la ruta o lanza RuntimeError con el motivo.
    dias_max: si se da, el video tiene que ser de esos últimos días."""
    if re.search(r"youtube\.com|youtu\.be", url) and not con_youtube():
        raise RuntimeError("YouTube pide iniciar sesión (falta el secreto YT_COOKIES)")
    os.makedirs(carpeta, exist_ok=True)
    for f in os.listdir(carpeta):
        if f.startswith("original."):
            os.remove(os.path.join(carpeta, f))
    # «<?» y «>=?» dejan pasar los videos que no dicen su duración o su fecha
    filtro = f"duration <? {MAX_ORIGINAL}"
    if dias_max:
        desde = (dt.date.today() - dt.timedelta(days=dias_max)).strftime("%Y%m%d")
        filtro += f" & upload_date >=? {desde}"
    cmd = _ytdlp(url) + ["--quiet", "-S", "res:1080,ext:mp4:m4a", "-f", "bv*+ba/b", "--merge-output-format", "mp4",
                      "--max-filesize", "300M", "--match-filter", filtro,
                      "-o", os.path.join(carpeta, "original.%(ext)s"), url]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired:
        raise RuntimeError("tardó demasiado bajándolo") from None
    hechos = [f for f in os.listdir(carpeta) if f.startswith("original.") and not f.endswith((".part", ".ytdl"))]
    if r.returncode != 0 or not hechos:
        error = (r.stderr or r.stdout or "").strip().splitlines()
        raise RuntimeError(error[-1][:160] if error else
                           "no trae video" + (" de los últimos días" if dias_max else "") + " (o es muy largo)")
    return os.path.join(carpeta, sorted(hechos)[0])


def _enlaces_de_buscador(pagina):
    """Los buscadores esconden los enlaces (Bing en base64 dentro de «u=a1…», Yahoo en «RU=…»):
    se sacan para que videos_en_pagina los vea."""
    import base64
    extra = []
    for m in re.finditer(r"[?&;]u=a1([A-Za-z0-9_-]{10,})", pagina or ""):
        b64 = m.group(1)
        try:
            extra.append(base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)).decode("utf-8", "ignore"))
        except ValueError:
            pass
    return (pagina or "") + "\n" + "\n".join(extra)


PERFILES_TIKTOK = []  # cuentas de TikTok que salieron en el buscador (para «TikTok del famoso»)
_SIN_SUERTE = {}      # (sitio, buscador): veces seguidas que no trajo nada en esta ronda; a la segunda se deja quieto


def buscar_en_web(consulta, sitio, red, maximo=3):
    """Videos de un sitio (tiktok.com, facebook.com) sobre el hecho, buscados en Bing, DuckDuckGo o Yahoo
    (TikTok y Facebook no dejan buscar sin cuenta). Devuelve [(red, url)]."""
    if not consulta:
        return []
    q = quote_plus(f"{consulta} site:{sitio}")
    motores = [("Bing", f"https://www.bing.com/search?q={q}&setlang=es&count=20"),
               ("DuckDuckGo", f"https://lite.duckduckgo.com/lite/?q={q}&kl=xl-es"),
               ("Yahoo", f"https://search.yahoo.com/search?p={q}&n=20")]
    for motor, url in motores:
        if _SIN_SUERTE.get((sitio, motor), 0) >= 2:
            continue
        try:
            r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "es-419,es;q=0.9"}, timeout=12)
            r.raise_for_status()
        except requests.RequestException as e:
            log(f"    {red} por {motor}: no respondió ({str(e)[:80]})")
            _SIN_SUERTE[(sitio, motor)] = _SIN_SUERTE.get((sitio, motor), 0) + 1
            continue
        texto = _enlaces_de_buscador(r.text)
        out = [(rd, u) for rd, u in videos_en_pagina(texto) if rd == red]
        if red == "TikTok":
            for h in re.findall(r"tiktok\.com/@([\w.]{2,30})", unquote(texto)):
                if h not in PERFILES_TIKTOK:
                    PERFILES_TIKTOK.append(h)
        pista = ""
        if not out:  # para entender qué devolvió el buscador
            vistos = list(dict.fromkeys(re.findall(rf"{re.escape(sitio)}/[^\s\"'<>&]{{0,60}}", unquote(texto))))[:3]
            pista = f" (respuesta de {len(r.text) // 1024} KB; enlaces de {sitio}: {vistos or 'ninguno'})"
        log(f"    {red} por {motor}: {len(out)} video(s){pista}")
        if out:
            _SIN_SUERTE.pop((sitio, motor), None)
            return out[:maximo]
        _SIN_SUERTE[(sitio, motor)] = _SIN_SUERTE.get((sitio, motor), 0) + 1
    return []


def buscar_tiktok(consulta, nombres, maximo=3):
    return buscar_en_web(consulta, "tiktok.com", "TikTok", maximo)


def buscar_facebook(consulta, nombres, maximo=2):
    return buscar_en_web(consulta, "facebook.com", "Facebook", maximo)


def perfil_del_famoso(nombres):
    """De las cuentas de TikTok que salieron en el buscador, la que lleva el nombre del famoso."""
    claves = [w for n in nombres for w in _palabras(n) if len(w) >= 4]
    for h in PERFILES_TIKTOK:
        hh = "".join(_palabras(h))
        if any(c in hh for c in claves):
            log(f"    TikTok: la cuenta del famoso sería @{h}")
            return h
    return ""


def tiktok_del_famoso(usuario, dias=4, maximo=4):
    """Los videos de los últimos días de la cuenta de TikTok del famoso. Devuelve [("TikTok", url)]."""
    usuario = re.sub(r"[^\w.]", "", (usuario or "").lstrip("@"))
    if not usuario:
        return []
    cmd = _ytdlp() + ["--dump-json", "--skip-download", "--quiet", "--ignore-errors", "-I", "1:8",
                      f"https://www.tiktok.com/@{usuario}"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        log(f"    TikTok de @{usuario}: tardó demasiado")
        return []
    desde = (dt.date.today() - dt.timedelta(days=dias)).strftime("%Y%m%d")
    out = []
    for linea in (r.stdout or "").splitlines():
        try:
            v = json.loads(linea)
        except json.JSONDecodeError:
            continue
        if str(v.get("upload_date") or "") >= desde and v.get("webpage_url"):
            out.append(("TikTok", v["webpage_url"]))
    log(f"    TikTok de @{usuario}: {len(out)} video(s) de los últimos {dias} días"
        + ("" if r.returncode == 0 or out else f" ({(r.stderr or '').strip().splitlines()[-1:]})"))
    return out[:maximo]


def buscar_youtube(consulta, nombres, maximo=2):
    """Videos de YouTube de los últimos días cuyo título nombra al famoso. Devuelve [("YouTube", url)]."""
    if not consulta:
        return []
    cmd = _ytdlp("ytsearch") + ["--flat-playlist", "--dump-json", "--quiet", f"ytsearch8:{consulta}"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    except subprocess.TimeoutExpired:
        log("    YouTube: la búsqueda tardó demasiado")
        return []
    if r.returncode != 0:
        log(f"    YouTube: no se pudo buscar ({(r.stderr or '').strip().splitlines()[-1:] or ''})")
    claves = [w for n in nombres for w in _palabras(n) if len(w) >= 4]
    out = []
    for linea in (r.stdout or "").splitlines():
        try:
            v = json.loads(linea)
        except json.JSONDecodeError:
            continue
        titulo = " ".join(_palabras(v.get("title", "")))
        dur = v.get("duration") or 0
        if not v.get("id") or (dur and not 8 <= dur <= MAX_ORIGINAL):
            continue
        if claves and not any(c in titulo.split() for c in claves):
            continue
        out.append(("YouTube", f"https://www.youtube.com/watch?v={v['id']}"))
        if len(out) >= maximo:
            break
    return out


def _palabras(t):
    import unicodedata
    t = "".join(c for c in unicodedata.normalize("NFD", (t or "").lower()) if unicodedata.category(c) != "Mn")
    return re.findall(r"[a-z0-9]+", t)


# ----------------------------------------------------------------------------- ver el video (Gemini)

def info_video(ruta):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_type,width,height,r_frame_rate:stream_tags=rotate:stream_side_data=rotation"
                        ":format=duration", "-of", "json", ruta], capture_output=True, text=True)
    d = json.loads(r.stdout or "{}")
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    w, h = int(v.get("width", 0)), int(v.get("height", 0))
    rot = 0
    try:
        rot = int((v.get("tags") or {}).get("rotate", 0))
    except ValueError:
        pass
    for sd in v.get("side_data_list") or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    if abs(rot) in (90, 270):
        w, h = h, w
    try:
        a, b = v.get("r_frame_rate", "30/1").split("/")
        fps = float(a) / float(b)
    except (ValueError, ZeroDivisionError):
        fps = 30.0
    return {"w": w, "h": h, "fps": fps, "dur": float(d.get("format", {}).get("duration", 0) or 0),
            "audio": any(s.get("codec_type") == "audio" for s in d.get("streams", []))}


def copia_para_analizar(video, salida, dur):
    """Copia chiquita para que Gemini la vea y la escuche (más liviana si el video es largo)."""
    if dur <= 180:
        vf, crf = "scale=-2:360,fps=2", "32"
    else:
        vf, crf = "scale=-2:240,fps=1", "36"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-t", str(MAX_ANALISIS),
                    "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", crf,
                    "-c:a", "aac", "-b:a", "32k", "-ac", "1", "-movflags", "+faststart", salida],
                   check=True, timeout=300)
    return salida


PROMPT_VER = """Mira y escucha este video completo. Coordenada 18 Farándula, una cuenta dominicana de farándula, quiere usarlo como reel de esta historia:
«{historia}»
Lo que se sabe por la prensa: {resumen}

El video dura {dur} segundos. Los tiempos van en segundos desde el inicio del video.

Primero di si el video de verdad es de esta noticia: que muestre el hecho o a las personas de la noticia en ese hecho (el lugar, el momento, la declaración). Un video viejo o de otro hecho NO sirve. Tampoco sirve un video que ya editó otra página o medio (con sus títulos, su logo, su narrador o presentadores contando la noticia): tiene que ser el material original.

Quién lo grabó o quién habla: sirve si es el protagonista del hecho, una autoridad, un testigo o el momento mismo grabado. NO sirve una persona cualquiera opinando del tema en sus redes, ni un video que promociona un producto, un negocio o una marca (farmacias, tiendas, cremas, ofertas): eso no es la noticia.

Derechos de autor: di si es material oficial de un estudio, disquera o canal (tráiler, escena de película o serie, videoclip oficial, pedazo de un programa de televisión con el logo del canal, transmisión deportiva). Ese material NO se puede usar.

Si sirve, escoge el pedazo que mejor funciona como reel. Lo que se sabe de esta cuenta:
- El primer segundo lo decide todo: tiene que verse una cara hablando con emoción, un choque o algo raro. Una multitud de espaldas, una escena quieta, agua o humo sin personas, presentaciones, logos o gente acomodándose hacen que la gente pase de largo.
- Si es una ESCENA (incendio, inundación, edificio, algo que se entiende en segundos): de 10 a 20 segundos.
- Si es alguien ARGUMENTANDO (una persona que habla y va llegando a una conclusión, una discusión, una declaración): hasta 45 segundos, terminando justo después de la frase más fuerte.
- Nunca cortes a alguien a mitad de una frase.

Responde solo con JSON:
{{"es_de_la_historia": true/false,
 "por_que": "en pocas palabras, por qué sí o no",
 "que_se_ve": "qué pasa en el video: quiénes, qué hacen, dónde",
 "que_se_dice": "lo más fuerte que se dice (frases textuales cortas)",
 "tipo": "escena" o "argumento",
 "inicio": segundo donde debe empezar el reel,
 "fin": segundo donde debe terminar,
 "primer_cuadro": "qué se ve en el primer segundo del pedazo escogido",
 "gancho_visual": true/false (ese primer segundo muestra una cara hablando con emoción, un choque o algo raro),
 "video_propio_de_famoso": true/false (lo grabó y lo subió una persona famosa en sus propias redes),
 "editado_por_otra_pagina": true/false (otra página o medio ya le puso títulos, logo, narración o presentadores),
 "sujeto_x": número de 0 a 1 (dónde está la persona o lo más importante, de izquierda a derecha),
 "marca_de_agua": "TikTok", "logo de un canal o medio (cuál)" o null,
 "menor_identificable": true/false (se ve la cara de un niño o niña de forma reconocible),
 "victima_sexual": true/false (se identifica a una víctima de violencia sexual o abuso),
 "desnudo_o_sexual": true/false,
 "contenido_grafico": true/false (sangre, heridas, cadáveres),
 "quien": "protagonista", "autoridad", "testigo", "momento_grabado", "medio", "opinador" o "publicidad",
 "material_protegido": "trailer", "pelicula_o_serie", "videoclip_oficial", "programa_de_tv", "transmision_deportiva" o null,
 "habla_alguien": true/false (lo principal es alguien hablando: una declaración, una denuncia, una entrevista),
 "musica_de_fondo": true/false (lo que más se oye es música)}}"""


def analizar(video, info, historia, resumen, gemini, carpeta):
    copia = copia_para_analizar(video, os.path.join(carpeta, "copia.mp4"), info["dur"])
    if os.path.getsize(copia) > 14 * 1024 * 1024:
        raise RuntimeError("el video es demasiado pesado para que Gemini lo vea")
    with open(copia, "rb") as f:
        datos = f.read()
    d = gemini(PROMPT_VER.format(historia=historia, resumen=resumen or "(sin resumen)",
                                 dur=int(round(min(info["dur"], MAX_ANALISIS)))),
               media=("video/mp4", datos), temperatura=0.1)
    if isinstance(d, list):
        d = next((x for x in d if isinstance(x, dict)), {})
    return d if isinstance(d, dict) else {}


def problemas(a):
    """Motivos para NO usar el video (vacío si sirve)."""
    out = []
    if not a.get("es_de_la_historia"):
        out.append("no es de esta historia" + (f" ({a.get('por_que')})" if a.get("por_que") else ""))
    if a.get("editado_por_otra_pagina"):
        out.append("ya lo editó otra página (con sus títulos o narrador)")
    if a.get("menor_identificable"):
        out.append("sale un menor")
    if a.get("victima_sexual"):
        out.append("se identifica a una víctima de violencia sexual")
    if a.get("desnudo_o_sexual"):
        out.append("contenido sexual")
    if a.get("contenido_grafico"):
        out.append("contenido gráfico")
    quien = str(a.get("quien") or "").strip().lower()
    if quien in ("opinador", "publicidad"):
        out.append("es " + ("publicidad de un producto o negocio" if quien == "publicidad"
                            else "alguien opinando del tema, no el hecho"))
    protegido = str(a.get("material_protegido") or "").strip().lower()
    if protegido and protegido not in ("null", "none", "no", "false"):
        out.append(f"es material con dueño ({protegido.replace('_', ' ')}): riesgo de derechos de autor")
    if "tiktok" in str(a.get("marca_de_agua") or "").lower():
        out.append("tiene la marca de agua de TikTok (Instagram los enseña menos)")
    return out


def _segundos(x):
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().lower().rstrip("s").strip()
    m = re.fullmatch(r"(\d+):(\d{1,2})(?:\.\d+)?", s)
    if m:
        return float(int(m.group(1)) * 60 + int(m.group(2)))
    try:
        return float(s)
    except ValueError:
        return None


def escoger_corte(a, total):
    """(inicio, largo, tipo). Escena: hasta 20 s; alguien hablando: hasta 45 s."""
    tipo = "argumento" if str(a.get("tipo", "")).lower().startswith("arg") else "escena"
    tope = TOPE_ARGUMENTO if tipo == "argumento" else TOPE_ESCENA
    ini, fin = _segundos(a.get("inicio")), _segundos(a.get("fin"))
    if ini is None or ini < 0 or ini > total - 3:
        ini = 0.0
    if fin is None or fin <= ini + 3:
        fin = total
    largo = min(min(fin, total) - ini, tope)
    if largo < 6:
        largo = min(total - ini, tope)
    return round(ini, 1), round(largo, 1), tipo


def pronostico(a, largo):
    """Lo mismo que dice el bot editor, según lo que le funcionó y le fracasó a Coordenada 18."""
    puntos, razones = 1, []
    if a.get("habla_alguien"):
        puntos += 1
        razones.append("Habla alguien: es lo que más se comenta y comparte.")
    if a.get("gancho_visual"):
        puntos += 1
        razones.append(f"Arranca con gancho: {str(a.get('primer_cuadro') or '').rstrip('.')}.")
    else:
        puntos -= 2
        razones.append(f"El primer segundo no engancha: {str(a.get('primer_cuadro') or '').rstrip('.')}.")
    if a.get("video_propio_de_famoso"):
        puntos -= 1
        razones.append("Es un video que una persona famosa subió en sus redes: Instagram suele enseñar el "
                       "original antes que las copias (te pasó con el de Eduardo Yáñez).")
    if a.get("marca_de_agua"):
        razones.append(f"Trae marca de agua: {a['marca_de_agua']}.")
    nivel = "🔥 Pinta para pegar" if puntos >= 3 else ("👍 Pinta normal" if puntos >= 1 else "🧊 Pinta flojo")
    return nivel, razones


# ----------------------------------------------------------------------------- plantilla

def medidas_banda(titulo, alerta=False):
    """Las medidas de la banda del reel (las mismas de la plantilla de Farándula)."""
    return P.medidas_video(titulo)


def capa(titulo, categoria, salida, alerta=False):
    """Todo lo que va encima del video (el resto transparente): la plantilla de Farándula. Devuelve banda_y."""
    return P.capa_video(titulo, categoria, salida)


def encaje(w, h, area_h, foco_x=0.5):
    """Cómo meter el video en la zona de arriba (1080 x area_h): llenándola si se pierde poco, o a lo
    ancho con negro arriba y abajo si es muy horizontal (como hace Carlos)."""
    s = max(W / w, area_h / h)
    vertical = h > w * 1.2  # los videos verticales se llenan a lo ancho (sin negro a los lados)
    if vertical or (1 - W / (w * s) <= 0.35 and 1 - area_h / (h * s) <= 0.35):
        sw, sh = int(w * s + 0.5) // 2 * 2, int(h * s + 0.5) // 2 * 2
        cx = int(min(max(foco_x * sw - W / 2, 0), sw - W)) // 2 * 2
        # en los verticales se corta más abajo que arriba: las caras suelen estar en la parte de arriba
        cy = (int((sh - area_h) * (0.35 if vertical else 0.5))) // 2 * 2
        return {"scale": (sw, sh), "crop": (W, area_h, cx, cy), "pad_y": 0}
    s = W / (w * 0.65) if w / h > W / area_h else area_h / h
    sw, sh = int(w * s + 0.5) // 2 * 2, int(h * s + 0.5) // 2 * 2
    cw, ch = min(W, sw), min(area_h, sh)
    cx = int(min(max(foco_x * sw - cw / 2, 0), sw - cw)) // 2 * 2
    cy = (sh - ch) // 2 // 2 * 2
    pad_x = (W - cw) // 2 // 2 * 2
    pad_y = (area_h - ch) // 2 // 2 * 2
    return {"scale": (sw, sh), "crop": (cw, ch, cx, cy), "pad_y": pad_y, "pad_x": pad_x}


def _pulso(carpeta):
    """Pulso de fondo suave (el mismo del reel de fotos), hecho con ffmpeg."""
    ruta = os.path.join(carpeta, "pulso.wav")
    if not os.path.exists(ruta):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "aevalsrc='0.55*sin(2*PI*(48+110*exp(-30*mod(t,0.5)))*mod(t,0.5))*exp(-10*mod(t,0.5))"
                        "+0.05*sin(2*PI*110*t)*(0.6+0.4*sin(2*PI*0.25*t))':s=48000:d=8",
                        "-af", "lowpass=f=6000,alimiter=limit=0.9", "-ac", "2", ruta], check=True, timeout=60)
    return ruta


def bordes_negros(video, inicio, w, h):
    """Si el video trae franjas negras pegadas (muy común en videos reposteados), devuelve el recorte
    "ancho:alto:x:y" sin ellas; si no, None."""
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{inicio + 0.5:.2f}", "-t", "4", "-i", video,
                            "-vf", "fps=4,cropdetect=limit=16:round=2:reset=0", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return None
    m = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r.stderr or "")
    if not m:
        return None
    cw, ch, cx, cy = map(int, m[-1])
    if cw < 100 or ch < 100 or (cw >= w * 0.92 and ch >= h * 0.92):
        return None
    # las franjas pegadas son parejas (arriba = abajo, izquierda = derecha); si no, es una escena oscura
    if abs(cy - (h - cy - ch)) > h * 0.05 or abs(cx - (w - cx - cw)) > w * 0.05:
        return None
    return cw, ch, cx, cy


def _letra_gruesa(carpeta):
    """libass no sabe escoger el peso de la letra variable: se saca una Montserrat ExtraBold fija."""
    destino_dir = os.path.join(carpeta, "letra")
    destino = os.path.join(destino_dir, "Montserrat-ExtraBold.ttf")
    if not os.path.exists(destino):
        os.makedirs(destino_dir, exist_ok=True)
        from fontTools.ttLib import TTFont
        from fontTools.varLib import instancer
        R.asegurar_fuentes()
        fuente = TTFont(os.path.join(R.FD, "Montserrat.ttf"))
        try:
            fija = instancer.instantiateVariableFont(fuente, {"wght": 800}, updateFontNames=True)
        except Exception:  # noqa: BLE001  (sin tabla STAT: se deja el nombre como está)
            fija = instancer.instantiateVariableFont(TTFont(os.path.join(R.FD, "Montserrat.ttf")), {"wght": 800})
        fija.save(destino)
    return destino_dir


def _ass_tiempo(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def subtitulos_ass(palabras, claves, banda_y, ruta):
    """Subtítulos de la voz, de 3 en 3 palabras, encima de la banda (las claves en el color de resaltado)."""
    grupos, act = [], []
    for p in palabras:
        letras = len(" ".join(x["t"] for x in act + [p]))
        if act and (len(act) >= 3 or letras > 17):
            grupos.append(act)
            act = []
        act.append(p)
        if re.search(r"[.,;:!?]$", p["t"]):
            grupos.append(act)
            act = []
    if act:
        grupos.append(act)
    claves_n = {"".join(_palabras(c)) for c in claves}
    lineas = []
    for i, g in enumerate(grupos):
        ini = g[0]["ini"]
        fin = grupos[i + 1][0]["ini"] if i + 1 < len(grupos) else g[-1]["fin"] + 0.4
        texto = []
        for p in g:
            w = re.sub(r"[.,;:]+$", "", p["t"]).upper().replace("{", "").replace("}", "")
            n = "".join(_palabras(p["t"]))
            if n in claves_n or re.search(r"\d", n):
                rr, gg, bb = P.PAL["resaltado"]
                w = "{\\c&H%02X%02X%02X&}" % (bb, gg, rr) + w + r"{\c&HFFFFFF&}"  # color de resaltado (BGR)
            texto.append(w)
        lineas.append(f"Dialogue: 0,{_ass_tiempo(ini)},{_ass_tiempo(max(fin, ini + 0.3))},Sub,,0,0,0,,{' '.join(texto)}")
    cabeza = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1350\nWrapStyle: 0\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Sub,Montserrat ExtraBold,82,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,1,0,1,8,3,2,60,60,"
        f"{H - banda_y + 60},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(cabeza + "\n".join(lineas) + "\n")
    return ruta


def armar_reel(video, titulo, categoria, salida, foco_x=0.5, inicio=0.0, largo=None, carpeta=".",
               voz=None, claves=(), alerta=False, quitar_bordes=True):
    """Arma el reel con el pedazo que empieza en «inicio» y dura «largo» segundos. Devuelve (ruta, duración).
    voz: (audio, palabras, duración) para poner la voz con subtítulos en vez del audio original
    (videos con música de fondo, para que no los detecten las disqueras); el pedazo dura lo que dure la voz."""
    info = info_video(video)
    if not info["w"]:
        raise RuntimeError("no se pudo leer el video")
    os.makedirs(carpeta, exist_ok=True)
    ruta_capa = os.path.join(carpeta, "capa.png")
    banda_y = capa(titulo, categoria, ruta_capa, alerta)
    area_h = (banda_y + 10) // 2 * 2
    sin_bordes = bordes_negros(video, float(inicio or 0), info["w"], info["h"]) if quitar_bordes else None
    previo = ""
    if sin_bordes:  # primero se quitan las franjas negras que trae el video
        bw, bh, bx, by = sin_bordes
        previo = f"crop={bw}:{bh}:{bx}:{by},"
        log(f"    se quitan las franjas negras del video ({info['w']}x{info['h']} → {bw}x{bh})")
        info = {**info, "w": bw, "h": bh}
    e = encaje(info["w"], info["h"], area_h, foco_x)
    total = info["dur"] or TOPE_REEL
    inicio = max(0.0, min(float(inicio or 0), max(0.0, total - 2)))
    dur = min(total - inicio, float(largo or TOPE_REEL), TOPE_REEL)
    repetir = False
    if voz:  # el video dura lo que dure la voz: se toma más video, o se repite si no alcanza
        dur = min(voz[2] + 0.7, TOPE_REEL)
        if total - inicio < dur:
            inicio = max(0.0, total - dur)
            repetir = total < dur
    kbps = int(min(4500, max(700, (MAX_MB * 8 * 1000 / max(dur, 1)) - 140)))
    cw, ch, cx, cy = e["crop"]
    subs = ""
    if voz:
        ass = subtitulos_ass(voz[1], claves, banda_y, os.path.join(carpeta, "subs.ass"))
        subs = f",ass={ass}:fontsdir={_letra_gruesa(carpeta)}"
    filtro = (f"[0:v]{previo}scale={e['scale'][0]}:{e['scale'][1]}:flags=lanczos,crop={cw}:{ch}:{cx}:{cy},"
              f"pad={W}:{H}:{e.get('pad_x', 0)}:{e['pad_y']}:black,setsar=1,fps={min(30, round(info['fps']) or 30)}[v];"
              f"[v][1:v]overlay=0:0:format=auto,format=yuv420p{subs}[out]")
    if voz:  # la voz y un pulso suave de fondo; nada del audio original
        filtro += (f";[2:a]apad,atrim=0:{dur:.2f}[vz];[3:a]volume=0.10,atrim=0:{dur:.2f},"
                   f"afade=t=out:st={max(0.0, dur - 0.6):.2f}:d=0.6[pl];[vz][pl]amix=inputs=2:duration=first:"
                   "normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[a]")  # al volumen de Instagram
    elif info["audio"]:  # entrada y salida suaves para que el corte no suene a golpe
        filtro += (f";[0:a:0]afade=t=in:d=0.15,afade=t=out:st={max(0.0, dur - 0.4):.2f}:d=0.4,"
                   "aresample=44100[a]")
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    if repetir:
        cmd += ["-stream_loop", "-1"]
    if inicio > 0:
        cmd += ["-ss", f"{inicio:.2f}"]
    cmd += ["-i", video, "-i", ruta_capa]
    if voz:
        cmd += ["-i", voz[0], "-stream_loop", "-1", "-i", _pulso(carpeta),
                "-filter_complex", filtro, "-map", "[out]", "-map", "[a]", "-c:a", "aac", "-b:a", "128k", "-ac", "2"]
    elif info["audio"]:
        cmd += ["-filter_complex", filtro, "-map", "[out]", "-map", "[a]", "-c:a", "aac", "-b:a", "128k", "-ac", "2"]
    else:  # sin audio: se le pone una pista en silencio (Instagram a veces rechaza videos sin audio)
        cmd += ["-f", "lavfi", "-t", f"{dur:.2f}", "-i", "anullsrc=r=44100:cl=stereo",
                "-filter_complex", filtro, "-map", "[out]", "-map", "2:a", "-c:a", "aac", "-b:a", "64k"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.3)}k",
            "-bufsize", f"{kbps * 2}k", "-t", f"{dur:.2f}", "-movflags", "+faststart", salida]
    subprocess.run(cmd, check=True, timeout=900)
    if os.path.getsize(salida) > MAX_MB * 1024 * 1024:  # por si acaso: una pasada más liviana
        menor = salida.replace(".mp4", "_l.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", salida, "-c:v", "libx264", "-preset", "veryfast",
                        "-b:v", f"{int(kbps * 0.7)}k", "-c:a", "copy", "-movflags", "+faststart", menor], check=True)
        os.replace(menor, salida)
    return salida, dur


# ----------------------------------------------------------------------------- todo junto

def reel_con_video(candidatos, historia, resumen, titulo, categoria, salida, carpeta, gemini,
                   consulta="", nombres=(), tiktok_usuario="", guion_voz="", claves=(), preferido="", alerta=False):
    """Prueba los videos de la historia hasta que uno sirva: primero los de las noticias (candidatos),
    después TikTok y Facebook buscados en la web (de los últimos días), la cuenta de TikTok del famoso
    y al final YouTube.
    - Nunca usa material con dueño (tráileres, películas, series, videoclips, televisión, deportes).
    - Prefiere los videos donde habla el famoso: si el primero que sirve no es así, lo guarda de reserva
      y sigue buscando uno donde alguien hable.
    - Los videos con música (un concierto) se quedan con su música original.
    - preferido: un video escogido a mano (por enlace): se usa aunque nadie hable y aunque Gemini dude
      de que sea de la historia (Carlos ya lo vio), pero pasa igual las demás revisiones.
    Devuelve (ruta, duración, datos) o (None, 0, {"motivos": [...]})."""
    inicio_t = time.time()
    PERFILES_TIKTOK.clear()
    motivos, probados, revisados = [], set(), 0
    reserva = None
    if preferido:
        candidatos = [(next((r for r, u in videos_en_pagina(preferido)), "Video escogido"), preferido)] + \
                     [c for c in candidatos if c[1] != preferido]
    etapas = [("noticias", lambda: list(candidatos), None),
              ("TikTok", lambda: buscar_tiktok(consulta, nombres), DIAS_BUSQUEDA),
              ("Facebook", lambda: buscar_facebook(consulta, nombres), DIAS_BUSQUEDA),
              ("TikTok del famoso", lambda: tiktok_del_famoso(tiktok_usuario or perfil_del_famoso(nombres)), None),
              ("YouTube", lambda: buscar_youtube(consulta, nombres) if con_youtube() else [], DIAS_BUSQUEDA)]

    def armar(original, info, a, red, url):
        ini, largo, tipo = escoger_corte(a, min(info["dur"], MAX_ANALISIS) or TOPE_REEL)
        try:
            fx = float(a.get("sujeto_x", 0.5))
            fx = min(1.0, max(0.0, fx / 1000 if fx > 1 else fx))  # Gemini a veces lo da de 0 a 1000
        except (TypeError, ValueError):
            fx = 0.5
        voz = None  # los videos con música se quedan con su música original (decisión de Carlos)
        razones_extra = []
        if a.get("musica_de_fondo") and not a.get("habla_alguien"):
            razones_extra.append("Lleva música: Instagram o Facebook podrían silenciarlo si la disquera lo detecta.")
        if a.get("marca_de_agua"):
            razones_extra.append(f"Trae marca de agua: {a['marca_de_agua']}.")
        ruta, dur = armar_reel(original, titulo, categoria, salida, fx, ini, largo, carpeta, voz=voz, claves=claves,
                               alerta=alerta)
        nivel, razones = pronostico(a, dur)
        log(f"    🎥 video de {red} ({url}): {ini:.0f}s, {dur:.0f} s{' con voz' if voz else ''} · {nivel}")
        return ruta, dur, {"red": red, "url": url, "inicio": ini, "pronostico": nivel,
                           "razones": razones + razones_extra, "que_se_dice": a.get("que_se_dice", "")}

    for etapa, sacar, dias in etapas:
        if etapa != "noticias" and not consulta:
            break
        if time.time() - inicio_t > TIEMPO_MAX or revisados >= MAX_INTENTOS:
            break
        try:
            lista = sacar()
        except Exception as e:  # noqa: BLE001
            log(f"    {etapa}: falló la búsqueda ({e})")
            continue
        for red, url in lista:
            if url in probados:
                continue
            if len(probados) >= MAX_BAJADAS or revisados >= MAX_INTENTOS or time.time() - inicio_t > TIEMPO_MAX:
                motivos.append("se acabó el tiempo para buscar video")
                break
            probados.add(url)
            try:
                original = bajar(url, carpeta, dias)
                info = info_video(original)
                if not info["w"]:
                    raise RuntimeError("no es un video")
                if info["dur"] and info["dur"] < 5:
                    raise RuntimeError("dura menos de 5 segundos")
                revisados += 1
                a = analizar(original, info, historia, resumen, gemini, carpeta)
                malos = problemas(a)
                if url == preferido:
                    malos = [m for m in malos if not m.startswith("no es de esta historia")]
                if malos:
                    raise RuntimeError(", ".join(malos))
                if a.get("habla_alguien") or url == preferido:
                    return armar(original, info, a, red, url)
                if reserva is None:  # sirve, pero se busca uno donde hable el famoso
                    guardado = os.path.join(carpeta, "reserva" + os.path.splitext(original)[1])
                    shutil.move(original, guardado)
                    reserva = (guardado, info, a, red, url)
                    log(f"    video de {red} sirve (sin nadie hablando); lo guardo y busco uno donde hable el famoso")
            except Exception as e:  # noqa: BLE001
                motivo = f"{red}: {str(e)[:150]}"
                log(f"    video descartado · {motivo}")
                motivos.append(motivo)
    if reserva:
        try:
            return armar(*reserva)
        except Exception as e:  # noqa: BLE001
            motivos.append(f"{reserva[3]}: {str(e)[:150]}")
            log(f"    el video de reserva no se pudo armar ({e})")
    return None, 0, {"motivos": motivos or ["no apareció ningún video de la historia"]}


# ----------------------------------------------------------------------------- voz (reel de fotos)

def preparar_voz(guion, carpeta):
    """(audio, palabras con tiempos, duración de la voz) para el reel de fotos. Voz de Microsoft (la de la
    variable VOZ; Ramona por defecto) y, si falla, la de Gemini. Si fallan las dos, lanza error."""
    os.makedirs(carpeta, exist_ok=True)
    mp3 = os.path.join(carpeta, "voz.mp3")
    try:
        limites = f18_video.voz_microsoft(guion, mp3)
        dur = f18_video.duracion(mp3)
        lista = limites if len(limites) >= len(guion.split()) * 0.6 else f18_video.tiempos_aproximados(guion, dur)
        log(f"    voz: {f18_video.VOZ} ({dur:.1f} s)")
    except Exception as e:  # noqa: BLE001
        log(f"    voz de Microsoft falló: {e}")
        mp3 = os.path.join(carpeta, "voz.wav")
        f18_video.voz_gemini(guion, mp3)
        dur = f18_video.duracion(mp3)
        lista = f18_video.tiempos_aproximados(guion, dur)
        log(f"    voz: Gemini ({dur:.1f} s)")
    return mp3, [{"t": t, "ini": round(a, 3), "fin": round(b, 3)} for t, a, b in lista], dur


# ----------------------------------------------------------------------------- reel de fotos (si no hay video)

def _foto_para_mover(img, fx, fy, ancho, alto, cerca=False):
    """La foto recortada al tamaño del área (al doble, para que el movimiento se vea fino).
    cerca=True: más apretada alrededor de la cara (para cuando la foto se repite)."""
    img = img.convert("RGB")
    w, h = ancho * 2, alto * 2
    zoom = 1.45 if cerca else 1.0
    e = max(w / img.width, h / img.height) * zoom
    grande = img.resize((max(w, int(img.width * e) + 1), max(h, int(img.height * e) + 1)), Image.LANCZOS)
    x = min(max(int(grande.width * fx - w / 2), 0), grande.width - w)
    y = min(max(int(grande.height * fy - h / 2), 0), grande.height - h)
    return grande.crop((x, y, x + w, y + h))


def repartir_fotos(quienes, palabras, n_seg, seg):
    """Qué foto va en cada cambio: la de la persona que la voz está nombrando; si no nombra a nadie, la del famoso
    principal, y las demás para no repetir tanto. quienes: el nombre de quien sale en cada foto ("" si no se sabe).
    Devuelve [(número de foto, de_cerca)]."""
    nombres = list(dict.fromkeys(q for q in quienes if q))
    claves = {n: {w for w in _palabras(n) if len(w) >= 4} for n in nombres}
    menciones = [(p["ini"], n) for p in palabras for n in nombres if "".join(_palabras(p["t"])) in claves[n]]
    nombrados = {n for _, n in menciones} | {"", quienes[0]}
    # a quien la voz nunca nombra solo se le pone si sin esas fotos no se llega a 3 distintas
    ajeno = 5 if sum(q in nombrados for q in quienes) >= 3 else 3
    usos, out, antes = [0] * len(quienes), [], None
    for i in range(n_seg):
        t = i * seg
        dichas = [(ti, n) for ti, n in menciones if ti <= t + 0.5]
        actual = dichas[-1][1] if dichas and t - dichas[-1][0] < 2 * seg else quienes[0]

        def costo(j):
            q = quienes[j]
            lejos = 0 if q == actual else 1 if q in ("", quienes[0]) else 3 if q in nombrados else ajeno
            return usos[j] + lejos, usos[j], j
        j = 0 if i == 0 else min((k for k in range(len(quienes)) if k != antes or len(quienes) == 1), key=costo)
        out.append((j, usos[j] % 2 == 1))
        usos[j] += 1
        antes = j
    return out


def reel_de_fotos(fotos, nota, salida, carpeta, alerta=False):
    """Reel con las fotos de la historia en movimiento (un cambio cada 1.8 segundos; cuando una foto se
    repite sale de cerca), la voz con el guion y subtítulos, en la plantilla de Farándula.
    fotos: [(imagen PIL, foco_x, foco_y, quién sale)]; la primera abre el reel. Devuelve (ruta, duración)."""
    os.makedirs(carpeta, exist_ok=True)
    audio, palabras, dur_voz = preparar_voz(nota["guion"], carpeta)
    banda_y = medidas_banda(nota["titulo"], alerta)["banda_y"]
    area_h = (banda_y + 10) // 2 * 2
    total = dur_voz + 0.8
    n_seg = max(1, round(total / 1.8))
    seg = total / n_seg
    partes = []
    orden = repartir_fotos([f[3] if len(f) > 3 else "" for f in fotos], palabras, n_seg, seg)
    for i, (cual, cerca) in enumerate(orden):
        img, fx, fy = fotos[cual][:3]
        ruta_img = os.path.join(carpeta, f"mov{i}.jpg")
        _foto_para_mover(img, fx, fy, W, area_h, cerca).save(ruta_img, quality=92)
        cuadros = int(round(seg * 30))
        modo = i % 4
        if modo == 0:    # acercándose
            z, x, y = f"1+0.12*on/{cuadros}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
        elif modo == 1:  # alejándose
            z, x, y = f"1.12-0.12*on/{cuadros}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
        elif modo == 2:  # de izquierda a derecha
            z, x, y = "1.1", f"(iw-iw/zoom)*on/{cuadros}", "ih/2-(ih/zoom/2)"
        else:            # de derecha a izquierda
            z, x, y = "1.1", f"(iw-iw/zoom)*(1-on/{cuadros})", "ih/2-(ih/zoom/2)"
        parte = os.path.join(carpeta, f"mov{i}.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", ruta_img, "-vf",
                        f"zoompan=z='{z}':x='{x}':y='{y}':d={cuadros}:s={W}x{area_h}:fps=30,format=yuv420p",
                        "-frames:v", str(cuadros), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        parte], check=True, timeout=300)
        partes.append(parte)
    lista = os.path.join(carpeta, "partes.txt")
    with open(lista, "w", encoding="utf-8") as f:
        f.write("".join(f"file '{p}'\n" for p in partes))
    fotos_mp4 = os.path.join(carpeta, "fotos.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lista,
                    "-c", "copy", fotos_mp4], check=True, timeout=300)
    log(f"    reel de fotos: {len(fotos)} foto(s), {n_seg} cambios, {dur_voz:.1f} s de voz")
    return armar_reel(fotos_mp4, nota["titulo"], nota["categoria"], salida, 0.5, 0.0, None, carpeta,
                      voz=(audio, palabras, dur_voz), claves=nota.get("claves", []), alerta=alerta,
                      quitar_bordes=False)


# ----------------------------------------------------------------------------- cierre "Síguenos"

def _tarjeta_siguenos(ruta_png, w=W, h=H):
    """Tarjeta final con los colores y el logo de Farándula (f18_plantilla.tarjeta_siguenos)."""
    return P.tarjeta_siguenos(ruta_png, w, h)


def agregar_siguenos(ruta, segundos=1.5):
    """Pega al final del reel la tarjeta «SÍGUENOS» (con silencio). Devuelve (ruta, segundos agregados);
    si algo falla, deja el reel como estaba (0 segundos)."""
    try:
        pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate,"
                             "sample_rate,channels", "-of", "json", ruta], capture_output=True, text=True, timeout=60)
        info = json.loads(pr.stdout or "{}").get("streams", [])
        v = next(x for x in info if x.get("codec_type") == "video")
        a = next((x for x in info if x.get("codec_type") == "audio"), None)
        w, h = int(v["width"]), int(v["height"])
        fps = v.get("r_frame_rate", "30/1")
        sr = int((a or {}).get("sample_rate", 44100))
        png = _tarjeta_siguenos(ruta + ".siguenos.png", w, h)
        salida = ruta + ".final.mp4"
        lay = "stereo" if int((a or {}).get("channels", 2)) >= 2 else "mono"
        if a:
            fc = (f"[1:v]scale={w}:{h},setsar=1,fps={fps},format=yuv420p[cv];"
                  f"[0:v]setsar=1,format=yuv420p[v0];[2:a]aformat=sample_rates={sr}:channel_layouts={lay}[ca];"
                  f"[0:a]aformat=sample_rates={sr}:channel_layouts={lay}[a0];"
                  "[v0][a0][cv][ca]concat=n=2:v=1:a=1[v][a]")
            mapas = ["-map", "[v]", "-map", "[a]"]
        else:
            fc = (f"[1:v]scale={w}:{h},setsar=1,fps={fps},format=yuv420p[cv];[0:v]setsar=1,format=yuv420p[v0];"
                  "[v0][cv]concat=n=2:v=1:a=0[v]")
            mapas = ["-map", "[v]"]
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", ruta, "-loop", "1", "-t", str(segundos), "-i", png,
               "-f", "lavfi", "-t", str(segundos), "-i", f"anullsrc=r={sr}:cl={lay}",
               "-filter_complex", fc, *mapas, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", salida]
        subprocess.run(cmd, check=True, timeout=600)
        os.replace(salida, ruta)
        return ruta, segundos
    except Exception as e:  # noqa: BLE001
        print(f"  no se pudo agregar el cierre «Síguenos»: {e}", flush=True)
        return ruta, 0
