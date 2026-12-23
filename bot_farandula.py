#!/usr/bin/env python3
"""Bot de Coordenada 18 Farándula.

Igual que Coordenada 18, pero de farándula: publica noticias en IMAGEN y REELS con VIDEO real, en la
plantilla de Coordenada 18 con los colores de Farándula (f18_plantilla.py). Ya no hace carruseles.

Cada ronda:
  1. Lee las secciones de farándula de medios dominicanos e internacionales (RSS) y escoge con Gemini las
     historias que más van a dar de qué hablar en RD (las reglas del experto en farándula dominicana están
     abajo, en OLFATO), confirmadas en al menos 2 medios y sin repetir.
  2. REEL: prueba primero las historias que traen video (el famoso hablando, el momento mismo). f18_clip.py
     baja el video, Gemini lo ve y lo escucha, descarta material con dueño, menores, desnudos o sangre,
     escoge el pedazo más fuerte y lo monta en la plantilla con su audio original. Si los artículos no traen
     video, lo busca en TikTok, Facebook, la cuenta del famoso y YouTube (como Coordenada 18). Si ninguno sirve,
     hace el reel con varias fotos distintas de la historia, la voz de Ramona y subtítulos.
  3. IMAGEN: una ronda sí y otra no (o cuando no se pudo hacer reel), otra historia con su mejor foto
     limpia en la plantilla. Así la mayoría de lo que se publica son reels.
  4. Antes de publicar, el SUPERVISOR (otra pasada de Gemini) revisa el título, el texto y el guion contra
     los artículos, dato por dato, y contra las reglas legales y de estilo; corrige lo que haga falta y, si
     algo no se puede sostener con las fuentes, la historia no sale.
  5. Publica la imagen y el reel en Instagram y en la página de Facebook y te avisa en Telegram con todo y
     los enlaces (o el motivo si algo falla).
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
  IMAGEN_CADA       (opcional; 2 = imagen una ronda sí y otra no; 1 = en todas)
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
# Si alguno falla, se sigue con los demás (el registro de cada ronda dice cuáles respondieron).
FUENTES = [
    # Secciones de farándula y entretenimiento
    ("Diario Libre", ["https://www.diariolibre.com/rss/revista.xml",
                      "https://www.diariolibre.com/rss/revista/farandula.xml"]),
    ("Listín Diario", ["https://listindiario.com/rss/entretenimiento",
                       "https://listindiario.com/rss/la-vida"]),
    ("CDN", ["https://cdn.com.do/temas/espectaculos/feed/",
             "https://cdn.com.do/category/entretenimiento/feed/"]),
    ("El Caribe", ["https://www.elcaribe.com.do/seccion/entretenimiento/feed/"]),
    ("Hoy", ["https://hoy.com.do/category/entretenimiento/feed/",
             "https://hoy.com.do/category/alegria/feed/"]),
    ("El Nuevo Diario", ["https://elnuevodiario.com.do/category/farandula/feed/",
                         "https://elnuevodiario.com.do/category/entretenimiento/feed/"]),
    ("El Día", ["https://eldia.com.do/category/entretenimiento/feed/"]),
    ("N Digital", ["https://n.com.do/category/entretenimiento/feed/"]),
    ("Infobae", ["https://www.infobae.com/arc/outboundfeeds/rss/category/teleshow/",
                 "https://www.infobae.com/arc/outboundfeeds/rss/category/entretenimiento/"]),
    ("TMZ", ["https://www.tmz.com/rss.xml"]),
    # Portadas generales (también traen farándula; Gemini escoge solo esa)
    ("Diario Libre", ["https://www.diariolibre.com/rss/portada.xml"]),
    ("Listín Diario", ["https://listindiario.com/rss/portada"]),
    ("El Nuevo Diario", ["https://elnuevodiario.com.do/feed/"]),
    ("Hoy", ["https://hoy.com.do/feed/"]),
    ("El Día", ["https://eldia.com.do/feed/"]),
    ("N Digital", ["https://n.com.do/feed/"]),
    ("El Nacional", ["https://elnacional.com.do/feed/"]),
    ("Noticias SIN", ["https://noticiassin.com/feed/"]),
    ("CDN", ["https://cdn.com.do/feed/"]),
]
# Google Noticias solo sirve para confirmar que otros medios también tienen la historia.
GOOGLE_NEWS = [
    "https://news.google.com/rss/headlines/section/topic/ENTERTAINMENT?hl=es-419&gl=DO&ceid=DO:es-419",
    "https://news.google.com/rss/search?q=far%C3%A1ndula+dominicana+when:2d&hl=es-419&gl=DO&ceid=DO:es-419",
    "https://news.google.com/rss/search?q=famosos+when:1d&hl=es-419&gl=US&ceid=US:es-419",
]

MODELOS_FLASH = ["gemini-flash-latest", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
MODELOS_LITE = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-latest", "gemini-3.6-flash"]

POR_MEDIO = 30
HORAS_VENTANA = 20       # historias de las últimas X horas (si el medio trae hora)
DIAS_HISTORIAL = 10
LIMITE_SEGUNDOS = 13 * 60  # después de esto no empieza otra cosa (GitHub corta a los 25 min)
TIEMPO_REEL = 7 * 60       # tiempo máximo buscando video para el reel de la ronda
REEL_INTENTOS = 3          # historias con video que se prueban por ronda
REEL_FOTOS_MIN = 3         # fotos distintas mínimas para el reel de fotos
# La mayoría de las publicaciones son reels: cada ronda hace un reel, y la imagen sale una ronda sí y otra no
# (en las horas pares) o cuando la ronda no pudo hacer reel. IMAGEN_CADA=1 hace imagen en todas las rondas.
IMAGEN_CADA = max(1, int(os.getenv("IMAGEN_CADA", "") or 2))
MARCA = "Coordenada 18 Farándula"

MOTIVOS = {}     # por qué se descartó cada historia en esta ronda (para el aviso de Telegram)
FALLIDOS = []    # medios que no respondieron en esta ronda
LEIDOS = set()   # medios que sí respondieron


def contar(motivo):
    MOTIVOS[motivo] = MOTIVOS.get(motivo, 0) + 1

ETIQUETA = "#Coordenada18Farandula"
CIERRE = "Sigue a Coordenada 18 Farándula."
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
        for modelo in _modelos(rapido):
            if modelo in descartados:
                continue
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
            try:
                r = requests.post(url, json=cuerpo, timeout=(10, 180 if media else 90),
                                  headers={"x-goog-api-key": clave, "Content-Type": "application/json"})
            except requests.RequestException as e:
                ultimo = f"{modelo}: {e}"
                log("  Gemini:", ultimo[:200])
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


def _bajar(url):
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "es"}, timeout=(8, 15))
        r.raise_for_status()
        return r.content
    except Exception as e:  # noqa: BLE001
        return e


def leer_medios(urls_publicadas):
    ahora = ahora_utc()
    todas = list(dict.fromkeys([u for _, us in FUENTES for u in us] + GOOGLE_NEWS))
    with ThreadPoolExecutor(max_workers=16) as ex:
        bajados = dict(zip(todas, ex.map(_bajar, todas)))
    items, vistos = [], set()
    for medio, urls in FUENTES:
        entradas, fallo = None, ""
        for u in urls:
            c = bajados[u]
            if isinstance(c, Exception):
                fallo = str(c)[:100]
                continue
            ent = feedparser.parse(c).entries
            if ent:
                entradas = ent[:POR_MEDIO]
                break
            fallo = "sin titulares"
        if not entradas:
            log(f"  {medio} ({urls[0].split('/')[2]}): no se pudo leer ({fallo})")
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
        log(f"  {medio} ({urls[0].split('/')[2]}): {n} titulares")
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
Escoge lo que la gente en RD va a comentar, compartir y discutir hoy, no lo que es "importante".
Prioridad de figuras: urbanos dominicanos (dembow, trap, rap), comunicadores, presentadores e influencers
dominicanos, peloteros dominicanos en su vida personal, y estrellas latinas que le importan a RD (urbano
latino, bachata, telenovelas, realities). Lo internacional solo si es muy sonado. Más o menos 2 de cada 3
historias deben ser de figuras dominicanas.
Señales de que se va a hacer viral:
- La figura habla en video: rompe el silencio, responde a otro famoso, aclara, se defiende o confiesa algo.
- Contradice lo que dijo antes, o hay un choque público entre dos figuras (tiraera, indirectas, pleito).
- Pareja: romance o ruptura que la persona confirmó, boda, compromiso, embarazo anunciado por ella misma.
- Dinero y lujo: lo que gana, lo que compró, una deuda, un regalo caro.
- Un problema legal confirmado por una autoridad (arresto, demanda, juicio), siempre con presunción de inocencia.
- Un momento en un concierto o en un programa que todo el mundo está comentando.
- Varios medios lo cubren el mismo día; o es de lo que la gente está buscando en Google en RD ahora.
Descarta siempre:
- Historias centradas en menores de edad (incluidos los hijos de los famosos).
- Salud o enfermedades que la persona no haya contado ella misma; embarazos no confirmados por la persona.
- Rumores que nadie confirma; notas de prensa promocionales (un lanzamiento sin nada más, una gira anunciada).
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
    "Farándula, una cuenta dominicana de Instagram y Facebook que publica noticias de farándula en imagen y en "
    "reels con video, con la plantilla de noticiero de Coordenada 18. Escoges las historias más comentadas y "
    "compartibles del momento, siempre que estén confirmadas.\n\n" + OLFATO
)


def es_reel(h):
    """¿Esa publicación del historial salió como reel? (los carruseles viejos con reel también cuentan)"""
    return h.get("formato") == "reel" or bool(h.get("ig_reel") or h.get("fb_reel"))


def seleccionar(items, historial, cantidad):
    recientes = [h for h in historial
                 if dt.datetime.fromisoformat(h["fecha"]) > ahora_utc() - dt.timedelta(hours=72)]
    lineas = []
    for i, it in enumerate(items):
        hora = it["fecha"].astimezone(RD).strftime("%d/%m %I:%M %p") if it["fecha"] else "?"
        lineas.append(f"{i} | {it['medio']} | {hora} | {it['titulo']}")
    ya = "\n".join(f"- {h['tema']} ({'salió en reel' if es_reel(h) else 'salió solo en imagen'})"
                   for h in recientes) or "(ninguna)"
    tend = tendencias_rd()
    prompt = (
        f"Hora actual en RD: {ahora_rd().strftime('%d/%m/%Y %I:%M %p')}.\n\n"
        "Titulares recientes (id | medio | hora RD | titular):\n" + "\n".join(lineas) + "\n\n"
        "Historias ya publicadas en los últimos 3 días:\n" + ya + "\n"
        "Las que salieron en reel no se repiten. Las que salieron solo en imagen pueden volver a salir, pero "
        "solo si traen video (márcalas con \"ya_salio_en_imagen\": true).\n\n"
        + (f"Lo que la gente está buscando en Google en RD ahora mismo: {', '.join(tend)}.\n\n" if tend else "")
        + f"Escoge hasta {cantidad + 8} historias de FARÁNDULA, ordenadas de la más viral a la menos. Reglas:\n"
        "- Solo farándula y entretenimiento: artistas, cantantes, actores, presentadores, influencers, realities, "
        "premios, conciertos, romances o rupturas confirmados, declaraciones polémicas, peleas públicas entre "
        "famosos y la vida pública de deportistas famosos.\n"
        "- Cada historia tiene que aparecer en al menos 2 medios distintos (agrupa los titulares que hablan del "
        "mismo hecho y pon todos sus ids). Los rumores que nadie confirma no sirven.\n"
        "- Sigue el olfato del experto (en tus instrucciones) para ordenar y para descartar.\n\n"
        + SECCIONES_TXT + "\n\n"
        'Responde solo con JSON: {"historias": [{"tema": "resumen corto del hecho", "ids": [ids], '
        '"categoria": "FAMOSOS RD", "INTERNACIONAL", "POLÉMICA" o "LUTO", '
        '"figuras": ["nombre artístico de cada famoso de la historia"], '
        '"habla_el_famoso": true si la historia gira en torno a algo que el famoso dijo en un video, una '
        'entrevista o un en vivo, '
        '"ya_salio_en_imagen": true/false, '
        '"viral": número de 1 a 10 (cuánto se va a comentar en RD)}]}'
    )
    datos = gemini(prompt, sistema=SISTEMA_EDITOR, temperatura=0.3)
    lista = datos if isinstance(datos, list) else datos.get("historias", []) if isinstance(datos, dict) else []
    temas_reel = {h["tema"] for h in recientes if es_reel(h)}
    elegidas = []
    for n in lista:
        if not isinstance(n, dict) or n.get("tema") in temas_reel:
            continue
        ids = list(dict.fromkeys(i for i in n.get("ids", []) if isinstance(i, int) and 0 <= i < len(items)))
        grupo = [items[i] for i in ids]
        medios = {g["medio"].lower() for g in grupo}
        directos = [g for g in grupo if g["directo"]]
        if len(medios) < 2 or not directos:
            contar("solo salió en 1 medio")
            continue
        elegidas.append({"tema": n.get("tema", directos[0]["titulo"]), "grupo": grupo,
                         "categoria": seccion(n.get("categoria")),
                         "figuras": [str(f) for f in n.get("figuras", []) if f][:4],
                         "habla": bool(n.get("habla_el_famoso")),
                         "ya_imagen": bool(n.get("ya_salio_en_imagen")),
                         "triste": seccion(n.get("categoria")) == "LUTO"})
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


def revisar_foto(img, titular):
    """Pide a Gemini que revise la foto. Devuelve (apta, foco_x, foco_y, motivo, muestra_al_protagonista)."""
    vista = img.copy()
    vista.thumbnail((1024, 1024))
    buf = io.BytesIO()
    vista.save(buf, "JPEG", quality=85)
    prompt = (
        f'Esta foto se usaría en una noticia de farándula con el titular: "{titular}".\n'
        "Analízala y responde solo con JSON:\n"
        '{"relacionada": true/false (¿muestra a la persona o el hecho de la historia?),\n'
        '"logo_o_marca_de_agua": true/false (¿tiene encima el logo, la marca de agua o el nombre de un '
        'medio, canal, agencia de fotos o fotógrafo?),\n'
        '"texto_encima": true/false (¿tiene títulos, franjas o texto agregado encima, como una portada, '
        'un afiche o un arte de redes? No cuentes letreros reales de la escena),\n'
        '"es_arte_o_montaje": true/false (¿es un collage, un arte gráfico, una captura de pantalla de '
        'redes o un montaje en vez de una foto?),\n'
        '"menor_identificable": true/false (¿se ve la cara de un niño o adolescente?),\n'
        '"desnudo_o_sugerente": true/false,\n'
        '"contenido_grafico": true/false (sangre, heridas o cadáveres),\n'
        '"muestra_al_protagonista": true/false (¿sale el famoso principal del titular? false si solo salen '
        'público, fanáticos u otras personas, o si no se puede saber quién es),\n'
        '"cara": [ymin, xmin, ymax, xmax] (recuadro de la CARA del famoso principal; si no sale una persona, '
        'del sujeto principal. Enteros de 0 a 1000 sobre el tamaño de la foto)}'
    )
    d = como_objeto(gemini(prompt, imagen_jpg=buf.getvalue(), temperatura=0.0, rapido=True))
    problemas = [k for k in ("logo_o_marca_de_agua", "texto_encima", "es_arte_o_montaje",
                             "menor_identificable", "desnudo_o_sugerente", "contenido_grafico") if d.get(k)]
    if not d.get("relacionada", True):
        problemas.append("no_relacionada")
    fx, fy = _centro_de_cara(d)
    return not problemas, fx, fy, ",".join(problemas), bool(d.get("muestra_al_protagonista", True))


def huella(img):
    """Huella de 64 bits para reconocer la misma foto aunque venga con otro enlace o tamaño."""
    g = img.convert("L").resize((9, 8), Image.LANCZOS)
    px = list(g.getdata())
    bits = "".join("1" if px[f * 9 + c] > px[f * 9 + c + 1] else "0" for f in range(8) for c in range(8))
    return f"{int(bits, 2):016x}"


def misma_foto(h1, h2):
    return bin(int(h1, 16) ^ int(h2, 16)).count("1") <= 8


def candidatas_de_fotos(articulos):
    """(url, medio, artículo) de todas las fotos de la historia: la principal de cada artículo, las del
    RSS y las del cuerpo."""
    fotos = [(a["imagen"], a["medio"], a["link"]) for a in articulos if a.get("imagen")]
    fotos += [(u, a["medio"], a["link"]) for a in articulos for u in a.get("imagenes", [])]
    fotos += [(u, a["medio"], a["link"]) for a in articulos for u in a.get("imagenes_cuerpo", [])]
    return fotos


def buscar_fotos(candidatas, titular, usadas, maximo=1, revisar_max=6):
    """Fotos limpias y distintas de la historia, la primera con el famoso si se puede.
    Devuelve una lista de {img, fx, fy, url, huella, medio, protagonista} (puede venir vacía)."""
    out, vistas, revisadas, huellas = [], set(), 0, []
    for url, medio, referer in candidatas:
        if len(out) >= maximo or revisadas >= revisar_max:
            break
        if not url or url in vistas:
            continue
        vistas.add(url)
        if url in usadas["urls"]:
            log(f"    foto descartada ({medio}): ya se usó")
            continue
        img = descargar_imagen(url, referer)
        if img is None or img.height < 450 or img.width < 450:
            continue
        h = huella(img)
        if any(misma_foto(h, u) for u in list(usadas["huellas"]) + huellas):
            continue
        revisadas += 1
        try:
            apta, fx, fy, motivo, prot = revisar_foto(img, titular)
        except ErrorGemini:
            continue
        if not apta:
            log(f"    foto descartada ({medio}): {motivo}")
            continue
        huellas.append(h)
        out.append({"img": img, "fx": fx, "fy": fy, "url": url, "huella": h, "medio": medio, "protagonista": prot})
    # que empiece con una foto del famoso
    out.sort(key=lambda f: not f["protagonista"])
    return out


# ----------------------------------------------------------------------------- redacción

REGLAS_LEGALES = """Lo que nunca se hace (reglas legales y éticas de República Dominicana):
- No inventes nada: usa solo hechos que estén en las fuentes. Ni cifras, ni frases, ni detalles nuevos.
- Atribuye: "según contó", "reveló en sus redes", "según reportes de prensa". No menciones a otros medios por su nombre.
- Un rumor solo se cuenta como rumor y atribuido, nunca como hecho. No afirmes romances, rupturas, embarazos,
  enfermedades ni problemas legales que la persona o una fuente oficial no hayan confirmado.
- Presunción de inocencia: si hay un tema legal, "presunto", "acusado de", "según el Ministerio Público".
  Una acusación siempre va atribuida ("según la denuncia", "denuncia que").
- Nunca nombres ni describas a menores de edad (tampoco a los hijos de los famosos).
- Nada de datos privados: direcciones, teléfonos, placas.
- No especules sobre la orientación sexual, la salud o la vida íntima de nadie.
- Nada de burlas por el físico, la edad, la raza, la orientación sexual, la religión o la clase social.
- Nunca "EXCLUSIVA", "ÚLTIMO MINUTO" ni "acaba de pasar" si el hecho no es de hoy; nunca "impactante",
  "no creerás", "mira lo que pasó" ni ganchos vacíos."""

SISTEMA_REDACCION = """Eres el equipo de redacción de Coordenada 18 Farándula, una cuenta dominicana de farándula en Instagram y Facebook que publica noticias en imagen y reels con la plantilla de noticiero de Coordenada 18. Escribes como el experto en farándula dominicana y noticia viral: lo que la gente en RD quiere comentar y mandarle a sus amigos, sin inventar.

""" + REGLAS_LEGALES + """

Título (va en la banda de la plantilla, en mayúsculas):
- De 8 a 14 palabras. Empieza con el nombre artístico del famoso principal.
- Dice quién y qué pasó; el gancho es la acción: "habla claro", "responde", "confirma", "rompe el silencio",
  "reacciona", "revela", "se defiende", "aclara"… solo si las fuentes lo sostienen.
- Encierra entre <a> y </a> solo de 2 a 3 palabras: la acción o el dato más fuerte. Eso sale en amarillo; el
  resto en blanco. No uses otras etiquetas.
- Si es una muerte (LUTO): tono respetuoso, sin gancho ni chiste ("Muere…", "Fallece…", "Despiden a…").
Buenos: "Natti Natasha <a>habla claro</a> sobre los rumores de su nueva relación" ·
"El Alfa <a>responde</a> a las críticas por su último concierto" ·
"Karol G <a>revela</a> por qué canceló su presentación".
Malos: "¡IMPACTANTE! Mira lo que pasó" (no dice quién ni qué) · "Fulano es un estafador" (difamación) ·
"Fulana estaría embarazada otra vez" (rumor sin fuente).

Texto de la publicación ("pie"):
- Primera línea: el hecho completo en una frase (quién, qué, cuándo), con gancho.
- Después 2 o 3 frases de contexto (qué pasó antes, qué dijo cada quien), solo con lo que dicen las fuentes.
- Tono dominicano natural ("se armó", "dejó a todos con la boca abierta"), sin vulgaridades. Respetuoso si es triste.
- Termina con una pregunta que divida opiniones ("¿Tiene razón o se pasó?"); en LUTO, sin pregunta.
- De 1 a 3 emojis. Máximo 600 caracteres. Sin hashtags dentro del texto.
- "pregunta": esa misma pregunta, aparte (vacía en LUTO).
Hashtags: 3 o 4, sin tildes ni espacios: #FarandulaDominicana (o #FarandulaInternacional), el nombre del
famoso y el tema. No incluyas #Coordenada18Farandula; ese se agrega solo.

Guion ("guion"): lo que dice la voz si el reel se hace con fotos (cuando no hay video). De 40 a 60 palabras:
0 a 3 segundos, el gancho con el nombre y el hecho; después qué pasó, el antecedente y cómo está ahora; al
final la pregunta. Frases cortas y con energía. Sin emojis ni símbolos; las cifras como se dicen en voz alta.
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
2. El título: de 8 a 14 palabras, empieza con el nombre del famoso, dice quién y qué pasó, y entre <a> y </a> van solo de 2 a 3 palabras (la acción o el dato más fuerte). ¿Es engañoso o exagera lo que dicen las fuentes?
3. La sección (FAMOSOS RD, INTERNACIONAL, POLÉMICA o LUTO) es la correcta.
4. El texto: la primera línea dice el hecho completo; el resto es contexto; tono dominicano sin vulgaridad; termina con la pregunta (salvo en LUTO); no nombra a otros medios.
5. El guion: de 40 a 60 palabras, mismas reglas, sin emojis ni símbolos.
6. Ortografía y tildes.

Si todo está bien: "veredicto": "aprobado". Si hay algo que se puede arreglar con lo que dicen las fuentes: arréglalo tú y "veredicto": "corregido", con la versión completa corregida en "nota". Si el corazón de la historia no lo sostienen las fuentes, o es un rumor, o toca a menores, o no se puede publicar sin riesgo legal: "veredicto": "rechazado".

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
    if not resaltado or not (1 <= len(" ".join(resaltado).split()) <= 4):
        limpio = _limpio(t)
        p = limpio.split()
        k = 2 if len(p) > 4 else 0  # se salta el nombre (las primeras 2 palabras)
        t = " ".join(p[:k] + ["<a>" + " ".join(p[k:k + 2]) + "</a>"] + p[k + 2:])
    return t


def normalizar(d, historia):
    """Convierte lo que devolvió Gemini en la nota final (con los límites y formatos del bot)."""
    titulo = _titulo(d.get("titulo"))
    if len(_limpio(titulo).split()) < 4:
        raise ErrorGemini("salió sin un título que sirva")
    categoria = seccion(d.get("categoria") or historia["categoria"])
    pregunta = "" if categoria == "LUTO" else (_limpio(d.get("pregunta"), 120) or "¿Y tú qué opinas?")
    etiquetas = [ETIQUETA]
    for h in d.get("hashtags", []) if isinstance(d.get("hashtags"), list) else []:
        h = "#" + re.sub(r"[^0-9A-Za-z]", "", sin_tildes(str(h)))
        if len(h) > 2 and h.lower() not in {e.lower() for e in etiquetas}:
            etiquetas.append(h)
    etiquetas = etiquetas[:5]  # Instagram permite 5
    pie = re.sub(r"#\w+", "", str(d.get("pie", ""))).strip()
    pie = re.sub(r"\n{3,}", "\n\n", pie)
    if pregunta and pregunta.lower()[:20] not in pie.lower():
        pie = f"{pie}\n\n{pregunta}"
    guion = limpiar_voz(" ".join(d["guion"]) if isinstance(d.get("guion"), list) else str(d.get("guion") or ""))
    if len(guion.split()) < 25:  # sin guion útil: se arma con el texto
        guion = limpiar_voz(_limpio(pie))
    palabras = guion.split()
    if len(palabras) > 75:
        guion = " ".join(palabras[:75]).rstrip(",;") + "."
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
              f"Famosos de la historia: {', '.join(historia.get('figuras') or []) or '(ver fuentes)'}.\n\n"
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


def hacer_reel(r, candidatas, usadas):
    """Primero las historias con video real; si ninguna sirve, el reel de fotos. Devuelve (historia, nota,
    ruta, duración, datos del clip) o None."""
    con_video, sin_video = [], []
    for h in candidatas[:REEL_INTENTOS + 4]:
        arts = r.articulos(h)
        if not any(len(a["texto"]) >= 250 for a in arts):
            continue
        (con_video if videos_de(arts) else sin_video).append(h)
    # las que traen video primero; después, las más virales sin video, buscando el video en TikTok y Facebook
    # (como Coordenada 18: si los artículos no traen video, se busca en TikTok, Facebook, la cuenta del famoso y YouTube)
    orden = [(h, False) for h in con_video] + [(h, True) for h in sin_video[:3]]
    log(f"\nReel: {len(con_video)} historia(s) traen video en los artículos")
    intentos = 0
    for h, _ in orden:
        if intentos >= REEL_INTENTOS or r.tiempo() > TIEMPO_REEL:
            break
        intentos += 1
        log(f"\n→ (reel) {h['tema']}")
        arts = r.articulos(h)
        nota = r.nota(h)
        if not nota:
            continue
        resumen = " ".join(a["texto"][:600] for a in arts if a["texto"])[:1500]
        carpeta = os.path.join(SALIDA, f"video{intentos}")
        ruta, dur, clip = f18_clip.reel_con_video(
            videos_de(arts), nota["titulo_limpio"], resumen, nota["titulo"], nota["categoria"],
            os.path.join(SALIDA, "reel.mp4"), carpeta, gemini,
            consulta=nota.get("busqueda_video", ""),  # si los del artículo no sirven, busca en TikTok y Facebook
            nombres=h.get("figuras") or nota.get("claves", []), claves=nota.get("claves", []))
        if ruta:
            return h, nota, ruta, dur, clip
        contar("ningún video de la historia sirvió para el reel")
    # Sin video real: reel con varias fotos distintas de la historia (por lo menos 3, una del famoso)
    for h in (sin_video + con_video)[:3]:
        if r.tiempo() > LIMITE_SEGUNDOS:
            break
        if r._notas.get(h["tema"], True) is None:  # el supervisor ya la rechazó
            continue
        arts = r.articulos(h)
        log(f"\n→ (reel de fotos) {h['tema']}")
        fotos = buscar_fotos(candidatas_de_fotos(arts), h["grupo"][0]["titulo"], usadas,
                             maximo=REEL_FOTOS_MIN + 2, revisar_max=REEL_FOTOS_MIN + 6)
        if len(fotos) < REEL_FOTOS_MIN or not fotos[0]["protagonista"]:
            log(f"    solo {len(fotos)} foto(s) buena(s) o ninguna del famoso: no se hace reel de fotos")
            contar("no hubo suficientes fotos distintas para el reel")
            continue
        nota = r.nota(h)
        if not nota:
            continue
        try:
            ruta, dur = f18_clip.reel_de_fotos([(f["img"], f["fx"], f["fy"]) for f in fotos], nota,
                                               os.path.join(SALIDA, "reel.mp4"), os.path.join(SALIDA, "fotos_reel"))
        except Exception as e:  # noqa: BLE001
            log(f"    el reel de fotos falló ({e})")
            continue
        for f in fotos:
            usadas["urls"].add(f["url"])
            usadas["huellas"].add(f["huella"])
        return h, nota, ruta, dur, {"motivos": ["ninguna historia de la ronda trajo un video que sirva"]}
    return None


def hacer_imagen(r, candidatas, usadas, excluir):
    """La noticia en imagen con la mejor historia que queda (que no haya salido ya en imagen). Devuelve
    (historia, nota, ruta, foto) o None."""
    for h in candidatas:
        if h["tema"] in excluir or h.get("ya_imagen"):
            continue
        if r.tiempo() > LIMITE_SEGUNDOS:
            break
        arts = r.articulos(h)
        if not any(len(a["texto"]) >= 250 for a in arts):
            contar("no se pudo leer el artículo")
            continue
        if r._notas.get(h["tema"], True) is None:  # el supervisor ya la rechazó
            continue
        log(f"\n→ (imagen) {h['tema']}")
        fotos = buscar_fotos(candidatas_de_fotos(arts), h["grupo"][0]["titulo"], usadas, maximo=1)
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


def registrar(historial, historia, nota, formato, publicado, foto=None):
    historial.append({
        **publicado,
        "formato": formato,
        "fecha": ahora_utc().isoformat(timespec="seconds"),
        "tema": historia["tema"], "titulo": nota["titulo_limpio"],
        "urls": [g["link"] for g in historia["grupo"] if g["directo"]],
        "foto": foto["url"] if foto else None, "huella": foto["huella"] if foto else None,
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

    hace4 = ahora_utc() - dt.timedelta(days=4)
    recientes = [h for h in historial if dt.datetime.fromisoformat(h["fecha"]) > hace4]
    usadas = {"urls": {h["foto"] for h in recientes if h.get("foto")},
              "huellas": {h["huella"] for h in recientes if h.get("huella")}}
    hechas = []

    # 1. Reel
    if not apagado("REELS"):
        reel = hacer_reel(r, candidatas, usadas)
        if reel:
            h, nota, ruta, dur, clip = reel
            if not apagado("SIGUENOS"):
                ruta, extra = f18_clip.agregar_siguenos(ruta)
                dur += extra
            with open(os.path.join(SALIDA, "reel.txt"), "w", encoding="utf-8") as f:
                f.write(nota["titulo_limpio"] + "\n\n" + nota["pie"] + "\n\nSUPERVISOR: " + nota.get("supervisor", "")
                        + "\n\nGUION:\n" + nota["guion"] + "\n" + json.dumps({k: v for k, v in clip.items()
                                                                               if k != "razones"}, ensure_ascii=False) + "\n")
            log(f"    ✔ reel: {nota['titulo_limpio']} ({dur:.0f} s, {r.tiempo():.0f} s)")
            hechas.append(("reel", h["tema"]))
            if not sin_enviar:
                m = enviar_reel(cid, nota, ruta, dur, clip)
                publicado = {}
                if meta_activo():
                    log("    publicando el reel en Instagram y Facebook…")
                    lineas, publicado = publicar_reel(ruta, nota["pie"], historial)
                    responder(cid, m["message_id"], "\n".join(lineas))
                registrar(historial, h, nota, "reel", publicado)
        else:
            log("\nEsta ronda no hubo reel.")

    # 2. Imagen (otra historia): una ronda sí y otra no, o siempre que no hubo reel
    toca_imagen = not hechas or ahora_rd().hour % IMAGEN_CADA == 0
    if not toca_imagen:
        log("\nEsta ronda no lleva imagen (la mayoría de las publicaciones son reels).")
    if toca_imagen and not apagado("IMAGENES"):
        img = hacer_imagen(r, candidatas, usadas, {t for _, t in hechas})
        if img:
            h, nota, ruta, foto = img
            with open(os.path.join(SALIDA, "imagen.txt"), "w", encoding="utf-8") as f:
                f.write(nota["titulo_limpio"] + "\n\n" + nota["pie"] + "\n\nSUPERVISOR: " + nota.get("supervisor", "") + "\n")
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
            f"{MARCA} · ronda de las {ahora_rd().strftime('%I:%M %p')}: no encontré una historia nueva "
            "confirmada en 2 medios que se pudiera publicar. Pruebo otra vez en la próxima ronda.\n\n"
            f"Leí {directos} titulares nuevos.{caidos}"
            + (f"\n\nHistorias descartadas y por qué:\n{detalle}" if detalle else
               "\n\nEntre esos titulares no había farándula nueva que no se haya publicado ya.")})
    log(f"\nListo: {', '.join(f for f, _ in hechas) or 'nada'} en {r.tiempo():.0f} s.")
    return hechas


def main():
    p = argparse.ArgumentParser(description="Ronda de Coordenada 18 Farándula")
    p.add_argument("--cantidad", type=int, default=int(os.getenv("CANTIDAD", "1") or 1),
                   help="historias de reserva que se piden de más (no cambia: 1 reel y 1 imagen por ronda)")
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
