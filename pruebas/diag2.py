"""Diagnóstico 2: YouTube (RSS), Bing Noticias, fotos, TikTok y estadísticas. No publica nada."""
import datetime as dt, html, json, os, re, sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus, urljoin, urlparse, unquote, parse_qs
import feedparser, requests
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
H = {"User-Agent": UA, "Accept-Language": "es-419,es;q=0.9"}
AH = dt.datetime.now(dt.timezone.utc)
def p(*a): print(*a, flush=True)
def bajar(u, t=20, **k):
    try: return requests.get(u, headers=H, timeout=(8, t), **k)
    except Exception as e: return e
def fecha(e):
    t = e.get("published_parsed") or e.get("updated_parsed")
    return dt.datetime(*t[:6], tzinfo=dt.timezone.utc) if t else None

p("=" * 30, "RSS 2")
F = """https://hoy.com.do/rss/vivir/alegria.xml
https://elnacional.com.do/rss/home.xml
https://elnacional.com.do/rss/entretenimiento.xml
https://elnacional.com.do/rss/que-pasa.xml
https://mad.tv/republicadominicana/feed.xml
https://www.metrord.do/arc/outboundfeeds/rss/?outputType=xml
https://www.luverdemusic.net/feeds/posts/default/-/La%20Casa%20de%20Alofoke?alt=rss
https://elpregonerord.com/feed/
https://elpregonerord.com/category/farandula/feed/
https://elpregonerord.com/category/entretenimiento/feed/
https://labazuca.com/category/farandula/feed/
https://labazuca.com/category/entretenimiento/feed/
https://somospueblo.com/category/entretenimiento/feed/
https://rccnoticias.com.do/category/entretenimiento/feed/
https://elseis.do/rss/entretenimiento
https://tagrabando.com/categoria/farandula/rss.xml
https://www.cibercuba.com/rss.xml
https://www.cibercuba.com/tags/alofoke/feed
https://www.elnuevodia.com/arc/outboundfeeds/rss/category/entretenimiento/?outputType=xml
https://www.wapa.tv/rss/entretenimiento
https://moluscotv.com/feed/
https://www.pulzo.com/entretenimiento/rss
https://www.infobae.com/arc/outboundfeeds/rss/tags_slug/la-casa-de-alofoke/
https://www.infobae.com/arc/outboundfeeds/rss/tags_slug/alofoke/
https://elveedordigital.com/feed/
https://barrigaverde.net/feed/
https://elavance.com.do/feed/
https://lainformacion.com.do/feed/
https://elnuevonorte.com/feed/
https://vegateve.com/feed/
https://noticiaslibre.com/feed/
https://alertard.com/feed/
https://primiciasrd.com/feed/
https://bochinche.do/feed/
https://famososrd.com/feed/
https://revistamercado.do/feed/
https://masvip.com.do/feed/
https://soyfarandula.com/feed/
https://elfarandulero.com.do/feed/
https://vivirlatino.com/feed/
https://merengala.blogspot.com/feeds/posts/default?alt=rss
https://www.fuegoalalata.do/feed/
https://conectate.com.do/feed/
https://www.conectate.com.do/articulos/feed/""".split()
with ThreadPoolExecutor(16) as ex: res = dict(zip(F, ex.map(bajar, F)))
for u in F:
    r = res[u]
    if isinstance(r, Exception): p("✗", u, "|", str(r)[:70]); continue
    if r.status_code != 200: p("✗", u, "| HTTP", r.status_code); continue
    ent = feedparser.parse(r.content).entries
    if not ent: p("·", u, "| sin titulares |", r.headers.get("content-type")); continue
    fs = [f for f in map(fecha, ent) if f]
    p("✓", u, "|", len(ent), "|", sum(1 for f in fs if AH - f < dt.timedelta(hours=24)), "en 24 h | último", max(fs).strftime("%d/%m %H:%M") if fs else "?")
    for e in ent[:6]: p("      -", html.unescape(e.get("title", ""))[:120])

p("=" * 30, "YOUTUBE")
C = """mananerotv elmananeroradio BochinchedeRD LaBullaRD AlofokeRadioShow alofokeradioshowlive AlofokeTVShow alofoketvshow EstoNoEsRadio estonoesradio
alofokemediagroup SantiagoMatias LaCasaDeAlofoke LuinnyCorporan JuegoDeDamas juegodedamasrd JessicaEnPunto LosDuenosDelCircoTV losduenosdelcirco
FogarateRadio LaFormulaRadio AlPeloRadio DivertidoConJochy PrivandoEnJefe noticiassin NoticiasTelemicro robertocavadatv ChismeNoLike MoluscoTV
SinFiltroRadioShow DeExtremoaExtremo CarlosDuranTV ElShowDelMediodia BolivarValera TuMananaRD FamososInside elbochinchedelmananero""".split()
def canal(h):
    r = bajar(f"https://www.youtube.com/@{h}")
    if isinstance(r, Exception): return h, None, str(r)[:60]
    if r.status_code != 200: return h, None, f"HTTP {r.status_code}"
    m = re.search(r'"(?:externalId|channelId)":"(UC[\w-]{22})"', r.text) or re.search(r'channel/(UC[\w-]{22})', r.text)
    t = re.search(r"<title>([^<]*)", r.text); s = re.search(r'"([\d.,]+ ?[KM]?(?: ?(?:mil|M|mill\w*))? ?(?:de )?(?:subscribers|suscriptores))"', r.text)
    return h, m.group(1) if m else None, (html.unescape(t.group(1)) if t else "?") + " | " + (s.group(1) if s else "?")
with ThreadPoolExecutor(8) as ex: canales = list(ex.map(canal, C))
def videos(cid):
    r = bajar(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}")
    if isinstance(r, Exception) or r.status_code != 200: return f"RSS {r if isinstance(r, Exception) else r.status_code}"
    return feedparser.parse(r.content).entries
for h, cid, info in canales:
    if not cid: p("✗ @" + h, "|", info); continue
    v = videos(cid)
    if isinstance(v, str): p("· @" + h, cid, "|", info, "|", v); continue
    rec = [e for e in v if fecha(e) and AH - fecha(e) < dt.timedelta(hours=48)]
    p("✓ @" + h, cid, "|", info, "|", len(v), "videos,", len(rec), "en 48 h")
    for e in sorted(rec, key=lambda e: -int((e.get("media_statistics") or {}).get("views", 0)))[:4]:
        p("      -", (e.get("media_statistics") or {}).get("views"), "|", fecha(e).strftime("%d/%m %H:%M"), "|", html.unescape(e.title)[:110])

p("=" * 30, "BING NOTICIAS")
for q in ("La Casa de Alofoke", "farándula dominicana", "Yailin La Más Viral", "Fefita la Grande", "influencer dominicana", "Alofoke", "Raphy Pina Natti Natasha"):
    r = bajar(f"https://www.bing.com/news/search?q={quote_plus(q)}&format=rss&setlang=es&cc=DO&qft=interval%3d%227%22")
    if isinstance(r, Exception) or r.status_code != 200: p("✗", q, r if isinstance(r, Exception) else r.status_code); continue
    ent = feedparser.parse(r.content).entries
    p("✓", q, "|", len(ent))
    for e in ent[:8]:
        l = e.get("link", ""); u = parse_qs(urlparse(l).query).get("url", [l])[0]
        p("      -", (fecha(e) or AH).strftime("%d/%m %H:%M"), "|", html.unescape(e.title)[:90], "|", e.get("news_source", ""), "|", u[:100])

p("=" * 30, "GOOGLE NOTICIAS")
for q in ("Alofoke when:1d", '"La Casa de Alofoke" when:1d', "farándula dominicana when:1d", "merenguero OR bachatero OR dembowsero when:1d", "comunicadora dominicana when:1d", "influencer dominicana when:1d"):
    r = bajar(f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=es-419&gl=DO&ceid=DO:es-419")
    if isinstance(r, Exception) or r.status_code != 200: p("✗", q, r if isinstance(r, Exception) else r.status_code); continue
    ent = feedparser.parse(r.content).entries
    p("✓", q, "|", len(ent))
    for e in ent[:8]: p("      -", (fecha(e) or AH).strftime("%d/%m %H:%M"), "|", html.unescape(e.title)[:130])

p("=" * 30, "FOTOS")
for q in ("Andrea Valdiri La Casa de Alofoke", "Fefita la Grande", "Isaura Taveras", "Frank Reyes bachatero"):
    r = bajar(f"https://www.bing.com/images/search?q={quote_plus(q)}&form=HDRSC2&first=1&qft=+filterui:imagesize-large+filterui:photo-photo")
    if isinstance(r, Exception): p("✗ Bing", q, r); continue
    t = html.unescape(r.text); mu = re.findall(r'"murl":"([^"]+)"', t)
    p("Bing fotos", q, "|", r.status_code, len(r.text) // 1024, "KB |", len(mu)); [p("      -", x[:150]) for x in mu[:6]]
    r = bajar(f"https://commons.wikimedia.org/w/api.php?action=query&format=json&generator=search&gsrsearch={quote_plus(q)}&gsrnamespace=6&gsrlimit=5&prop=imageinfo&iiprop=url|size|extmetadata")
    try: pg = (r.json().get("query") or {}).get("pages", {}); p("Commons", q, "|", len(pg)); [p("      -", x["title"][:100]) for x in list(pg.values())[:4]]
    except Exception as e: p("Commons", q, "✗", str(e)[:80])

p("=" * 30, "TIKTOK")
for u in ("alofokeradioshow", "alofokemusic", "santiagomatiasalofoke", "yailinlamasviral", "elalfaeljefe", "tokischa.altagracia", "fefitalagrandeoficial", "isaurataveras", "mananerotv"):
    r = bajar(f"https://www.tiktok.com/embed/@{u}")
    if isinstance(r, Exception): p("✗", u, str(r)[:80]); continue
    m = re.search(r'<script id="__FRONTITY_CONNECT_STATE__"[^>]*>(.*?)</script>', r.text, re.S)
    ids = re.findall(r'"id":"(\d{18,20})"', r.text)[:12]; pl = re.findall(r'"playCount":(\d+)', r.text)[:12]
    p("TikTok @" + u, "|", r.status_code, len(r.text) // 1024, "KB | json", bool(m), "| ids", len(ids), "| vistas", pl[:6])
