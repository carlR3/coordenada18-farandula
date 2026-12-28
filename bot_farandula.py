#!/usr/bin/env python3
"""Bot de Coordenada 18 Farándula.

El chisme de RD en REELS (y algunas imágenes), en la plantilla de Coordenada 18 con los colores de Farándula
(f18_plantilla.py). No hace carruseles.

Cada ronda (una por hora, de 7:47 a. m. a 10:47 p. m.; las encadena .github/workflows/farandula.yml):
  1. Lee la farándula de los medios de RD (RSS, páginas de sección y Bing Noticias) y Gemini escoge lo que la gente
     en RD está comentando (las reglas del experto están abajo, en OLFATO). Lo dominicano va primero; lo de fuera
     es la excepción (1 de cada 6 publicaciones como mucho) y las notas de prensa no salen.
     Confirmadas en 2 medios; con uno solo basta si es dominicana, la tiene un medio serio (RECONOCIDOS) y no acusa
     a nadie.
  2. REELS: hasta 2 por ronda, de la historia más viral a la menos. En cada una busca primero un video real que se
     pueda usar (f18_clip.py: Gemini lo ve, y descarta material con dueño, menores, desnudos o sangre) y, si no hay,
     hace el reel con 3 a 5 fotos de los protagonistas, la voz de Ramona y subtítulos (unos 15 segundos).
  3. IMAGEN: otra historia, solo cuando en las últimas 24 horas hay por lo menos 2 reels por cada imagen.
  4. Antes de publicar, el SUPERVISOR (otra pasada de Gemini) revisa el título, el texto y el guion contra los
     artículos, dato por dato, y contra las reglas legales y de estilo; corrige lo que haga falta y, si algo no se
     puede sostener con las fuentes, la historia no sale.
  5. Publica en Instagram y en la página de Facebook y te avisa en Telegram con todo y los enlaces (o el motivo si
     algo falla).
Una historia que ya salió en reel no sale después en imagen; al revés sí.

Variables de entorno:
  GEMINI_API_KEY    (obligatoria)
  TELEGRAM_TOKEN    (obligatoria; puede ser el mismo bot de Coordenada 18)
  TELEGRAM_CHAT_ID  (recomendada; tu número de chat de Telegram)
  META_PAGE_TOKEN   (para publicar; token de la página de Facebook de Coordenada 18 Farándula)
  META_PAGE_ID / META_IG_ID (opcionales; si faltan, se sacan del token)
  GEMINI_MODEL      (opcional; modelo de Gemini a usar primero)
  VOZ               (opcional; voz de los reels de fotos; por defecto es-DO-RamonaNeural)
  REELS / IMAGENES  (opcionales; "no" apaga los reels o las imágenes)
  REELS_POR_RONDA   (opcional; 2)
  REELS_MAX_DIA     (opcional; 24 reels en 24 horas)
  REELS_POR_IMAGEN  (opcional; 2 = por lo menos 2 reels por cada imagen)
  SIGUENOS          (opcional; "no" quita la tarjeta final «SÍGUENOS» de los reels)
  YT_COOKIES / IG_COOKIES (opcionales; sesión de una cuenta secundaria si YouTube o Instagram no dejan bajar)
"""
import argparse
import base64
import datetime as dt
import html
import io
import json
import os
import re
import subprocess
import sys
import time
import traceback
import unicodedata
from concurrent.futures import ThreadPoolExecutor

import feedparser
import requests
import trafilatura
from PIL import Image

import f18_clip
import f18_plantilla

AQUI = os.path.dirname(os.path.abspath(__file__))
ESTADO = os.path.join(AQUI, "estado")
HISTORIAL = os.path.join(ESTADO, "publicadas.json")
CHAT_FILE = os.path.join(ESTADO, "chat_id.txt")
SALIDA = os.path.join(AQUI, "salida")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
RD = dt.timezone(dt.timedelta(hours=-4))  # República Dominicana, sin horario de verano

# Medios que se leen. Cada uno tiene una o varias direcciones: se usa la primera que funcione.
# Las que empiezan con "html:" no son RSS: el bot lee la página de la sección y saca los titulares.
# Si alguno falla, se sigue con los demás (el registro de cada ronda dice cuáles respondieron).
# (28/12/2026: casi todas las secciones de farándula de RD habían cambiado de dirección y solo abrían Infobae
# de Argentina y TMZ, por eso salía tanto internacional. Estas se probaron una por una desde GitHub.)
FUENTES = [
    # Farándula y espectáculos de RD
    ("Listín Diario", ["html:https://listindiario.com/entretenimiento/farandula"]),
    ("Listín Diario", ["html:https://listindiario.com/entretenimiento"]),
    ("Diario Libre", ["html:https://www.diariolibre.com/revista/farandula"]),
    ("Diario Libre", ["https://www.diariolibre.com/rss/revista.xml"]),
    ("El Nacional", ["https://elnacional.com.do/rss/fama-y-vida/arte-y-espectaculos.xml"]),
    ("Hoy", ["https://hoy.com.do/rss/vivir/alegria.xml", "html:https://hoy.com.do/vivir/alegria/"]),
    ("De Último Minuto", ["https://deultimominuto.com/entretenimiento/feed/"]),
    ("Roberto Cavada", ["https://robertocavada.com/category/entretenimiento/feed/"]),
    ("En Segundos", ["https://ensegundos.do/category/entretenimiento/feed/"]),
    ("El Pregonero", ["https://elpregonerord.com/category/entretenimiento/feed/"]),
    ("El Nuevo Diario", ["https://elnuevodiario.com.do/novedades/feed/"]),
    ("Lu Verde Music", ["https://www.luverdemusic.net/feeds/posts/default?alt=rss"]),
    ("MAD", ["https://mad.tv/republicadominicana/feed.xml"]),
    # Portadas generales de RD (también traen chisme; Gemini escoge solo eso)
    ("Remolacha", ["https://remolacha.net/feed/"]),
    ("Cachicha", ["https://www.cachicha.com/feed/"]),
    ("El Pregonero", ["https://elpregonerord.com/feed/"]),
    ("El Nuevo Diario", ["https://elnuevodiario.com.do/feed/"]),
    ("El Día", ["https://eldia.com.do/feed/"]),
    ("N Digital", ["https://n.com.do/feed/"]),
    ("El Nacional", ["https://elnacional.com.do/rss/home.xml", "https://elnacional.com.do/feed/"]),
    ("Noticias SIN", ["https://noticiassin.com/feed/"]),
    ("CDN", ["https://cdn.com.do/feed/"]),
    ("Telemicro", ["https://ntelemicro.com/feed/"]),
    ("RCC", ["https://rccnoticias.com.do/feed/"]),
    ("Tele Radio América", ["https://teleradioamerica.com/feed/"]),
    ("Ta Grabando", ["https://tagrabando.com/rss.xml"]),
    # Puerto Rico: los urbanos que en RD se siguen como propios
    ("Primera Hora", ["https://www.primerahora.com/arc/outboundfeeds/rss/category/entretenimiento/?outputType=xml"]),
    ("El Nuevo Día", ["https://www.elnuevodia.com/arc/outboundfeeds/rss/category/entretenimiento/farandula/"
                      "?outputType=xml"]),
]
# Lo que se busca en Bing Noticias en cada ronda (últimas 24 horas): trae el enlace directo al artículo, así que
# estas noticias también sirven como fuente. Aquí se agregan o se quitan nombres.
BUSQUEDAS_RD = [
    "La Casa de Alofoke", "Santiago Matías Alofoke", "farándula dominicana", "influencer dominicana",
    "comunicadora dominicana", "merenguero dominicano", "bachatero dominicano", "dembow dominicano",
    "Yailin La Más Viral", "El Alfa El Jefe", "Tokischa", "Rochy RD", "Natti Natasha", "Raphy Pina",
    "Fefita la Grande", "Isaura Taveras", "Karen Yapoort", "Luinny Corporán", "Mozart La Para", "La Insuperable",
]
# Google Noticias solo sirve para confirmar que otros medios también tienen la historia.
GOOGLE_NEWS = [
    "https://news.google.com/rss/headlines/section/topic/ENTERTAINMENT?hl=es-419&gl=DO&ceid=DO:es-419",
    "https://news.google.com/rss/search?q=far%C3%A1ndula+dominicana+when:2d&hl=es-419&gl=DO&ceid=DO:es-419",
    "https://news.google.com/rss/search?q=alofoke+when:1d&hl=es-419&gl=DO&ceid=DO:es-419",
    "https://news.google.com/rss/search?q=merenguero+OR+bachatero+OR+dembowsero+when:1d&hl=es-419&gl=DO&ceid=DO:es-419",
]
# Medios serios: una historia dominicana que no acusa a nadie puede salir aunque solo la tenga uno de estos.
# (Las que acusan a alguien siguen necesitando 2 medios.)
RECONOCIDOS = {"listín diario", "listin diario", "diario libre", "el nacional", "hoy", "de último minuto",
               "de ultimo minuto", "roberto cavada", "en segundos", "ensegundos.do", "el nuevo diario", "el día",
               "n digital", "noticias sin", "cdn", "telemicro", "rcc", "rcc noticias", "el caribe",
               "periódico elcaribe", "acento", "primera hora", "el nuevo día", "infobae"}

MODELOS_FLASH = ["gemini-flash-latest", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
MODELOS_LITE = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-latest", "gemini-3.6-flash"]

POR_MEDIO = 30
HORAS_VENTANA = 36       # historias de las últimas X horas (si el medio trae hora)
DIAS_HISTORIAL = 10
LIMITE_SEGUNDOS = 24 * 60  # después de esto no empieza otra cosa (GitHub corta la ronda a los 40 min)
REEL_INTENTOS = 8          # historias que se prueban por ronda para sacar los reels
REEL_FOTOS_MIN = 3         # fotos distintas para el reel de fotos (con 1 o 2 queda de reserva)
# Los reels mandan: hasta REELS_POR_RONDA reels en cada ronda, y una imagen solo cuando en las últimas 24 horas hay
# por lo menos REELS_POR_IMAGEN reels por cada imagen (las imágenes en Instagram las ven de 1 a 28 personas; los
# reels, de 100 en adelante).
REELS_POR_RONDA = max(1, int(os.getenv("REELS_POR_RONDA", "") or 2))
REELS_MAX_DIA = int(os.getenv("REELS_MAX_DIA", "") or 24)  # Facebook deja 30 reels por API cada 24 horas
REELS_POR_IMAGEN = float(os.getenv("REELS_POR_IMAGEN", "") or 2)
VIRAL_MIN = 5              # de 1 a 10: por debajo de esto la historia no sale
MARCA = "Coordenada 18 Farándula"

MOTIVOS = {}     # por qué se descartó cada historia en esta ronda (para el aviso de Telegram)
FALLIDOS = []    # medios que no respondieron en esta ronda
LEIDOS = set()   # medios que sí respondieron


def contar(motivo):
    MOTIVOS[motivo] = MOTIVOS.get(motivo, 0) + 1

ETIQUETA = "#Coordenada18Farandula"
CIERRE = "👉 Síguenos: el chisme de RD, todos los días 🇩🇴"
LIMITE_PIE = 1024  # Telegram no acepta más en el texto de una foto


def log(*a):
    print(*a, flush=True)


# ----------------------------------------------------------------------------- utilidades

def limpiar_html(t):
    t = re.sub(r"<[^>]+>", " ", t or "")
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def ahora_rd():
    return dt.datetime.now(RD)


def ahora_utc():
    return dt.datetime.now(dt.timezone.utc)


def _leer_json(ruta, defecto):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return defecto


def cargar_historial():
    limite = ahora_utc() - dt.timedelta(days=DIAS_HISTORIAL)
    return [d for d in _leer_json(HISTORIAL, []) if dt.datetime.fromisoformat(d["fecha"]) > limite]


def guardar_historial(datos):
    os.makedirs(ESTADO, exist_ok=True)
    with open(HISTORIAL, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)


# ----------------------------------------------------------------------------- Gemini

class ErrorGemini(RuntimeError):
    pass


def _extraer_json(texto):
    texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip())
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        m = re.search(r"[\{\[].*[\}\]]", texto, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def como_objeto(d):
    """Gemini a veces devuelve [ {...} ] en vez de {...}: se toma el primer objeto."""
    if isinstance(d, list):
        d = next((x for x in d if isinstance(x, dict)), {})
    return d if isinstance(d, dict) else {}


def _modelos(rapido):
    preferido = os.getenv("GEMINI_MODEL", "").strip()
    lista = MODELOS_LITE if rapido else MODELOS_FLASH
    return ([preferido] if preferido else []) + [m for m in lista if m != preferido]


_DESCANSO = {}  # modelo -> hasta cuándo no se le pregunta


def _descansar(modelo, r=None):
    """Sin esto cada llamada volvía a tocar los modelos agotados o trabados, y una ronda perdió así más de 10 minutos
    (28/12/2026). Sin cupo del día: no se usa más en la ronda; no contestó: 5 min; saturado o cupo por minuto: 45 s."""
    if r is None:
        seg = 300
    elif r.status_code == 429 and "PerDay" in r.text:
        seg = 3 * 3600
    else:
        seg = 45
    _DESCANSO[modelo] = time.time() + seg


def gemini(prompt, sistema=None, imagen_jpg=None, temperatura=0.4, rapido=False, media=None):
    """Llama a Gemini y devuelve el JSON. Si un modelo está saturado, pasa al siguiente."""
    clave = os.environ["GEMINI_API_KEY"]
    partes = [{"text": prompt}]
    if imagen_jpg:
        partes.append({"inlineData": {"mimeType": "image/jpeg",
                                      "data": base64.b64encode(imagen_jpg).decode()}})
    for tipo, datos in ([media] if isinstance(media, tuple) else (media or [])):  # el video del reel
        partes.append({"inlineData": {"mimeType": tipo, "data": base64.b64encode(datos).decode()}})
    cuerpo = {"contents": [{"role": "user", "parts": partes}],
              "generationConfig": {"responseMimeType": "application/json", "temperature": temperatura}}
    if sistema:
        cuerpo["systemInstruction"] = {"parts": [{"text": sistema}]}
    ultimo, descartados = "", set()
    # Cuando Google está saturado (503 en todos los modelos) se vuelve a probar con esperas más largas
    # (15 s, 45 s y 90 s) antes de rendirse: así una saturación de un par de minutos no tumba la ronda.
    for vuelta, espera in enumerate((0, 15, 45, 90)):
        if espera:
            log(f"  Gemini: todos los modelos ocupados; se vuelve a probar en {espera} s")
            time.sleep(espera)
        orden = _modelos(rapido) + _modelos(not rapido)  # si los suyos están ocupados, los otros
        orden = [m for m in dict.fromkeys(orden) if m not in descartados]
        libres = [m for m in orden if _DESCANSO.get(m, 0) < time.time()]
        for modelo in libres or sorted(orden, key=lambda m: _DESCANSO.get(m, 0))[:2]:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
            try:
                r = requests.post(url, json=cuerpo, timeout=(10, 75 if media else 45),
                                  headers={"x-goog-api-key": clave, "Content-Type": "application/json"})
            except requests.RequestException as e:
                ultimo = f"{modelo}: {e}"
                log("  Gemini:", ultimo[:200])
                _descansar(modelo)
                continue
            if r.status_code == 200:
                datos = r.json()
                try:
                    partes_r = datos["candidates"][0]["content"]["parts"]
                    texto = "".join(p.get("text", "") for p in partes_r if not p.get("thought"))
                    time.sleep(2)  # respeta el límite por minuto del plan gratis
                    return _extraer_json(texto)
                except (KeyError, IndexError, json.JSONDecodeError) as e:
                    ultimo = f"respuesta inesperada de {modelo}: {e} {str(datos)[:200]}"
                    log("  Gemini:", ultimo)
                    continue
            ultimo = f"{modelo} HTTP {r.status_code}: {r.text[:200]}"
            log("  Gemini:", " ".join(ultimo.split())[:200])
            if r.status_code not in (429, 500, 502, 503, 504):
                descartados.add(modelo)
            else:
                _descansar(modelo, r)
    raise ErrorGemini(ultimo)


# ----------------------------------------------------------------------------- lectura de medios

def _imagenes_de_entrada(e):
    urls = []
    for m in e.get("media_content", []) or []:
        if m.get("url") and (m.get("medium") in (None, "image") or "image" in (m.get("type") or "")):
            urls.append(m["url"])
    for m in e.get("media_thumbnail", []) or []:
        if m.get("url"):
            urls.append(m["url"])
    for enc in e.get("enclosures", []) or []:
        if "image" in (enc.get("type") or "") and enc.get("href"):
            urls.append(enc["href"])
    for b in [c.get("value", "") for c in e.get("content", []) or []] + [e.get("summary", "")]:
        urls += re.findall(r'<img[^>]+src=["\']([^"\']+)', b or "")
    vistos, unicas = set(), []
    for u in urls:
        u = "https:" + u if u.startswith("//") else u
        if u.startswith("http") and u not in vistos:
            vistos.add(u)
            unicas.append(u)
    return unicas


def _fecha(e):
    t = e.get("published_parsed") or e.get("updated_parsed")
    return dt.datetime(*t[:6], tzinfo=dt.timezone.utc) if t else None


# --- medios sin RSS: se lee la página de la sección (lo mismo que hace el bot de Coordenada 18)

_NO_ARTICULO = {"tag", "tags", "etiqueta", "etiquetas", "categoria", "category", "seccion", "secciones",
                "autor", "autores", "author", "page", "pagina", "video", "videos", "fotos", "galeria",
                "galerias", "buscar", "search", "taxonomy", "podcast", "envivo"}


def _fecha_en_url(url):
    """Fecha escrita en la dirección de la noticia (…/20261226/… o …/2026/12/26/…), si la tiene."""
    m = re.search(r"/(20\d{2})(\d{2})(\d{2})/", url) or re.search(r"/(20\d{2})/(\d{1,2})/(\d{1,2})/", url)
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _parece_noticia(ruta):
    partes = [x for x in ruta.lower().split("/") if x]
    if not partes or any(x in _NO_ARTICULO for x in partes):
        return False
    slug = re.sub(r"\.(html?|php|aspx?)$", "", partes[-1])
    if slug.isdigit() and len(partes) > 1:  # …/hilary-swank-da-a-luz/3758938
        slug = partes[-2]
    separadores = len(re.findall(r"[-_]", slug))
    if re.search(r"\d{5,}", slug) and separadores >= 2:  # …/expulsan-valu-valcarcel_935097.html
        return True
    return separadores >= 4 and len(slug) >= 25


def titulares_de_pagina(contenido, url_pagina):
    """Los titulares de la página de una sección (para medios sin RSS)."""
    from urllib.parse import urljoin, urlparse
    try:
        contenido = contenido.decode("utf-8")
    except UnicodeDecodeError:
        contenido = contenido.decode("cp1252", errors="replace")
    contenido = re.sub(r"^\s*<\?xml[^>]*\?>", "", contenido)
    try:
        from lxml import html as lxml_html
        doc = lxml_html.fromstring(contenido)
    except Exception:  # noqa: BLE001
        return []
    dominio = urlparse(url_pagina).netloc.lower().removeprefix("www.")
    hoy = ahora_rd().date()
    textos, orden = {}, []
    for a in doc.iter("a"):
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:", "whatsapp:")):
            continue
        url = urljoin(url_pagina, href).split("#")[0].split("?utm")[0]
        p = urlparse(url)
        host = p.netloc.lower().removeprefix("www.")
        if p.scheme not in ("http", "https") or not (host == dominio or host.endswith("." + dominio)):
            continue
        if not _parece_noticia(p.path):
            continue
        fecha = _fecha_en_url(url)
        if fecha and (hoy - fecha).days > 1:  # de anteayer para atrás, no sirve
            continue
        texto = " ".join(a.text_content().split()) or " ".join((a.get("title") or "").split())
        if url not in textos:
            textos[url] = ""
            orden.append(url)
        if 25 <= len(texto) <= 250 and len(texto.split()) >= 5 and len(texto) > len(textos[url]):
            textos[url] = texto
    return [{"title": textos[u], "link": u, "summary": ""} for u in orden if textos[u]][:POR_MEDIO]


# --- Bing Noticias (RSS): titulares con el enlace directo al artículo

def _url_bing(consulta, dias=1):
    from urllib.parse import quote_plus
    rango = {1: "7", 7: "8", 30: "9"}[dias]
    return (f"https://www.bing.com/news/search?q={quote_plus(consulta)}&format=rss&setlang=es&cc=DO"
            f"&qft=interval%3d%22{rango}%22")


def _de_bing(contenido, consulta):
    """[{titulo, link, medio, fecha, resumen}] de una búsqueda, sin lo que no nombra lo que se buscó."""
    from urllib.parse import parse_qs, urlparse
    claves = [w for w in _tokens(consulta) if w not in ("dominicano", "dominicana", "casa")]
    out = []
    for e in feedparser.parse(contenido).entries:
        link = parse_qs(urlparse(e.get("link", "")).query).get("url", [e.get("link", "")])[0]
        titulo, resumen = limpiar_html(e.get("title", "")), limpiar_html(e.get("summary", ""))
        if not link.startswith("http") or "msn.com" in link or "youtube.com" in link or not titulo:
            continue
        if claves and not any(w in _tokens(titulo + " " + resumen) for w in claves):
            continue
        out.append({"titulo": titulo, "link": link, "medio": limpiar_html(e.get("news_source", "")) or
                    urlparse(link).netloc.removeprefix("www."), "fecha": _fecha(e), "resumen": resumen[:300]})
    return out


def _tokens(t):
    """Las palabras de un texto sin tildes ni signos (de 4 letras o más)."""
    return [w for w in re.findall(r"[a-z0-9]+", sin_tildes(t or "").lower()) if len(w) >= 4]


def _bajar(url):
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "es"}, timeout=(8, 15))
        r.raise_for_status()
        return r.content
    except Exception as e:  # noqa: BLE001
        return e


def leer_medios(urls_publicadas):
    ahora = ahora_utc()
    bing = {q: _url_bing(q) for q in BUSQUEDAS_RD}
    todas = list(dict.fromkeys([u.removeprefix("html:") for _, us in FUENTES for u in us] + list(bing.values())
                               + GOOGLE_NEWS))
    with ThreadPoolExecutor(max_workers=16) as ex:
        bajados = dict(zip(todas, ex.map(_bajar, todas)))
    items, vistos = [], set()
    for medio, urls in FUENTES:
        entradas, fallo = None, ""
        for u in urls:
            real = u.removeprefix("html:")
            c = bajados[real]
            if isinstance(c, Exception):
                fallo = str(c)[:100]
                continue
            ent = titulares_de_pagina(c, real) if u.startswith("html:") else feedparser.parse(c).entries
            if ent:
                entradas = ent[:POR_MEDIO]
                break
            fallo = "sin titulares"
        if not entradas:
            log(f"  {medio} ({urls[0].split('/', 2)[2][:60]}): no se pudo leer ({fallo})")
            FALLIDOS.append(medio)
            continue
        LEIDOS.add(medio)
        fechas = [_fecha(e) for e in entradas]
        horas_utiles = len({f for f in fechas if f}) > 2  # algunos medios ponen la misma hora a todo
        n = 0
        for e, f in zip(entradas, fechas):
            link, titulo = e.get("link", ""), limpiar_html(e.get("title", ""))
            if not link or not titulo or link in urls_publicadas or link in vistos:
                continue
            if horas_utiles and f and ahora - f > dt.timedelta(hours=HORAS_VENTANA):
                continue
            vistos.add(link)
            items.append({"medio": medio, "titulo": titulo, "link": link,
                          "fecha": f if horas_utiles else None,
                          "resumen": limpiar_html(e.get("summary", ""))[:300],
                          "imagenes": _imagenes_de_entrada(e), "directo": True})
            n += 1
        log(f"  {medio} ({urls[0].split('/', 2)[2][:60]}): {n} titulares")
    n = 0
    for q, u in bing.items():
        c = bajados[u]
        if isinstance(c, Exception):
            continue
        for e in _de_bing(c, q):
            if e["link"] in vistos or e["link"] in urls_publicadas or (
                    e["fecha"] and ahora - e["fecha"] > dt.timedelta(hours=HORAS_VENTANA)):
                continue
            vistos.add(e["link"])
            items.append({**e, "imagenes": [], "directo": True})
            n += 1
    log(f"  Bing Noticias ({len(bing)} búsquedas de RD): {n} titulares")
    n = 0
    for u in GOOGLE_NEWS:
        c = bajados[u]
        if isinstance(c, Exception):
            continue
        for e in feedparser.parse(c).entries[:50]:
            t, medio = limpiar_html(e.get("title", "")), "Google Noticias"
            if " - " in t:
                t, medio = t.rsplit(" - ", 1)
            f = _fecha(e)
            if f and ahora - f > dt.timedelta(hours=HORAS_VENTANA * 2):
                continue
            items.append({"medio": medio.strip(), "titulo": t.strip(), "link": e.get("link", ""),
                          "fecha": f, "resumen": "", "imagenes": [], "directo": False})
            n += 1
    log(f"  Google Noticias: {n} titulares (solo para confirmar)")
    return items


# ----------------------------------------------------------------------------- selección

# El EXPERTO en farándula dominicana, marketing digital y noticia viral (reglas fijas del bot).
OLFATO = """Olfato del experto en farándula dominicana (lo más importante al escoger):
Esta es una cuenta de CHISME DOMINICANO. Escoge lo que la gente en RD está comentando, discutiendo y mandándose por
WhatsApp hoy; no lo que es "importante" ni lo que mandó un relacionista público.

De quién, en este orden:
1. Figuras dominicanas, aquí o en la diáspora: urbanos (dembow, trap, rap), merengueros, bachateros, típicos,
   comunicadores, presentadoras, influencers, creadores de contenido, humoristas y peloteros en su vida personal.
2. Los realities y programas que RD está siguiendo (La Casa de Alofoke y su gente, aunque el participante sea de
   otro país): mientras estén al aire, casi todos los días dan una historia.
3. Famosos latinos que en RD se siguen como propios (Anuel, Bad Bunny, Karol G, Rauw Alejandro, Raphy Pina, Natti
   Natasha, Shakira…), si el chisme es fuerte.
4. Lo demás de fuera (Hollywood, España, Argentina, México, deportes de Estados Unidos) no va, salvo que sea de
   lo que habla el mundo entero ese día (muere una leyenda, por ejemplo).

Señales de que se va a hacer viral:
- Pleito, tiraera, indirecta o respuesta entre dos figuras; alguien regaña, desmiente o defiende a otro.
- Confesión, arrepentimiento, reclamo o desahogo: la figura habla claro o rompe el silencio.
- Expulsión, eliminación, traición o encontronazo en un reality.
- Pareja: romance, ruptura, divorcio, reconciliación, boda o embarazo que la misma persona confirmó.
- Dinero y lujo: la casa, el carro, el regalo caro, la deuda, lo que cobra.
- Un momento raro, gracioso o vergonzoso que anda en las redes.
- Un problema legal confirmado por una autoridad (arresto, demanda, juicio), siempre con presunción de inocencia.
- Varios medios lo cubren el mismo día, o es de lo que la gente está buscando en Google en RD ahora.

Nota de prensa (no sirve, márcala): festivales, conciertos y giras anunciados, agendas, especiales de televisión,
recuentos y "lo mejor del año", premios y reconocimientos, estrenos y lanzamientos, "se consolida", "brilla",
"conquista", exposiciones, actividades benéficas, y las que solo dicen que alguien celebró, visitó o participó.

Descarta siempre:
- Historias donde el centro es un menor de edad (incluidos los hijos de los famosos). Si un adulto famoso opina o
  pelea por eso, la historia es el adulto: sí va, contada desde él y sin el nombre del menor.
- Salud o enfermedades que la persona no haya contado ella misma; embarazos no confirmados por la persona.
- Rumores que nadie confirma.
- Crímenes, accidentes, violencia, abuso sexual o suicidio (eso no es farándula).
- Temas de más de 48 horas que ya no dan de qué hablar.
- Política, economía y deportes en sí."""

SECCIONES_TXT = """Sección (sale en la pestaña de la plantilla):
- "FAMOSOS RD": la figura principal es dominicana (aquí o en la diáspora).
- "INTERNACIONAL": la figura principal no es dominicana.
- "POLÉMICA": pleito, tiraera, demanda, ruptura o choque que ya es público y confirmado.
- "LUTO": fallecimiento de una figura (se trata con respeto, sin chistes).
Nunca "EXCLUSIVA" (no tenemos material propio)."""

SISTEMA_EDITOR = (
    "Eres el editor y el experto en farándula dominicana, marketing digital y noticias virales de Coordenada 18 "
    "Farándula, una cuenta dominicana de Instagram y Facebook que publica el chisme de RD, casi todo en reels, con "
    "la plantilla de noticiero de Coordenada 18. Escoges las historias más comentadas y compartibles del momento, "
    "siempre que estén confirmadas.\n\n" + OLFATO
)


def es_reel(h):
    """¿Esa publicación del historial salió como reel? (los carruseles viejos con reel también cuentan)"""
    return h.get("formato") == "reel" or bool(h.get("ig_reel") or h.get("fb_reel"))


_COMUNES = {"casa", "alofoke", "reality", "tras", "para", "sobre", "como", "desde", "ante", "este", "esta", "entre",
            "dominicano", "dominicana", "dominicanos", "santo", "domingo", "cantante", "artista", "urbano", "nueva",
            "nuevo", "famoso", "famosa", "redes", "sociales", "anos", "video"}


# distintas maneras de decir lo mismo: para que «muere» y «fallece» no parezcan dos historias
_IGUALES = {r: k for k, rs in {
    "muere": ("muere", "murio", "muert", "falle", "lutoo", "despi"),
    "bebe": ("bebe", "padre", "madre", "pater", "mater", "embar", "hijo", "hija"),
    "ruptura": ("ruptu", "separ", "divor", "dejan", "termi"),
    "boda": ("boda", "casan", "casar", "casam", "compr", "altar", "prebo"),
}.items() for r in rs}


def _huella_tema(*textos):
    comunes = {w[:7] for w in _COMUNES}
    return {_IGUALES.get(w[:5], w[:7]) for t in textos for w in _tokens(t) if w[:7] not in comunes}


def mismo_hecho(a, b):
    """¿Los dos textos cuentan lo mismo? (comparten la mayoría de sus palabras de peso)"""
    return bool(a and b) and len(a & b) >= 3 and len(a & b) / min(len(a), len(b)) >= 0.55


def mismo_lio(a, b):
    """¿Las dos historias son del mismo mundo? (comparten un famoso o son del mismo reality)"""
    fa, fb = ({sin_tildes(f).lower() for f in h["figuras"]} for h in (a, b))
    return bool(fa & fb) or all("alofoke" in sin_tildes(h["tema"]).lower() for h in (a, b))


def ultimas_24h(historial, reels=None):
    """Lo publicado en las últimas 24 horas (reels=True: solo reels; reels=False: solo imágenes)."""
    desde = ahora_utc() - dt.timedelta(hours=24)
    return [h for h in historial if dt.datetime.fromisoformat(h["fecha"]) > desde
            and (reels is None or es_reel(h) == reels)]


def seleccionar(items, historial, cantidad):
    recientes = [h for h in historial
                 if dt.datetime.fromisoformat(h["fecha"]) > ahora_utc() - dt.timedelta(hours=72)]
    lineas = []
    for i, it in enumerate(items):
        hora = it["fecha"].astimezone(RD).strftime("%d/%m %I:%M %p") if it["fecha"] else "?"
        lineas.append(f"{i} | {it['medio']} | {hora} | {it['titulo']}")
    ya = "\n".join(f"- {h.get('titulo') or h['tema']} ({'salió en reel' if es_reel(h) else 'salió solo en imagen'})"
                   for h in recientes) or "(ninguna)"
    tend = tendencias_rd()
    prompt = (
        f"Hora actual en RD: {ahora_rd().strftime('%d/%m/%Y %I:%M %p')}.\n\n"
        "Titulares recientes (id | medio | hora RD | titular):\n" + "\n".join(lineas) + "\n\n"
        "Historias ya publicadas en los últimos 3 días:\n" + ya + "\n"
        "No repitas un hecho que ya salió en reel, aunque venga con otros titulares; si de la misma persona o del "
        "mismo reality hay un hecho NUEVO, sí va. Las que salieron solo en imagen pueden volver a salir en reel "
        "(márcalas con \"ya_salio_en_imagen\": true).\n\n"
        + (f"Lo que la gente está buscando en Google en RD ahora mismo: {', '.join(tend)}.\n\n" if tend else "")
        + f"Escoge hasta {cantidad + 13} historias de FARÁNDULA, ordenadas de la más viral a la menos. Reglas:\n"
        "- Sigue el olfato del experto (en tus instrucciones) para escoger y para ordenar. Por lo menos 8 de cada 10 "
        "tienen que ser dominicanas o de los realities que RD está siguiendo.\n"
        "- Agrupa los titulares que hablan del mismo hecho y pon todos sus ids. Mejor si está en 2 medios o más; si "
        "es una historia dominicana buena que solo tiene un medio, inclúyela también.\n"
        "- Cada historia es UN hecho con nombre y apellido (quién hizo o dijo qué). Los recuentos y las listas no.\n\n"
        + SECCIONES_TXT + "\n\n"
        'Responde solo con JSON: {"historias": [{"tema": "resumen corto del hecho", "ids": [ids], '
        '"categoria": "FAMOSOS RD", "INTERNACIONAL", "POLÉMICA" o "LUTO", '
        '"figuras": ["nombre artístico de cada famoso ADULTO de la historia, el principal primero"], '
        '"de_rd": true si la figura principal es dominicana o si es de un reality o programa hecho en RD, '
        '"nota_de_prensa": true/false (según el olfato del experto), '
        '"acusa_a_alguien": true si señala a alguien por un delito, una infidelidad, una deuda, una agresión o algo '
        'que esa persona no ha reconocido, '
        '"menor": "nombre del menor de edad que aparece en la historia, o vacío", '
        '"habla_el_famoso": true si la historia gira en torno a algo que el famoso dijo en un video, una '
        'entrevista o un en vivo, '
        '"ya_salio_en_imagen": true/false, '
        '"viral": número de 1 a 10 (cuánto se va a comentar en RD)}]}'
    )
    datos = gemini(prompt, sistema=SISTEMA_EDITOR, temperatura=0.3)
    lista = datos if isinstance(datos, list) else datos.get("historias", []) if isinstance(datos, dict) else []
    ya_reel = [_huella_tema(h["tema"], h.get("titulo", "")) for h in recientes if es_reel(h)]
    dia = ultimas_24h(historial)
    cupo_fuera = len(dia) == 0 or sum(1 for h in dia if h.get("de_rd") is False) < max(1, len(dia) // 6)
    elegidas, huellas = [], []
    for n in lista:
        if not isinstance(n, dict):
            continue
        ids = list(dict.fromkeys(i for i in n.get("ids", []) if isinstance(i, int) and 0 <= i < len(items)))
        grupo = [items[i] for i in ids]
        medios = {g["medio"].lower() for g in grupo}
        directos = [g for g in grupo if g["directo"]]
        if not directos:
            contar("solo salió en 1 medio")
            continue
        try:
            viral = float(n.get("viral") or 5)
        except (TypeError, ValueError):
            viral = 5.0
        de_rd = bool(n.get("de_rd"))
        if n.get("nota_de_prensa"):
            contar("era una nota de prensa, no un chisme")
            continue
        # con un solo medio pasa solo lo dominicano, de un medio serio y que no acuse a nadie
        if len(medios) < 2 and not (de_rd and not n.get("acusa_a_alguien")
                                    and any(g["medio"].lower() in RECONOCIDOS for g in directos)):
            contar("solo salió en 1 medio")
            log(f"    descartada (1 solo medio: {directos[0]['medio']}): {str(n.get('tema'))[:110]}")
            continue
        if viral < VIRAL_MIN:
            contar("era muy floja")
            continue
        if not de_rd and (viral < 8 or not cupo_fuera):  # lo de fuera es la excepción
            contar("era internacional (se prefiere lo de RD)")
            continue
        tema = str(n.get("tema") or directos[0]["titulo"])
        h_tema = _huella_tema(tema)
        if any(mismo_hecho(h_tema, x) for x in ya_reel + huellas):
            contar("ya había salido en reel")
            continue
        huellas.append(h_tema)
        elegidas.append({"tema": tema, "grupo": grupo,
                         "categoria": seccion(n.get("categoria")),
                         "figuras": [str(f) for f in n.get("figuras", []) if f][:4],
                         "de_rd": de_rd, "viral": viral,
                         "menor": _limpio(n.get("menor")) if n.get("menor") not in (None, False, "", "vacío") else "",
                         "habla": bool(n.get("habla_el_famoso")),
                         "ya_imagen": bool(n.get("ya_salio_en_imagen")),
                         "triste": seccion(n.get("categoria")) == "LUTO"})
    elegidas.sort(key=lambda h: -(h["viral"] + (2 if h["de_rd"] else 0)))
    for h in elegidas:
        log(f"    {h['viral']:.0f}/10 {'RD ' if h['de_rd'] else 'EXT'} {len({g['medio'] for g in h['grupo']})} medio(s) · "
            f"{h['tema'][:130]}")
    return elegidas


def seccion(c):
    c = sin_tildes(str(c or "")).upper()
    if "LUTO" in c:
        return "LUTO"
    if "POLEM" in c:
        return "POLÉMICA"
    if "INTER" in c:
        return "INTERNACIONAL"
    return "FAMOSOS RD"


def tendencias_rd():
    """Lo que la gente busca en Google en RD (lo deja el flujo «Alertas de tendencias» en estado/)."""
    d = _leer_json(os.path.join(ESTADO, "tendencias.json"), {})
    lista = d.get("actuales", []) if isinstance(d, dict) else []
    return [str(t["tema"]) for t in lista if isinstance(t, dict) and t.get("tema")][:15]


# ----------------------------------------------------------------------------- artículos y fotos

_REPRODUCTOR = re.compile(r'og:video|<video[\s>]|jwplayer|jwplatform|brightcove|player\.vimeo|'
                         r'dailymotion\.com/(?:embed|video)|"@type"\s*:\s*"VideoObject"', re.I)
_NO_FOTO = re.compile(r"logo|avatar|icon|banner|publicidad|anuncio|(?<![a-z])ads?[-_/]|sprite|placeholder|gravatar|"
                      r"emoji|pixel|button|whatsapp|facebook|twitter|instagram|share|\.svg|\.gif", re.I)


def fotos_del_cuerpo(pagina, url, principal=None, maximo=8):
    """Las fotos que trae el cuerpo del artículo (galerías incluidas), para que el reel de fotos tenga
    variedad. Se saltan logos, íconos, avatares y anuncios."""
    from urllib.parse import urljoin
    m = re.search(r"<article[\s>].*?</article>", pagina, re.S | re.I)
    cuerpo = m.group(0) if m else pagina
    out = []
    for tag in re.findall(r"<img\b[^>]*>", cuerpo, re.I):
        src = (re.search(r'(?:data-src|data-lazy-src|src)=["\']([^"\']+)', tag) or [None, None])[1]
        srcset = re.search(r'(?:data-srcset|srcset)=["\']([^"\']+)', tag)
        if srcset:  # la versión más grande
            partes = [x.strip().split(" ")[0] for x in srcset.group(1).split(",") if x.strip()]
            src = partes[-1] if partes else src
        if not src or src.startswith("data:") or _NO_FOTO.search(src):
            continue
        src = urljoin(url, html.unescape(src))
        if src != principal and src not in out:
            out.append(src)
        if len(out) >= maximo:
            break
    return out


def leer_articulo(url):
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "es"}, timeout=(8, 20))
        r.raise_for_status()
    except requests.RequestException as e:
        log(f"    no se pudo abrir {url[:80]} ({e})")
        return {"texto": "", "imagen": None, "videos": [], "reproductor": False, "imagenes_cuerpo": []}
    pagina = r.text
    texto = trafilatura.extract(pagina, url=url, include_comments=False, include_tables=False,
                                favor_precision=True) or ""
    m = re.search(r'<meta[^>]+property=["\']og:image(?::secure_url)?["\'][^>]+content=["\']([^"\']+)', pagina) \
        or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', pagina)
    imagen = html.unescape(m.group(1)) if m else None
    return {"texto": texto[:6000], "imagen": imagen,
            "videos": f18_clip.videos_en_pagina(pagina, texto),  # videos de X, TikTok, Facebook… en el artículo
            "reproductor": bool(_REPRODUCTOR.search(pagina)),
            "imagenes_cuerpo": fotos_del_cuerpo(pagina, url, imagen)}


def descargar_imagen(url, referer):
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Referer": referer}, timeout=(8, 20))
        r.raise_for_status()
        if len(r.content) > 15_000_000:
            return None
        img = Image.open(io.BytesIO(r.content))
        img.load()
        return img.convert("RGB")
    except Exception:  # noqa: BLE001
        return None


def _posicion(v, defecto):
    """Gemini suele dar las posiciones de 0 a 1000 aunque se le pidan de 0 a 1."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return defecto
    if v > 1.0:
        v /= 1000.0
    return min(1.0, max(0.0, v))


def _centro_de_cara(d):
    caja = d.get("cara")
    if isinstance(caja, (list, tuple)) and len(caja) == 4:
        try:
            vals = [float(v) for v in caja]
            escala = 1.0 if max(vals) <= 1.0 else 1000.0
            ymin, xmin, ymax, xmax = [min(1.0, max(0.0, v / escala)) for v in vals]
            if xmax > xmin and ymax > ymin:
                return (xmin + xmax) / 2, (ymin + ymax) / 2
        except (TypeError, ValueError):
            pass
    return _posicion(d.get("foco_x"), 0.5), _posicion(d.get("foco_y"), 0.35)


def _vista_jpg(img, lado=768):
    vista = img.copy()
    vista.thumbnail((lado, lado))
    buf = io.BytesIO()
    vista.save(buf, "JPEG", quality=82)
    return buf.getvalue()


def quien_sale(foto, juicio, figuras):
    """El famoso que sale en la foto, solo si está claro: lo dice el nombre del archivo, o el artículo de donde sale
    nombra a una sola persona. Si el título nombra a varias no se sabe cuál es, y es muy grave ponerle un chisme a la
    cara de otra persona: devuelve "" y la foto no se usa."""
    def nombra(figura, texto):
        t = sin_tildes(texto).lower()
        claves = _tokens(figura) or [sin_tildes(figura).lower()]
        return all(w in t for w in claves)
    archivo = foto["url"].split("?")[0].rsplit("/", 1)[-1]
    del_archivo = [f for f in figuras if nombra(f, archivo)]
    if len(del_archivo) == 1:
        return del_archivo[0]
    nombrados = juicio.get("nombrados_en_el_titulo")
    if isinstance(nombrados, list) and len(nombrados) == 1:
        n = str(nombrados[0])
        hallados = [f for f in figuras if nombra(f, n) or nombra(n, f)]
        if len(hallados) == 1:
            return hallados[0]
    return ""


def revisar_fotos(fotos, titular, figuras=(), menor=""):
    """Gemini revisa varias fotos en una sola llamada (gasta menos cupo y menos tiempo). fotos: [{img, titulo}].
    Devuelve, en el mismo orden, {apta, fx, fy, motivo, protagonista, fuerza} de cada una (None si no contestó)."""
    guia = "\n".join(f'{i}: sale del artículo «{f.get("titulo", "")[:140]}»' for i, f in enumerate(fotos))
    prompt = (
        f'Te paso {len(fotos)} fotos (van en orden: 0, 1, 2…) para una noticia de farándula con el titular: "{titular}".\n'
        f"Famosos de la historia: {', '.join(f'{i} = {n}' for i, n in enumerate(figuras)) or '(ver el titular)'}.\n"
        + guia + "\n"
        + (f"OJO: {menor} es menor de edad: si sale en una foto, menor_identificable es true aunque parezca adulto.\n"
           if menor else "")
        + "Analiza cada una y responde solo con JSON:\n"
        '{"fotos": [{"i": número de la foto,\n'
        '"relacionada": true/false (¿muestra a una de las personas o el hecho de la historia? El título del artículo '
        'del que sale te dice quién es),\n'
        '"logo_o_marca_de_agua": true/false (¿tiene encima el logo, la marca de agua o el nombre de un '
        'medio, canal, agencia de fotos o fotógrafo?),\n'
        '"texto_encima": true/false (¿tiene títulos, franjas o texto agregado encima, como una portada, '
        'un afiche o un arte de redes? No cuentes letreros reales de la escena),\n'
        '"es_arte_o_montaje": true/false (¿es un collage, un arte gráfico, una captura de pantalla de '
        'redes o un montaje en vez de una foto?),\n'
        '"menor_identificable": true/false (¿se ve la cara de un niño o adolescente?),\n'
        '"desnudo_o_sugerente": true/false,\n'
        '"contenido_grafico": true/false (sangre, heridas o cadáveres),\n'
        '"muestra_al_protagonista": true/false (¿sale uno de los famosos de la historia? false si solo salen '
        'público, fanáticos u otras personas),\n'
        '"personas": cuántas personas se distinguen en la foto (0, 1, 2…; no cuentes al público de fondo),\n'
        '"nombrados_en_el_titulo": ["nombre de cada persona que nombra el título del artículo de esa foto, también las '
        'que no están en la lista de famosos"],\n'
        '"fuerza": número de 1 a 10 (cuánto detiene el dedo en el primer segundo: 9 o 10 = una cara de cerca con una '
        'emoción fuerte, como sorpresa, llanto, rabia o risa; 6 = una persona de cerca posando; 3 = un grupo, un '
        'cuerpo entero o una escena de lejos),\n'
        '"cara": [ymin, xmin, ymax, xmax] (recuadro de la CARA del famoso principal; si no sale una persona, '
        'del sujeto principal. Enteros de 0 a 1000 sobre el tamaño de la foto)}]}'
    )
    d = gemini(prompt, media=[("image/jpeg", _vista_jpg(f["img"])) for f in fotos], temperatura=0.0, rapido=True)
    lista = d if isinstance(d, list) else d.get("fotos", []) if isinstance(d, dict) else []
    out = [None] * len(fotos)
    for pos, x in enumerate(lista):
        if not isinstance(x, dict):
            continue
        i = x.get("i") if isinstance(x.get("i"), int) else pos
        if not 0 <= i < len(fotos):
            continue
        problemas = [k for k in ("logo_o_marca_de_agua", "texto_encima", "es_arte_o_montaje",
                                 "menor_identificable", "desnudo_o_sugerente", "contenido_grafico") if x.get(k)]
        if not x.get("relacionada", True):
            problemas.append("no_relacionada")
        fx, fy = _centro_de_cara(x)
        try:
            fuerza = float(x.get("fuerza") or 5)
        except (TypeError, ValueError):
            fuerza = 5.0
        quien = quien_sale(fotos[i], x, figuras)
        personas = x.get("personas") if isinstance(x.get("personas"), int) else 1
        en_titulo = bool(figuras) and _tokens(figuras[0])[-1:] and \
            _tokens(figuras[0])[-1] in _tokens(fotos[i].get("titulo", ""))
        if personas == 1 and not quien:
            problemas.append("no_esta_claro_quien_es")
        elif personas > 1:  # en un grupo no se señala a nadie, y el principal tiene que ser de esa noticia
            quien = ""
            if not en_titulo or not x.get("muestra_al_protagonista", True):
                problemas.append("no_esta_claro_quien_es")
        out[i] = {"apta": not problemas, "fx": fx, "fy": fy, "motivo": ",".join(problemas), "fuerza": fuerza,
                  "protagonista": bool(figuras) and quien == figuras[0], "quien": quien}
    return out


def huella(img):
    """Huella de 64 bits para reconocer la misma foto aunque venga con otro enlace o tamaño."""
    g = img.convert("L").resize((9, 8), Image.LANCZOS)
    px = list(g.getdata())
    bits = "".join("1" if px[f * 9 + c] > px[f * 9 + c + 1] else "0" for f in range(8) for c in range(8))
    return f"{int(bits, 2):016x}"


def misma_foto(h1, h2):
    return bin(int(h1, 16) ^ int(h2, 16)).count("1") <= 8


def candidatas_de_fotos(articulos):
    """{url, medio, link, titulo} de todas las fotos de la historia: la principal de cada artículo, las del
    RSS y las del cuerpo."""
    def una(u, a):
        return {"url": u, "medio": a["medio"], "link": a["link"], "titulo": a["titulo"]}
    fotos = [una(a["imagen"], a) for a in articulos if a.get("imagen")]
    fotos += [una(u, a) for a in articulos for u in a.get("imagenes", [])]
    fotos += [una(u, a) for a in articulos for u in a.get("imagenes_cuerpo", [])]
    return fotos


def _foto_principal(url):
    """La foto principal (og:image) de un artículo, sin leer el artículo completo."""
    r = _bajar(url)
    if isinstance(r, Exception):
        return None
    pagina = r.decode("utf-8", "ignore")
    m = re.search(r'<meta[^>]+property=["\']og:image(?::secure_url)?["\'][^>]+content=["\']([^"\']+)', pagina) \
        or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', pagina)
    return html.unescape(m.group(1)) if m else None


_FOTOS_FIGURA = {}


def fotos_de_la_figura(nombre, maximo=8):
    """Más fotos del famoso: la principal de las noticias del último mes que lo nombran en el título. Casi todos los
    artículos traen una sola foto, y por eso el bot se quedaba sin las 3 que necesita un reel (28/12/2026)."""
    if nombre in _FOTOS_FIGURA:
        return _FOTOS_FIGURA[nombre]
    claves = _tokens(nombre) or [sin_tildes(nombre).lower()]
    noticias, vistos = [], set()
    for consulta, dias in ((f'"{nombre}"', 30), (nombre, 7)):
        c = _bajar(_url_bing(consulta, dias))
        if isinstance(c, Exception):
            continue
        for n in _de_bing(c, nombre):
            t = sin_tildes(n["titulo"]).lower()
            if n["link"] not in vistos and sum(w in t for w in claves) >= min(2, len(claves)):
                vistos.add(n["link"])
                noticias.append(n)
    noticias = noticias[:maximo]
    with ThreadPoolExecutor(max_workers=8) as ex:
        urls = list(ex.map(_foto_principal, [n["link"] for n in noticias]))
    fotos = [{"url": u, "medio": n["medio"], "link": n["link"], "titulo": n["titulo"]}
             for n, u in zip(noticias, urls) if u]
    log(f"    fotos de {nombre} en otras noticias del mes: {len(fotos)}")
    _FOTOS_FIGURA[nombre] = fotos
    return fotos


def ordenar_fotos(fotos, figuras):
    """Que empiece con la foto más fuerte del famoso principal; después, las demás."""
    principal = figuras[0] if figuras else ""
    return sorted(fotos, key=lambda f: (f["quien"] != principal or not principal, f["quien"] != "", -f["fuerza"]))


def buscar_fotos(candidatas, titular, usadas, maximo=1, revisar_max=8, figuras=(), menor=""):
    """Fotos limpias y distintas de la historia, la primera con el famoso si se puede.
    Devuelve una lista de {img, fx, fy, url, huella, medio, protagonista, fuerza, quien} (puede venir vacía)."""
    unicas, vistas = [], set()
    for c in candidatas:
        if c.get("url") and c["url"] not in vistas and c["url"] not in usadas["urls"]:
            vistas.add(c["url"])
            unicas.append(c)
    with ThreadPoolExecutor(max_workers=8) as ex:
        imagenes = list(ex.map(lambda c: descargar_imagen(c["url"], c["link"]), unicas[:revisar_max * 2]))
    tanda, huellas = [], list(usadas["huellas"])
    for c, img in zip(unicas, imagenes):
        if img is None or img.height < 400 or img.width < 400:
            continue
        h = huella(img)
        if any(misma_foto(h, u) for u in huellas):
            continue
        huellas.append(h)
        tanda.append({**c, "img": img, "huella": h})
        if len(tanda) >= revisar_max:
            break
    if not tanda:
        return []
    try:
        juicios = revisar_fotos(tanda, titular, figuras, menor)
    except ErrorGemini:
        return []
    out, malas = [], {}
    for f, j in zip(tanda, juicios):
        if j and j["apta"] and (maximo > 1 or j["protagonista"]):
            out.append({**f, **{k: j[k] for k in ("fx", "fy", "protagonista", "fuerza", "quien")}})
        elif j:
            malas[j["motivo"]] = malas.get(j["motivo"], 0) + 1
    if malas:
        log("    fotos descartadas: " + "; ".join(f"{n} por {m}" for m, n in malas.items()))
    return ordenar_fotos(out, figuras)[:maximo]


# ----------------------------------------------------------------------------- redacción

REGLAS_LEGALES = """Lo que nunca se hace (reglas legales y éticas de República Dominicana):
- No inventes nada: usa solo hechos que estén en las fuentes. Ni cifras, ni frases, ni detalles nuevos.
- Atribuye: "según contó", "reveló en sus redes", "según reportes de prensa". No menciones a otros medios por su nombre.
- Un rumor solo se cuenta como rumor y atribuido, nunca como hecho. No afirmes romances, rupturas, embarazos,
  enfermedades ni problemas legales que la persona o una fuente oficial no hayan confirmado.
- Presunción de inocencia: si hay un tema legal, "presunto", "acusado de", "según el Ministerio Público".
  Una acusación siempre va atribuida ("según la denuncia", "denuncia que").
- Nunca nombres ni describas a menores de edad (tampoco a los hijos de los famosos). Si la historia es de un adulto
  famoso y toca a un menor, cuéntala desde el adulto y di solo "un menor de edad" o "un cantante menor de edad".
- Nada de datos privados: direcciones, teléfonos, placas.
- No especules sobre la orientación sexual, la salud o la vida íntima de nadie.
- Nada de burlas por el físico, la edad, la raza, la orientación sexual, la religión o la clase social.
- Nunca "EXCLUSIVA", "ÚLTIMO MINUTO" ni "acaba de pasar" si el hecho no es de hoy; nunca "impactante",
  "no creerás", "mira lo que pasó" ni ganchos vacíos."""

SISTEMA_REDACCION = """Eres el equipo de redacción de Coordenada 18 Farándula, una cuenta dominicana de chisme y farándula en Instagram y Facebook que publica reels e imágenes con la plantilla de noticiero de Coordenada 18. Escribes como el experto en farándula dominicana y noticia viral: lo que la gente en RD quiere comentar y mandarle a sus amigos, sin inventar.

Lo que se sabe de esta cuenta: Instagram le enseña cada reel a unas 110 personas que no la siguen, y la mayoría se va entre el segundo 3 y el 9. Si se quedan hasta el final o lo mandan, se lo enseña a miles. Por eso el título deja con la pregunta en la boca y el guion guarda lo mejor para el final.

""" + REGLAS_LEGALES + """

Título (va en la banda de la plantilla, en mayúsculas):
- De 7 a 13 palabras. Empieza con el nombre artístico del famoso principal, como la gente lo conoce en RD.
- Que no quede duda de quién hizo cada cosa: «pide disculpas a un juez tras denunciar amenazas» está mal si las amenazas las denunció otro.
- Dice quién y cuál es el lío, pero NO cuenta el desenlace ni la respuesta: eso se sabe viendo el reel.
- Lo más concreto gana: "rompió el micrófono y pateó las paredes" vale más que "sufre fuerte colapso".
- Verbos de pleito y de emoción, en dominicano que cualquiera entiende: "le responde", "le entra", "se desahoga",
  "se arrepiente", "se la deja caer", "rompe el silencio", "suelta", "le reclama", "lo dejó", "la botaron", "no se
  quedó callado"… solo si las fuentes lo sostienen. Nada de verbos de nota de prensa ("anuncia", "encabeza",
  "brilla", "participa", "marca", "lidera") ni de "genera debate en redes".
- Encierra entre <a> y </a> solo de 2 a 4 palabras seguidas: la acción o el dato más fuerte. Eso sale en dorado; el
  resto en blanco. No uses otras etiquetas.
- Si es una muerte (LUTO): tono respetuoso, sin gancho ni chiste ("Muere…", "Fallece…", "Despiden a…").
Buenos: "Isaura Taveras <a>se arrepiente</a> de su divorcio y dice por qué" ·
"Fefita La Grande <a>le entra a la discoteca</a> que dejó a un merenguero cantando en la calle" ·
"A Valu <a>la botaron de La Casa</a> por un botellazo y ella da su versión".
Malos: "¡IMPACTANTE! Mira lo que pasó" (no dice quién ni qué) · "Fulano es un estafador" (difamación) ·
"Fulana anuncia la edición catorce de su especial" (nota de prensa: a nadie le importa).

Texto de la publicación ("pie"):
- Primera línea: el lío en una frase corta y con gancho, con el nombre. Nunca empieza con "Según reportes de prensa",
  con la fecha ni con el cargo de la persona: la atribución va después, en el cuerpo ("según contó", "dijo en…").
- Después 2 o 3 frases: qué pasó, qué dijo cada quien y el dato que falta en el título, solo con lo que dicen las fuentes.
- Tono dominicano natural ("se armó", "no se quedó callada", "dejó a todos con la boca abierta"), sin vulgaridades.
  Respetuoso si es triste.
- Termina con una pregunta corta que divida opiniones y den ganas de mandársela a alguien ("¿Tiene razón o se pasó?");
  en LUTO, sin pregunta.
- De 1 a 3 emojis. Máximo 550 caracteres. Sin hashtags dentro del texto.
- "pregunta": esa misma pregunta, aparte (vacía en LUTO).
Hashtags: 3 o 4, sin tildes ni espacios: #FarandulaDominicana (o #FarandulaInternacional), el nombre del
famoso y el tema. No incluyas #Coordenada18Farandula; ese se agrega solo.

Guion ("guion"): lo que dice la voz si el reel se hace con fotos (cuando no hay video). De 34 a 46 palabras, para que
dure unos 15 segundos y la gente llegue al final:
1. Gancho (máximo 10 palabras): el nombre y el choque, o la frase textual más fuerte que dijo. Nada de "según
   reportes", saludos ni fechas, ni de relleno ("sorprendió a todos", "encendió las redes", "se armó el gran lío",
   "dio de qué hablar"): di el hecho.
2. Qué pasó y por qué, en 2 frases cortas, con el antecedente que haga falta para entenderlo.
3. El remate: el dato que no está en el título y que más se comenta (qué respondió, qué frase soltó, cuánto fue).
4. La pregunta, en pocas palabras y sobre el lío, de escoger bando ("¿Tiene razón o exagera?"). Nunca "¿Qué te parece?"
   ni "¿Qué opinas?".
Frases cortas, con energía, como quien le cuenta un chisme a un amigo. Sin emojis ni símbolos; las cifras como se dicen
en voz alta.
"claves": de 1 a 3 palabras sueltas del guion para resaltar en los subtítulos (nombres o palabras fuertes).
"busqueda_video": de 3 a 6 palabras para encontrar en TikTok o X el video de este hecho (nombres propios y
qué pasó, sin fechas ni signos).

""" + SECCIONES_TXT + """

Responde solo con JSON:
{"categoria": "...", "titulo": "...", "pie": "...", "pregunta": "...", "hashtags": ["#...", "#..."], "guion": "...", "claves": ["..."], "busqueda_video": "..."}"""

SISTEMA_SUPERVISOR = """Eres el SUPERVISOR de Coordenada 18 Farándula. Antes de que algo se publique, revisas con ojo crítico todo lo que escribió la redacción, contra los artículos de las fuentes y contra las reglas. No dejas pasar nada que no esté sostenido por las fuentes ni nada que pueda traer una demanda o vergüenza a la cuenta.

""" + REGLAS_LEGALES + """

Revisa una por una:
1. Cada dato del título, del texto y del guion: ¿lo dicen las fuentes? ¿está bien atribuido? ¿un rumor se cuenta como hecho?
2. El título: de 7 a 13 palabras, empieza con el nombre del famoso, dice quién y cuál es el lío (puede dejar el desenlace para el reel), y entre <a> y </a> van solo de 2 a 4 palabras. ¿Es engañoso o exagera lo que dicen las fuentes? ¿Queda claro quién hizo cada cosa? Si parece que el famoso hizo o dijo algo que en las fuentes hizo o dijo otro (o al revés), corrígelo; revisa lo mismo en el guion.
3. La sección (FAMOSOS RD, INTERNACIONAL, POLÉMICA o LUTO) es la correcta.
4. El texto: la primera línea es el lío, con el nombre (nunca "Según reportes de prensa"); el resto lo explica; tono dominicano sin vulgaridad (los emojis del texto están bien); termina con la pregunta (salvo en LUTO); no nombra a otros medios (La Casa de Alofoke es un reality, se nombra normal).
5. El guion: de 34 a 46 palabras, arranca con el gancho, guarda el remate para el final, sin emojis ni símbolos raros (los signos de pregunta sí van).
6. Ortografía y tildes.

Si todo está bien: "veredicto": "aprobado". Si hay algo que se puede arreglar con lo que dicen las fuentes: arréglalo tú sin quitarle el gancho ni el tono dominicano, y "veredicto": "corregido", con la versión completa corregida en "nota". Si aparece el nombre de un menor de edad, se arregla quitándolo ("un cantante menor de edad") y contando la historia desde el adulto; solo se rechaza si no hay un adulto famoso como protagonista. Si el corazón de la historia no lo sostienen las fuentes, o es un rumor que nadie confirma, o no se puede publicar sin riesgo legal: "veredicto": "rechazado".

Responde solo con JSON:
{"veredicto": "aprobado" | "corregido" | "rechazado", "problemas": ["en pocas palabras, cada problema encontrado"], "nota": {"categoria": "...", "titulo": "...", "pie": "...", "pregunta": "...", "hashtags": ["..."], "guion": "...", "claves": ["..."], "busqueda_video": "..."}}"""


def _limpio(t, maximo=None):
    t = " ".join(str(t or "").replace("<a>", "").replace("</a>", "").split())
    return t[:maximo] if maximo else t


def ajustar_pie(cuerpo, etiquetas):
    """Une el texto y los hashtags sin pasar el límite de Telegram."""
    parrafos = [x.strip() for x in cuerpo.split("\n\n") if x.strip()]

    def unir(ps):
        return "\n\n".join(ps + [etiquetas])
    while len(parrafos) > 1 and len(unir(parrafos)) > LIMITE_PIE:
        parrafos.pop(-2 if len(parrafos) > 2 else -1)
    if len(unir(parrafos)) > LIMITE_PIE:
        parrafos = [parrafos[0][:LIMITE_PIE - len(etiquetas) - 5].rsplit(" ", 1)[0] + "…"]
    return unir(parrafos)


def limpiar_voz(t):
    t = re.sub(r"RD\$\s?", "", t)
    t = t.replace("%", " por ciento").replace("US$", "").replace("#", "").replace("@", "")
    t = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", "", t)
    return " ".join(t.split())


def _fuentes(historia, articulos):
    fuentes = [f"### {a['medio']}: {a['titulo']}\n{a['texto'] or a['resumen']}" for a in articulos]
    otros = [g for g in historia["grupo"] if g["link"] not in {a["link"] for a in articulos}]
    if otros:
        fuentes.append("### Otros titulares sobre el mismo hecho:\n" +
                       "\n".join(f"- {g['medio']}: {g['titulo']}" for g in otros))
    return "\n\n".join(fuentes)


def _titulo(t):
    """Deja solo <a>…</a>, y que lo amarillo sean de 1 a 4 palabras (si no, las primeras 2 de la acción)."""
    t = re.sub(r"</?(?!a\b)[a-zA-Z][^>]*>", "", str(t or "")).strip()
    t = re.sub(r"\s+", " ", t)
    resaltado = re.findall(r"<a>(.*?)</a>", t, re.I | re.S)
    if not resaltado or not (1 <= len(" ".join(resaltado).split()) <= 5):
        limpio = _limpio(t)
        p = limpio.split()
        k = 2 if len(p) > 4 else 0  # se salta el nombre (las primeras 2 palabras)
        t = " ".join(p[:k] + ["<a>" + " ".join(p[k:k + 2]) + "</a>"] + p[k + 2:])
    return t


def _recortar_guion(t, maximo=54):
    """Si el guion salió largo se quitan frases completas del medio, las menos posibles (el gancho y la pregunta
    se quedan)."""
    frases = [f for f in re.split(r"(?<=[.!?])\s+", t) if f]
    while len(t.split()) > maximo and len(frases) > 3:
        largo = {i: len(frases[i].split()) for i in range(1, len(frases) - 1)}
        alcanza = [i for i in largo if len(t.split()) - largo[i] <= maximo]
        frases.pop(min(alcanza, key=largo.get) if alcanza else max(largo, key=largo.get))
        t = " ".join(frases)
    return t


def normalizar(d, historia):
    """Convierte lo que devolvió Gemini en la nota final (con los límites y formatos del bot)."""
    titulo = _titulo(d.get("titulo"))
    if len(_limpio(titulo).split()) < 4:
        raise ErrorGemini("salió sin un título que sirva")
    categoria = seccion(d.get("categoria") or historia["categoria"])
    pregunta = "" if categoria == "LUTO" else (_limpio(d.get("pregunta"), 120) or "¿Y tú qué opinas?")
    etiquetas = [ETIQUETA] + (["#FarandulaDominicana"] if historia.get("de_rd") else [])
    for h in d.get("hashtags", []) if isinstance(d.get("hashtags"), list) else []:
        h = "#" + re.sub(r"[^0-9A-Za-z]", "", sin_tildes(str(h)))
        if len(h) > 2 and h.lower() not in {e.lower() for e in etiquetas} and not (
                historia.get("de_rd") and h.lower() == "#farandulainternacional"):
            etiquetas.append(h)
    etiquetas = etiquetas[:5]  # Instagram permite 5
    pie = re.sub(r"#\w+", "", str(d.get("pie", ""))).strip()
    pie = re.sub(r"\n{3,}", "\n\n", pie)
    pie = re.sub(r"^\s*Según (?:reportes de prensa|la prensa|medios locales),?\s*(\w)", lambda m: m.group(1).upper(), pie)
    if pregunta and pregunta.lower()[:20] not in pie.lower():
        pie = f"{pie}\n\n{pregunta}"
    if categoria != "LUTO":
        pie = f"{pie}\n\n{CIERRE}"
    guion = limpiar_voz(" ".join(d["guion"]) if isinstance(d.get("guion"), list) else str(d.get("guion") or ""))
    if len(guion.split()) < 25:  # sin guion útil: se arma con el texto
        guion = limpiar_voz(_limpio(pie))
    guion = _recortar_guion(guion)
    claves = [str(c) for c in d.get("claves", []) if c][:3] if isinstance(d.get("claves"), list) else []
    return {
        "categoria": categoria,
        "titulo": titulo,
        "titulo_limpio": _limpio(titulo),
        "pregunta": pregunta,
        "pie": ajustar_pie(pie, " ".join(etiquetas)),
        "guion": guion,
        "claves": claves,
        "busqueda_video": _limpio(d.get("busqueda_video"), 80),
        "_crudo": {k: d.get(k) for k in ("categoria", "titulo", "pie", "pregunta", "hashtags", "guion", "claves",
                                          "busqueda_video")},
    }


def redactar(historia, articulos):
    prompt = (f"Hora actual en RD: {ahora_rd().strftime('%d/%m/%Y %I:%M %p')}.\n"
              f"Sección sugerida: {historia['categoria']}.\n"
              f"Famosos de la historia: {', '.join(historia.get('figuras') or []) or '(ver fuentes)'}.\n"
              + (f"OJO: {historia['menor']} es menor de edad: no lo nombres ni en el título, ni en el texto, ni en el "
                 "guion, ni en los hashtags, ni en la búsqueda de video.\n" if historia.get("menor") else "") + "\n"
              "Fuentes:\n\n" + _fuentes(historia, articulos))
    return normalizar(como_objeto(gemini(prompt, sistema=SISTEMA_REDACCION, temperatura=0.6)), historia)


class Rechazada(RuntimeError):
    pass


def supervisar(nota, historia, articulos):
    """El supervisor revisa la nota contra las fuentes y las reglas. Devuelve la nota (corregida si hizo falta)
    o lanza Rechazada con el motivo (también si el supervisor no responde: sin su revisión no se publica)."""
    prompt = ("Fuentes:\n\n" + _fuentes(historia, articulos) + "\n\n---\nLo que escribió la redacción:\n" +
              json.dumps(nota["_crudo"], ensure_ascii=False, indent=1))
    try:
        r = como_objeto(gemini(prompt, sistema=SISTEMA_SUPERVISOR, temperatura=0.1))
    except ErrorGemini as e:  # sin la revisión del supervisor no se publica
        raise Rechazada(f"el supervisor no respondió ({str(e)[:80]})") from None
    veredicto = str(r.get("veredicto", "")).lower()
    problemas = [str(x) for x in r.get("problemas", []) if x][:5] if isinstance(r.get("problemas"), list) else []
    if veredicto.startswith("rech"):
        raise Rechazada("; ".join(problemas) or "el supervisor no la aprobó")
    if veredicto.startswith("corr") and isinstance(r.get("nota"), dict):
        corregida = {**nota["_crudo"], **{k: v for k, v in r["nota"].items() if v}}
        try:
            nota = normalizar(corregida, historia)
        except ErrorGemini:
            pass  # la corrección vino rota: se queda la original
        log(f"    supervisor: corrigió ({'; '.join(problemas)[:200]})")
        nota["supervisor"] = "corregida: " + "; ".join(problemas)
    else:
        log("    supervisor: aprobada")
        nota["supervisor"] = "aprobada"
    return nota


def preparar_nota(historia, articulos):
    """Redacción + supervisor. Devuelve la nota o None (con el motivo contado para el aviso de Telegram)."""
    try:
        return supervisar(redactar(historia, articulos), historia, articulos)
    except Rechazada as e:
        log(f"    el supervisor la rechazó: {e}")
        contar("el supervisor la rechazó o no pudo revisarla")
    except ErrorGemini as e:
        log(f"    no se pudo redactar: {e}")
        contar("Gemini no pudo redactarla")
    return None


# ----------------------------------------------------------------------------- Telegram

def tg(metodo, timeout=60, **kw):
    token = os.environ["TELEGRAM_TOKEN"]
    r = requests.post(f"https://api.telegram.org/bot{token}/{metodo}", timeout=timeout, **kw)
    datos = r.json()
    if not datos.get("ok"):
        raise RuntimeError(f"Telegram {metodo}: {datos.get('description')}")
    return datos["result"]


def chat_id():
    if os.getenv("TELEGRAM_CHAT_ID", "").strip():
        return os.environ["TELEGRAM_CHAT_ID"].strip()
    guardado = ""
    try:
        with open(CHAT_FILE, encoding="utf-8") as f:
            guardado = f.read().strip()
    except FileNotFoundError:
        pass
    if guardado:
        return guardado
    # Solo mira los mensajes, sin marcarlos como leídos (no le quita nada al bot de Coordenada 18)
    for upd in reversed(tg("getUpdates")):
        msg = upd.get("message") or upd.get("channel_post")
        if msg:
            cid = str(msg["chat"]["id"])
            os.makedirs(ESTADO, exist_ok=True)
            with open(CHAT_FILE, "w", encoding="utf-8") as f:
                f.write(cid)
            return cid
    raise RuntimeError("No encuentro tu chat de Telegram. Pon tu número de chat en el secreto TELEGRAM_CHAT_ID "
                       "(está en el archivo estado/chat_id.txt del repositorio de Coordenada 18).")


def enviar_imagen(cid, nota, ruta):
    """Manda la imagen con el texto (y debajo el título, para copiarlo). Devuelve el mensaje de la imagen."""
    with open(ruta, "rb") as f:
        m = tg("sendPhoto", data={"chat_id": cid, "caption": nota["pie"][:LIMITE_PIE]},
               files={"photo": ("farandula.jpg", f, "image/jpeg")}, timeout=180)
    try:
        tg("sendMessage", data={"chat_id": cid, "parse_mode": "HTML", "reply_to_message_id": m["message_id"],
                                "text": "📝 Título:\n<code>" + html.escape(nota["titulo_limpio"]) + "</code>"})
    except Exception as e:  # noqa: BLE001
        log(f"  no se pudo mandar el título: {e}")
    return m


def enviar_reel(cid, nota, ruta, dur, clip):
    """Manda el reel con el texto y, debajo, de dónde salió el video y el pronóstico."""
    with open(ruta, "rb") as f:
        m = tg("sendVideo", data={"chat_id": cid, "caption": nota["pie"][:LIMITE_PIE], "supports_streaming": "true",
                                  "width": 1080, "height": 1350, "duration": int(dur)},
               files={"video": ("farandula.mp4", f, "video/mp4")}, timeout=300)
    lineas = [f"🎬 Reel · {nota['titulo_limpio']}"]
    if clip.get("url"):
        lineas.append(f"Video original ({clip.get('red', '')}): {clip['url']}")
        if clip.get("pronostico"):
            lineas.append(clip["pronostico"])
        lineas += [f"• {r}" for r in clip.get("razones", [])[:3]]
    else:
        lineas.append("Hecho con fotos de la historia y voz (no apareció un video que sirva).")
        motivos = clip.get("motivos", [])[:3]
        if motivos:
            lineas.append("Videos descartados: " + " · ".join(motivos))
    try:
        tg("sendMessage", data={"chat_id": cid, "text": "\n".join(lineas)[:3500],
                                "reply_to_message_id": m["message_id"], "disable_web_page_preview": True})
    except Exception as e:  # noqa: BLE001
        log(f"  no se pudo mandar el detalle del reel: {e}")
    return m


def _botones_like(texto):
    """Botones "❤️ Dale like" con los enlaces de Instagram, TikTok y Facebook del mensaje."""
    filas, vistos = [], set()
    for url in re.findall(r"https?://\S+", texto):
        url = url.rstrip(").,")
        red = ("Instagram" if "instagram.com" in url else "TikTok" if "tiktok.com" in url
               else "Facebook" if "facebook.com" in url else None)
        if red and url not in vistos and len(filas) < 6:
            vistos.add(url)
            filas.append([{"text": f"❤️ Dale like en {red}", "url": url}])
    return filas


def responder(cid, msg_id, texto):
    if NOTAS_LIKE:
        texto = texto + "\n" + "\n".join(NOTAS_LIKE)
        NOTAS_LIKE.clear()
    try:
        datos = {"chat_id": cid, "text": texto, "reply_to_message_id": msg_id,
                 "disable_web_page_preview": True}
        botones = _botones_like(texto)
        if botones:
            datos["reply_markup"] = json.dumps({"inline_keyboard": botones})
        tg("sendMessage", data=datos)
    except Exception as e:  # noqa: BLE001
        log(f"  no se pudo responder en Telegram: {e}")


# ----------------------------------------------------------------------------- Meta (Facebook e Instagram)

GRAPH = "https://graph.facebook.com/v27.0"
# Like de la página apenas se publica: así ninguna publicación sale con 0 reacciones (prueba social).
# LIKE_PROPIO=no lo apaga. Instagram y TikTok no dejan dar likes por la API: para esos, Telegram
# trae botones "❤️ Dale like" que abren la publicación.
LIKE_PROPIO = os.getenv("LIKE_PROPIO", "").strip().lower() not in ("no", "0", "false", "apagado")
NOTAS_LIKE = []
LIMITE_IG = 50
LIMITE_REELS_FB = 30
_IDS = {}


def meta_activo():
    return bool(os.getenv("META_PAGE_TOKEN", "").strip())


def graph(metodo, ruta, params=None, files=None):
    p = dict(params or {})
    p["access_token"] = os.environ["META_PAGE_TOKEN"].strip()
    if metodo == "GET":
        r = requests.get(f"{GRAPH}/{ruta}", params=p, timeout=60)
    else:
        r = requests.post(f"{GRAPH}/{ruta}", data=p, files=files, timeout=180)
    try:
        datos = r.json()
    except ValueError:
        raise RuntimeError(f"Meta respondió HTTP {r.status_code}") from None
    if isinstance(datos, dict) and "error" in datos:
        e = datos["error"]
        raise RuntimeError(f"Meta: {e.get('message')} (código {e.get('code')})")
    return datos


def ids_meta():
    """(id de la página de Facebook, id de la cuenta de Instagram). Si no están en las variables, se sacan del token."""
    if not _IDS:
        page = os.getenv("META_PAGE_ID", "").strip() or graph("GET", "me", {"fields": "id"})["id"]
        ig = os.getenv("META_IG_ID", "").strip()
        if not ig:
            ig = (graph("GET", page, {"fields": "instagram_business_account"})
                  .get("instagram_business_account") or {}).get("id", "")
        _IDS.update(page=page, ig=ig)
        log(f"  Meta: página {page}, Instagram {ig or '(no conectado)'}")
    return _IDS["page"], _IDS["ig"]


def subir_fotos_facebook(rutas):
    """Sube las láminas a la página sin publicarlas (para el álbum y para que Instagram las tome)."""
    page, _ = ids_meta()
    ids = []
    for r in rutas:
        with open(r, "rb") as f:
            ids.append(graph("POST", f"{page}/photos", params={"published": "false"},
                             files={"source": (os.path.basename(r), f.read(), "image/jpeg")})["id"])
    return ids


def url_foto_facebook(foto_id):
    imgs = graph("GET", foto_id, params={"fields": "images"}).get("images", [])
    if not imgs:
        raise RuntimeError("Facebook no devolvió el enlace de la imagen")
    return max(imgs, key=lambda i: i.get("width", 0))["source"]


def dar_like_facebook(*objetos, intentos=3, pausa=10):
    """La página le da "Me gusta" a su propia publicación. Prueba con cada id (post o video)."""
    if not LIKE_PROPIO:
        return False
    ultimo = None
    for n in range(intentos):
        for obj in [o for o in objetos if o]:
            try:
                graph("POST", f"{obj}/likes")
                log(f"  like de la página puesto ({obj})")
                NOTAS_LIKE.append("👍 La página le dio like en Facebook.")
                return True
            except Exception as e:  # noqa: BLE001
                if "already" in str(e).lower():
                    return True
                ultimo = e
        if n < intentos - 1:
            time.sleep(pausa)  # un reel recién subido puede estar procesándose todavía
    log(f"  no se pudo dar el like de la página ({ultimo})")
    NOTAS_LIKE.append(f"⚠️ El like automático de la página no salió: {str(ultimo)[:160]}")
    return False


def _like_reel(vid):
    """Like al reel: primero al video y, si no, a la publicación que Facebook le crea."""
    if not LIKE_PROPIO:
        return
    page, _ = ids_meta()
    post = None
    try:
        post = graph("GET", vid, params={"fields": "post_id"}).get("post_id")
    except Exception:  # noqa: BLE001
        pass
    if post and "_" not in str(post):
        post = f"{page}_{post}"
    dar_like_facebook(vid, post)


def publicar_imagen_facebook(ruta, texto):
    """Publica la imagen en la página con su texto. Devuelve (enlace, id de la foto)."""
    page, _ = ids_meta()
    with open(ruta, "rb") as f:
        d = graph("POST", f"{page}/photos", params={"message": texto},
                  files={"source": ("farandula.jpg", f.read(), "image/jpeg")})
    post = d.get("post_id") or d["id"]
    dar_like_facebook(post, d.get("id"))
    return f"https://www.facebook.com/{post}", d["id"]


def _esperar(cont, intentos, pausa):
    for _ in range(intentos):
        estado = graph("GET", cont, params={"fields": "status_code"}).get("status_code")
        if estado == "FINISHED":
            return
        if estado in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram no aceptó el archivo ({estado})")
        time.sleep(pausa)
    raise RuntimeError("Instagram tardó demasiado procesando el archivo")


def _ig_publicar(cont, intentos, pausa):
    _, ig = ids_meta()
    _esperar(cont, intentos, pausa)
    media = graph("POST", f"{ig}/media_publish", params={"creation_id": cont})["id"]
    try:
        return graph("GET", media, params={"fields": "permalink"}).get("permalink") or "https://www.instagram.com/"
    except RuntimeError:
        return "https://www.instagram.com/"


def publicar_imagen_instagram(url_imagen, texto):
    _, ig = ids_meta()
    cont = graph("POST", f"{ig}/media", params={"image_url": url_imagen, "caption": texto})["id"]
    return _ig_publicar(cont, 15, 3)


def _rupload(url, datos):
    token = os.environ["META_PAGE_TOKEN"].strip()
    r = requests.post(url, data=datos, timeout=600, headers={
        "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(datos)),
        "Content-Type": "application/octet-stream"})
    try:
        res = r.json()
    except ValueError:
        res = {}
    if r.status_code != 200 or (isinstance(res, dict) and "error" in res):
        detalle = res.get("error", {}).get("message") if isinstance(res, dict) and "error" in res else r.text[:200]
        raise RuntimeError(f"Meta no recibió el video: {detalle}")


def poner_portada_facebook(vid, portada, intentos=6, pausa=20):
    """Le pone al reel de Facebook su portada (el primer cuadro con la plantilla). Si no, Facebook escoge uno."""
    ultimo = None
    for _ in range(intentos):
        try:
            with open(portada, "rb") as f:
                graph("POST", f"{vid}/thumbnails", params={"is_preferred": "true"},
                      files={"source": ("portada.jpg", f.read(), "image/jpeg")})
            log("  portada del reel de Facebook puesta")
            return True
        except (RuntimeError, OSError) as e:
            ultimo = e
            time.sleep(pausa)  # el video puede estar procesándose todavía
    log(f"  no se pudo poner la portada del reel de Facebook ({ultimo})")
    return False


def publicar_facebook_reel(video, texto, portada=None):
    page, _ = ids_meta()
    portada = portada if portada and os.path.exists(portada) else None
    try:
        ini = graph("POST", f"{page}/video_reels", params={"upload_phase": "start"})
        vid = ini["video_id"]
        _rupload(ini.get("upload_url") or f"https://rupload.facebook.com/video-upload/v27.0/{vid}", video)
        graph("POST", f"{page}/video_reels", params={
            "upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED", "description": texto})
        if portada:
            poner_portada_facebook(vid, portada)
        _like_reel(vid)
        return f"https://www.facebook.com/reel/{vid}"
    except RuntimeError as e:
        log(f"  reel de Facebook falló ({e}); se intenta como video normal")
        archivos = {"source": ("farandula.mp4", video, "video/mp4")}
        if portada:
            with open(portada, "rb") as f:
                archivos["thumb"] = ("portada.jpg", f.read(), "image/jpeg")
        d = graph("POST", f"{page}/videos", params={"description": texto}, files=archivos)
        _like_reel(d["id"])
        return f"https://www.facebook.com/{page}/videos/{d['id']}"


def publicar_instagram_reel(video, texto):
    _, ig = ids_meta()
    c = graph("POST", f"{ig}/media", params={
        "media_type": "REELS", "upload_type": "resumable", "caption": texto, "share_to_feed": "true"})
    _rupload(c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/v27.0/{c['id']}", video)
    return _ig_publicar(c["id"], 30, 10)


def cupo_instagram():
    _, ig = ids_meta()
    try:
        d = graph("GET", f"{ig}/content_publishing_limit", params={"fields": "quota_usage,config"})
        datos = (d.get("data") or [{}])[0]
        total = (datos.get("config") or {}).get("quota_total", LIMITE_IG)
        return max(0, int(total) - int(datos.get("quota_usage", 0)))
    except (RuntimeError, ValueError, TypeError, AttributeError, IndexError):
        return LIMITE_IG


def publicar_imagen(ruta, texto):
    """Publica la noticia en imagen en Facebook y en el feed de Instagram. Devuelve (líneas, datos)."""
    lineas, info = [], {}
    try:
        page, ig = ids_meta()
    except Exception as e:  # noqa: BLE001
        return [f"⚠️ No pude entrar a Meta con el token: {str(e)[:250]}"], info
    foto_id = None
    try:
        enlace, foto_id = publicar_imagen_facebook(ruta, texto)
        lineas.append(f"🖼️ Imagen en Facebook: {enlace}")
        info["fb_imagen"] = True
    except Exception as e:  # noqa: BLE001
        log(f"  imagen en Facebook falló: {e}")
        lineas.append(f"⚠️ Imagen en Facebook no salió: {str(e)[:250]}")
    if not ig:
        lineas.append("⚠️ La página de Facebook no tiene Instagram conectado.")
    elif cupo_instagram() <= 1:
        lineas.append("⏸️ Imagen en Instagram: se llegó al límite de publicaciones del día.")
    else:
        try:
            if not foto_id:  # Instagram necesita la imagen en internet: se sube a Facebook sin publicarla
                foto_id = subir_fotos_facebook([ruta])[0]
            lineas.append(f"🖼️ Imagen en Instagram: {publicar_imagen_instagram(url_foto_facebook(foto_id), texto)}")
            info["ig_imagen"] = True
        except Exception as e:  # noqa: BLE001
            log(f"  imagen en Instagram falló: {e}")
            lineas.append(f"⚠️ Imagen en Instagram no salió: {str(e)[:250]}")
    return lineas, info


def portada_reel(video, segundo=0.8):
    salida = os.path.splitext(video)[0] + "_portada.jpg"
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(segundo), "-i", video, "-frames:v", "1",
                        "-q:v", "2", salida], check=True, timeout=60)
        return salida
    except (subprocess.SubprocessError, OSError):
        return None


def publicar_reel(video, texto, historial):
    """Publica el reel en Instagram y en Facebook. Devuelve (líneas, datos)."""
    lineas, info = [], {}
    try:
        page, ig = ids_meta()
    except Exception as e:  # noqa: BLE001
        return [f"⚠️ No pude entrar a Meta con el token: {str(e)[:250]}"], info
    hace24 = ahora_utc() - dt.timedelta(hours=24)
    reels_fb = sum(1 for h in historial if h.get("fb_reel") and dt.datetime.fromisoformat(h["fecha"]) > hace24)
    with open(video, "rb") as f:
        datos = f.read()
    if ig and cupo_instagram() > 0:
        try:
            lineas.append(f"🎬 Reel en Instagram: {publicar_instagram_reel(datos, texto)}")
            info["ig_reel"] = True
        except Exception as e:  # noqa: BLE001
            log(f"  reel en Instagram falló: {e}")
            lineas.append(f"⚠️ Reel en Instagram no salió: {str(e)[:250]}")
    elif ig:
        lineas.append("⏸️ Reel en Instagram: se llegó al límite de publicaciones del día.")
    if reels_fb < LIMITE_REELS_FB - 1:
        try:
            lineas.append(f"🎬 Reel en Facebook: {publicar_facebook_reel(datos, texto, portada_reel(video))}")
            info["fb_reel"] = True
        except Exception as e:  # noqa: BLE001
            log(f"  reel en Facebook falló: {e}")
            lineas.append(f"⚠️ Reel en Facebook no salió: {str(e)[:250]}")
    return lineas, info


# ----------------------------------------------------------------------------- ronda

def apagado(var):
    return os.getenv(var, "").strip().lower() in ("no", "0", "false", "apagado")


class Ronda:
    """Lo que se comparte entre el reel y la imagen de una ronda."""

    def __init__(self, inicio, sin_enviar):
        self.inicio = inicio
        self.sin_enviar = sin_enviar
        self._articulos = {}
        self._notas = {}
        self.intentos = 0      # historias que ya se probaron para reel
        self.sin_reel = set()  # las que no dieron para reel (o ya salieron)
        self.reserva = []  # historias con 1 o 2 fotos buenas
        self.armados = 0

    def articulos(self, historia):
        """Lee (una sola vez) hasta 3 artículos de la historia."""
        clave = historia["tema"]
        if clave not in self._articulos:
            directos = [g for g in historia["grupo"] if g["directo"]][:3]
            with ThreadPoolExecutor(max_workers=3) as ex:
                leidos = list(ex.map(leer_articulo, [g["link"] for g in directos]))
            self._articulos[clave] = [{**g, **art} for g, art in zip(directos, leidos)]
        return self._articulos[clave]

    def nota(self, historia):
        """Redacción + supervisor, una sola vez por historia (None si no se puede publicar)."""
        clave = historia["tema"]
        if clave not in self._notas:
            self._notas[clave] = preparar_nota(historia, self.articulos(historia))
        return self._notas[clave]

    def tiempo(self):
        return time.time() - self.inicio


def videos_de(articulos):
    """Videos de la historia: los incrustados en los artículos (sin repetir) y las páginas con reproductor."""
    vistos, out = set(), []
    for a in articulos:
        for red, url in a.get("videos", []):
            if url not in vistos:
                vistos.add(url)
                out.append((red, url))
    out += [(f"{a['medio']} (página)", a["link"]) for a in articulos if a.get("reproductor")]
    return out


def fotos_para_reel(r, h, usadas, guion=""):
    """De 3 a 5 fotos distintas y limpias: primero las de los artículos y, si faltan, las de otras noticias recientes
    del famoso principal y de los demás que nombra la voz (para que salga cada uno cuando lo mencionan)."""
    titular, figuras = h["grupo"][0]["titulo"], h["figuras"]
    fotos = buscar_fotos(candidatas_de_fotos(r.articulos(h)), titular, usadas, maximo=5, figuras=figuras,
                         menor=h["menor"])
    dicho = _tokens(guion)
    for i, figura in enumerate(figuras[:3]):
        suyas = sum(f["quien"] == figura for f in fotos)
        nombrada = any(w in dicho for w in _tokens(figura))
        faltan = 3 - suyas if i == 0 else (2 - suyas if nombrada else 0)
        if faltan <= 0:
            continue
        ya = {"urls": usadas["urls"] | {f["url"] for f in fotos},
              "huellas": usadas["huellas"] | {f["huella"] for f in fotos}}
        nuevas = buscar_fotos(fotos_de_la_figura(figura), titular, ya, maximo=8, figuras=figuras, menor=h["menor"])
        fotos += [f for f in nuevas if f["quien"] == figura][:faltan]
    propias = [f for f in ordenar_fotos(fotos, figuras) if f["quien"] == figuras[0]][:3] if figuras else []
    otras = [f for f in fotos if f["quien"] and f["quien"] != figuras[0]
             and any(w in dicho for w in _tokens(f["quien"]))] if figuras else []
    grupos = [f for f in fotos if not f["quien"]]
    if not propias:  # sin foto de él solo, abre una de grupo en la que sale
        return (grupos[:1] + otras[:2] + grupos[1:])[:5]
    return (propias + otras[:2] + grupos)[:5]


def hacer_reel(r, candidatas, usadas, excluir=()):
    """El próximo reel: historia por historia, de la más viral a la menos. En cada una prueba primero con el video
    real y, si no hay uno que sirva, con sus fotos, la voz y subtítulos. Devuelve (historia, nota, ruta, duración,
    datos del clip) o None."""
    for h in candidatas:
        if r.intentos >= REEL_INTENTOS or r.tiempo() > LIMITE_SEGUNDOS:
            break
        if h["tema"] in excluir or h["tema"] in r.sin_reel:
            continue
        arts = r.articulos(h)
        if not any(len(a["texto"]) >= 250 for a in arts):
            contar("no se pudo leer el artículo")
            r.sin_reel.add(h["tema"])
            continue
        r.intentos += 1
        log(f"\n→ (reel) {h['tema']}  [{r.tiempo():.0f} s]")
        r.sin_reel.add(h["tema"])  # se prueba una sola vez por ronda
        nota = r.nota(h)
        if not nota:
            continue
        # 1) video real: los que traen los artículos y, si no, lo que salga buscando
        resumen = " ".join(a["texto"][:600] for a in arts if a["texto"])[:1500]
        ruta, dur, clip = f18_clip.reel_con_video(
            videos_de(arts), nota["titulo_limpio"], resumen, nota["titulo"], nota["categoria"],
            os.path.join(SALIDA, f"reel{r.intentos}.mp4"), os.path.join(SALIDA, f"video{r.intentos}"), gemini,
            consulta=nota.get("busqueda_video", ""), nombres=h.get("figuras") or nota.get("claves", []),
            claves=nota.get("claves", []))
        if ruta:
            return h, nota, ruta, dur, clip
        # 2) fotos de la historia, voz y subtítulos
        fotos = fotos_para_reel(r, h, usadas, nota["guion"])
        abre_bien = bool(fotos) and (fotos[0]["protagonista"] or (len(fotos) > 1 and not fotos[0]["quien"]))
        if not abre_bien:
            log(f"    {len(fotos)} foto(s) buena(s), ninguna del famoso: no se hace reel de fotos")
            contar("no hubo video ni fotos claras del famoso para el reel")
            continue
        if len(fotos) < REEL_FOTOS_MIN:  # se guarda por si ninguna otra historia trae más fotos
            log(f"    solo {len(fotos)} foto(s) buena(s): queda de reserva")
            r.reserva.append((h, nota, fotos, clip))
            continue
        hecho = _armar_reel_de_fotos(r, h, nota, fotos, clip, usadas)
        if hecho:
            return hecho
    # 3) si ninguna trajo 3 fotos, la de reserva con más fotos (28/12/2026: una ronda no publicó nada y se perdieron
    # los chismes más fuertes del día por tener 1 o 2 fotos limpias)
    temas = {h["tema"] for h in candidatas}
    r.reserva.sort(key=lambda x: -len(x[2]))
    for x in list(r.reserva):
        if x[0]["tema"] in temas and x[0]["tema"] not in excluir:
            r.reserva.remove(x)
            log(f"\n→ (reel de reserva, {len(x[2])} foto(s)) {x[0]['tema']}  [{r.tiempo():.0f} s]")
            hecho = _armar_reel_de_fotos(r, *x, usadas)
            if hecho:
                return hecho
    return None


def _armar_reel_de_fotos(r, h, nota, fotos, clip, usadas):
    r.armados += 1
    try:
        ruta, dur = f18_clip.reel_de_fotos([(f["img"], f["fx"], f["fy"], f["quien"]) for f in fotos], nota,
                                           os.path.join(SALIDA, f"reel_fotos{r.armados}.mp4"),
                                           os.path.join(SALIDA, f"fotos_reel{r.armados}"))
    except Exception as e:  # noqa: BLE001
        log(f"    el reel de fotos falló ({e})")
        contar("falló armando el reel de fotos")
        return None
    for f in fotos:
        usadas["urls"].add(f["url"])
        usadas["huellas"].add(f["huella"])
    return h, nota, ruta, dur, {"motivos": clip.get("motivos", []), "huellas": [f["huella"] for f in fotos]}


def hacer_imagen(r, candidatas, usadas, excluir):
    """La noticia en imagen con la mejor historia que queda (que no haya salido ya en imagen). Devuelve
    (historia, nota, ruta, foto) o None."""
    for h in candidatas:
        if h["tema"] in excluir or h.get("ya_imagen"):
            continue
        if r.tiempo() > LIMITE_SEGUNDOS + 180:
            break
        arts = r.articulos(h)
        if not any(len(a["texto"]) >= 250 for a in arts):
            contar("no se pudo leer el artículo")
            continue
        if r._notas.get(h["tema"], True) is None:  # el supervisor ya la rechazó
            continue
        log(f"\n→ (imagen) {h['tema']}")
        fotos = buscar_fotos(candidatas_de_fotos(arts), h["grupo"][0]["titulo"], usadas, maximo=1,
                             figuras=h["figuras"], menor=h["menor"])
        if not fotos and h["figuras"]:
            fotos = buscar_fotos(fotos_de_la_figura(h["figuras"][0]), h["grupo"][0]["titulo"], usadas, maximo=1,
                                 figuras=h["figuras"], menor=h["menor"])
        if not fotos:
            log("    sin foto limpia (o solo fotos ya usadas), se salta")
            contar("sin foto limpia")
            continue
        nota = r.nota(h)
        if not nota:
            continue
        foto = fotos[0]
        ruta = os.path.join(SALIDA, "imagen.jpg")
        f18_plantilla.render_imagen(recortar_foto(foto), nota["titulo"], nota["categoria"], ruta, 0.35)
        usadas["urls"].add(foto["url"])
        usadas["huellas"].add(foto["huella"])
        return h, nota, ruta, foto
    return None


def recortar_foto(foto, aspecto=1080 / 1100):
    """Recorta la foto alrededor de la cara para la zona de la foto de la plantilla."""
    img, fx, fy = foto["img"], foto["fx"], foto["fy"]
    w, h = img.size
    if w / h > aspecto:
        nw = int(h * aspecto)
        x = min(max(int(fx * w - nw / 2), 0), w - nw)
        return img.crop((x, 0, x + nw, h))
    nh = int(w / aspecto)
    y = min(max(int(fy * h - nh * 0.4), 0), h - nh)
    return img.crop((0, y, w, y + nh))


def registrar(historial, historia, nota, formato, publicado, foto=None, huellas=None):
    historial.append({
        **publicado,
        "formato": formato,
        "fecha": ahora_utc().isoformat(timespec="seconds"),
        "tema": historia["tema"], "titulo": nota["titulo_limpio"],
        "de_rd": historia.get("de_rd", True), "viral": historia.get("viral"),
        "urls": [g["link"] for g in historia["grupo"] if g["directo"]],
        "foto": foto["url"] if foto else None, "huella": foto["huella"] if foto else None,
        **({"huellas": huellas} if huellas else {}),
    })
    guardar_historial(historial)


def ronda(cantidad=1, sin_enviar=False):
    os.makedirs(SALIDA, exist_ok=True)
    r = Ronda(time.time(), sin_enviar)
    cid = None if sin_enviar else chat_id()  # primero: si no hay chat, no se gasta nada
    historial = cargar_historial()
    # una historia que salió en reel no vuelve a salir; si salió solo en imagen, puede salir en reel
    urls_reel = {u for h in historial if es_reel(h) for u in h.get("urls", [])}
    urls_imagen = {u for h in historial if not es_reel(h) for u in h.get("urls", [])}

    MOTIVOS.clear()
    FALLIDOS.clear()
    LEIDOS.clear()
    log("Leyendo medios…")
    items = leer_medios(set())
    if not any(i["directo"] for i in items):
        raise RuntimeError("No se pudo leer ningún medio.")
    log(f"Escogiendo historias entre {len(items)} titulares…")
    candidatas = seleccionar(items, historial, cantidad)
    # lo que ya salió en reel no vuelve a salir (aunque venga con artículos nuevos junto a los viejos)
    candidatas = [h for h in candidatas if not any(g["link"] in urls_reel for g in h["grupo"])]
    for h in candidatas:  # lo que ya salió en imagen solo sirve para reel
        if any(g["link"] in urls_imagen for g in h["grupo"]):
            h["ya_imagen"] = True
    log(f"  {len(candidatas)} candidatas ({r.tiempo():.0f} s)")

    def desde(horas):
        limite = ahora_utc() - dt.timedelta(hours=horas)
        return [h for h in historial if dt.datetime.fromisoformat(h["fecha"]) > limite]
    # fotos ya usadas: las de las imágenes no se repiten en 4 días; las de los reels, en 36 horas
    usadas = {"urls": {h["foto"] for h in desde(96) if h.get("foto")},
              "huellas": {h["huella"] for h in desde(96) if h.get("huella")}
              | {x for h in desde(36) for x in h.get("huellas", [])}}
    hechas = []

    # 1. Reels: hasta 2 por ronda, de la historia más viral a la menos
    hoy = len(ultimas_24h(historial, reels=True))
    cupo = 0 if apagado("REELS") else min(REELS_POR_RONDA, REELS_MAX_DIA - hoy)
    if cupo <= 0 and not apagado("REELS"):
        log(f"\nYa salieron {hoy} reels en 24 horas (el tope es {REELS_MAX_DIA}).")
    for _ in range(max(0, cupo)):
        reel = hacer_reel(r, candidatas, usadas, {t for _, t in hechas})
        if not reel:
            break
        h, nota, ruta, dur, clip = reel
        # para que el próximo reel de la ronda sea de otra cosa, lo del mismo lío pasa al final
        candidatas.sort(key=lambda x: mismo_lio(x, h))
        if not apagado("SIGUENOS"):
            ruta, extra = f18_clip.agregar_siguenos(ruta)
            dur += extra
        with open(os.path.splitext(ruta)[0] + ".txt", "w", encoding="utf-8") as f:
            f.write(nota["titulo"] + "\n\n" + nota["pie"] + "\n\nSUPERVISOR: " + nota.get("supervisor", "")
                    + "\n\nGUION:\n" + nota["guion"] + "\n"
                    + json.dumps({k: v for k, v in clip.items() if k not in ("razones", "huellas")},
                                 ensure_ascii=False) + "\n")
        log(f"    ✔ reel: {nota['titulo_limpio']} ({dur:.0f} s, {r.tiempo():.0f} s)")
        hechas.append(("reel", h["tema"]))
        if not sin_enviar:
            m = enviar_reel(cid, nota, ruta, dur, clip)
            publicado = {}
            if meta_activo():
                log("    publicando el reel en Instagram y Facebook…")
                lineas, publicado = publicar_reel(ruta, nota["pie"], historial)
                responder(cid, m["message_id"], "\n".join(lineas))
            registrar(historial, h, nota, "reel", publicado, huellas=clip.get("huellas"))
    if not hechas:
        log("\nEsta ronda no hubo reel.")

    # 2. Imagen (otra historia), solo si los reels van ganando de sobra
    reels = len(ultimas_24h(historial, reels=True)) + (len(hechas) if sin_enviar else 0)
    imagenes = len(ultimas_24h(historial, reels=False))
    if (imagenes + 1) * REELS_POR_IMAGEN > reels:
        log(f"\nSin imagen en esta ronda: van {reels} reels y {imagenes} imágenes en 24 horas y los reels mandan.")
    elif not apagado("IMAGENES"):
        img = hacer_imagen(r, candidatas, usadas, {t for _, t in hechas})
        if img:
            h, nota, ruta, foto = img
            with open(os.path.join(SALIDA, "imagen.txt"), "w", encoding="utf-8") as f:
                f.write(nota["titulo"] + "\n\n" + nota["pie"] + "\n\nSUPERVISOR: " + nota.get("supervisor", "") + "\n")
            log(f"    ✔ imagen: {nota['titulo_limpio']} ({r.tiempo():.0f} s)")
            hechas.append(("imagen", h["tema"]))
            if not sin_enviar:
                m = enviar_imagen(cid, nota, ruta)
                publicado = {}
                if meta_activo():
                    log("    publicando la imagen en Instagram y Facebook…")
                    lineas, publicado = publicar_imagen(ruta, nota["pie"])
                    responder(cid, m["message_id"], "\n".join(lineas))
                registrar(historial, h, nota, "imagen", publicado, foto)

    if not hechas and not sin_enviar:
        directos = sum(1 for i in items if i["directo"])
        detalle = "\n".join(f"• {k}: {v}" for k, v in sorted(MOTIVOS.items(), key=lambda x: -x[1]))
        caidos = [m for m in dict.fromkeys(FALLIDOS) if m not in LEIDOS]
        caidos = f" No respondieron {len(caidos)} medios: {', '.join(caidos)}." if caidos else ""
        tg("sendMessage", data={"chat_id": cid, "text":
            f"{MARCA} · ronda de las {ahora_rd().strftime('%I:%M %p')}: esta vez no salió nada. "
            "Pruebo otra vez en la próxima ronda.\n\n"
            f"Leí {directos} titulares.{caidos}"
            + (f"\n\nHistorias descartadas y por qué:\n{detalle}" if detalle else
               "\n\nEntre esos titulares no había chisme nuevo que no se haya publicado ya.")})
    if MOTIVOS:
        log("\nDescartadas: " + "; ".join(f"{v} porque {k}" for k, v in MOTIVOS.items()))
    log(f"\nListo: {', '.join(f for f, _ in hechas) or 'nada'} en {r.tiempo():.0f} s.")
    return hechas


def main():
    p = argparse.ArgumentParser(description="Ronda de Coordenada 18 Farándula")
    p.add_argument("--cantidad", type=int, default=int(os.getenv("CANTIDAD", "1") or 1),
                   help="historias de reserva que se piden de más")
    p.add_argument("--sin-enviar", action="store_true", help="prueba: guarda en salida/ y no manda nada")
    a = p.parse_args()
    try:
        ronda(a.cantidad, a.sin_enviar)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        # Google saturado (no es una falla del bot): la ronda se salta sin marcar error, la próxima sigue normal
        saturado = isinstance(e, ErrorGemini) and any(f"HTTP {c}" in str(e) for c in (429, 500, 502, 503, 504))
        if not a.sin_enviar and os.getenv("TELEGRAM_TOKEN"):
            try:
                tg("sendMessage", data={"chat_id": chat_id(), "text": (
                    "⏸️ Gemini (Google) está saturado: esta ronda se saltó. El bot sigue solo en la próxima."
                    if saturado else f"⚠️ El bot de {MARCA} tuvo un error en esta ronda: {str(e)[:300]}")})
            except Exception:  # noqa: BLE001
                pass
        sys.exit(0 if saturado else 1)


if __name__ == "__main__":
    main()
