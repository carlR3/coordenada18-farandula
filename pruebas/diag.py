"""Diagnóstico: qué medios, buscadores y estadísticas responden desde GitHub. No publica nada."""
import datetime as dt, html, json, os, re, sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus, urljoin, urlparse, unquote
import feedparser, requests
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
H = {"User-Agent": UA, "Accept-Language": "es-419,es;q=0.9"}
AH = dt.datetime.now(dt.timezone.utc)
def p(*a): print(*a, flush=True)
def bajar(u, t=20):
    try:
        r = requests.get(u, headers=H, timeout=(8, t)); return r
    except Exception as e: return e

FEEDS = """https://listindiario.com/rss
https://listindiario.com/rss/entretenimiento/farandula
https://listindiario.com/rss.xml
https://listindiario.com/feed
https://hoy.com.do/rss
https://hoy.com.do/rss/vivir
https://hoy.com.do/vivir/alegria/feed/
https://hoy.com.do/feed/
https://elnuevodiario.com.do/category/entretenimiento/feed/
https://elnuevodiario.com.do/novedades/feed/
https://elnuevodiario.com.do/farandula/feed/
https://elnuevodiario.com.do/espectaculos/feed/
https://eldia.com.do/feed/
https://eldia.com.do/category/espectaculos/feed/
https://eldia.com.do/espectaculos/feed/
https://eldia.com.do/entretenimiento/feed/
https://n.com.do/category/espectaculos/feed/
https://n.com.do/espectaculos/feed/
https://n.com.do/farandula/feed/
https://n.com.do/feed/
https://elnacional.com.do/category/entretenimiento/feed/
https://elnacional.com.do/entretenimiento/feed/
https://elnacional.com.do/category/espectaculos/feed/
https://elnacional.com.do/que-pasa/feed/
https://noticiassin.com/category/entretenimiento/feed/
https://noticiassin.com/entretenimiento/feed/
https://noticiassin.com/category/espectaculos/feed/
https://cdn.com.do/temas/espectaculos/feed/
https://cdn.com.do/entretenimiento/feed/
https://cdn.com.do/feed/
https://ntelemicro.com/feed/
https://ntelemicro.com/category/entretenimiento/feed/
https://ntelemicro.com/category/farandula/feed/
https://telenoticias.com.do/feed/
https://telenoticias.com.do/category/entretenimiento/feed/
https://telenoticias.com.do/category/farandula/feed/
https://remolacha.net/feed/
https://remolacha.net/category/farandula/feed/
https://www.cachicha.com/feed/
https://www.cachicha.com/category/farandula/feed/
https://ensegundos.do/feed/
https://ensegundos.do/category/entretenimiento/feed/
https://ensegundos.do/category/farandula/feed/
https://www.deultimominuto.net/feed/
https://deultimominuto.net/category/entretenimiento/feed/
https://deultimominuto.net/category/farandula/feed/
https://almomento.net/feed/
https://almomento.net/category/espectaculos/feed/
https://almomento.net/category/farandula/feed/
https://chepacandela.com/feed
https://chepacandela.com/rss
https://chepacandela.com/rss.php
https://www.luverdemusic.net/feed
https://www.luverdemusic.net/rss
https://www.luverdemusic.net/feeds/posts/default?alt=rss
https://mad.tv/republicadominicana/feed/
https://mad.tv/republicadominicana/noticias/feed/
https://teleradioamerica.com/feed/
https://teleradioamerica.com/category/entretenimiento/feed/
https://tagrabando.com/feed
https://tagrabando.com/rss.xml
https://bajomundotv.com/feed
https://bajomundotv.com/rss.xml
https://aldiaconrd.com/feed
https://aldiaconrd.com/rss.xml
https://elseis.do/feed/
https://metrord.do/feed/
https://www.metrord.do/arc/outboundfeeds/rss/?outputType=xml
https://www.metrord.do/arc/outboundfeeds/rss/category/entretenimiento/?outputType=xml
https://www.metrord.do/arc/outboundfeeds/rss/category/espectaculos/?outputType=xml
https://acento.com.do/rss
https://acento.com.do/feed
https://z101digital.com/feed
https://www.robertocavada.com/feed/
https://robertocavada.com/feed/
https://robertocavada.com/category/entretenimiento/feed/
https://somospueblo.com/feed/
https://rnn.com.do/feed/
https://rnn.com.do/category/entretenimiento/feed/
https://rccmedia.com.do/feed/
https://proceso.com.do/feed/
https://proceso.com.do/category/espectaculos/feed/
https://7dias.com.do/feed/
https://eljacaguero.com/feed/
https://labazuca.com/feed/
https://elmasacre.com/feed/
https://lanaciondominicana.com/feed/
https://dominicanoshoy.com/feed/
https://elpregonerord.com/feed/
https://panorama.com.do/category/entretenimiento/feed/
https://www.elcaribe.com.do/feed/
https://elcaribe.com.do/gente/feed/
https://www.diariolibre.com/rss/revista.xml
https://www.diariolibre.com/rss/revista/farandula.xml
https://www.diariolibre.com/rss/revista/gente.xml
https://www.diariolibre.com/rss/revista/musica.xml
https://www.diariolibre.com/rss/revista/redes-sociales.xml
https://www.infobae.com/arc/outboundfeeds/rss/category/entretenimiento/
https://www.infobae.com/arc/outboundfeeds/rss/category/colombia/
https://www.primerahora.com/arc/outboundfeeds/rss/category/entretenimiento/?outputType=xml
https://www.primerahora.com/arc/outboundfeeds/rss/category/entretenimiento/farandula/?outputType=xml
https://www.elvocero.com/search/?f=rss&t=article&c=escenario&l=50&s=start_time&sd=desc
https://www.metro.pr/arc/outboundfeeds/rss/category/entretenimiento/?outputType=xml
https://www.elnuevodia.com/arc/outboundfeeds/rss/category/entretenimiento/farandula/?outputType=xml
https://peopleenespanol.com/feed/
https://www.univision.com/famosos/feed
https://www.telemundo.com/entretenimiento/rss
https://www.cibercuba.com/feed
https://www.tvyn.com/feed
https://www.tmz.com/rss.xml""".split()
HTMLS = """https://listindiario.com/entretenimiento/farandula
https://listindiario.com/entretenimiento
https://hoy.com.do/vivir/alegria/
https://hoy.com.do/vivir/
https://eldia.com.do/entretenimiento/
https://eldia.com.do/category/entretenimiento/
https://eldia.com.do/
https://n.com.do/entretenimiento/
https://n.com.do/category/entretenimiento/
https://n.com.do/
https://elnuevodiario.com.do/
https://elnuevodiario.com.do/entretenimiento/
https://elnuevodiario.com.do/category/entretenimiento/
https://elnacional.com.do/
https://elnacional.com.do/entretenimiento/
https://noticiassin.com/entretenimiento
https://noticiassin.com/
https://ntelemicro.com/
https://ntelemicro.com/entretenimiento
https://ntelemicro.com/category/entretenimiento
https://telenoticias.com.do/
https://telenoticias.com.do/entretenimiento/
https://chepacandela.com/
https://chepacandela.com/list.php?cat=464
https://www.luverdemusic.net/
https://mad.tv/republicadominicana/noticias/
https://mad.tv/republicadominicana/
https://tagrabando.com/
https://bajomundotv.com/
https://aldiaconrd.com/
https://www.elcaribe.com.do/
https://acento.com.do/espectaculos
https://acento.com.do/ultimas-noticias.html
https://www.diariolibre.com/revista/farandula
https://www.diariolibre.com/revista
https://www.metrord.do/entretenimiento/
https://www.metrord.do/
https://robertocavada.com/
https://teleradioamerica.com/
https://ensegundos.do/entretenimiento/
https://dominicana.do/canales/frontpage/
https://dominicana.do/videos/""".split()

def fecha(e):
    t = e.get("published_parsed") or e.get("updated_parsed")
    return dt.datetime(*t[:6], tzinfo=dt.timezone.utc) if t else None

p("=" * 30, "RSS")
with ThreadPoolExecutor(20) as ex: res = dict(zip(FEEDS, ex.map(bajar, FEEDS)))
for u in FEEDS:
    r = res[u]
    if isinstance(r, Exception): p("✗", u, "|", str(r)[:90]); continue
    if r.status_code != 200: p("✗", u, "| HTTP", r.status_code, "|", r.url[:80] if r.url != u else ""); continue
    ent = feedparser.parse(r.content).entries
    if not ent: p("·", u, "| 200 sin titulares |", r.headers.get("content-type"), "|", r.url[:80]); continue
    fs = [f for f in map(fecha, ent) if f]
    rec = sum(1 for f in fs if AH - f < dt.timedelta(hours=24))
    p("✓", u, "|", len(ent), "titulares |", rec, "en 24 h | último", max(fs).strftime("%d/%m %H:%M") if fs else "?", "|", r.url[:80] if r.url != u else "")
    for e in ent[:4]: p("      -", html.unescape(e.get("title", ""))[:120])

p("=" * 30, "PÁGINAS")
def enlaces(cont, base):
    from lxml import html as L
    try: doc = L.fromstring(cont)
    except Exception as e: return []
    dom = urlparse(base).netloc.lower().removeprefix("www."); out, vis = [], set()
    for a in doc.iter("a"):
        h = (a.get("href") or "").strip()
        if not h or h.startswith(("#", "javascript", "mailto", "tel", "whatsapp")): continue
        u = urljoin(base, h).split("#")[0]; q = urlparse(u); host = q.netloc.lower().removeprefix("www.")
        if host != dom and not host.endswith("." + dom): continue
        t = " ".join(a.text_content().split())
        if len(t) >= 25 and len(t.split()) >= 5 and u not in vis: vis.add(u); out.append((t[:140], u))
    return out
with ThreadPoolExecutor(20) as ex: res = dict(zip(HTMLS, ex.map(bajar, HTMLS)))
for u in HTMLS:
    r = res[u]
    if isinstance(r, Exception): p("✗", u, "|", str(r)[:90]); continue
    if r.status_code != 200: p("✗", u, "| HTTP", r.status_code, "|", r.url[:80] if r.url != u else ""); continue
    en = enlaces(r.content, r.url)
    p("✓" if en else "·", u, "|", len(en), "enlaces |", len(r.content) // 1024, "KB |", r.url[:80] if r.url != u else "")
    rss = re.findall(r'<link[^>]+type=["\']application/rss\+xml["\'][^>]*href=["\']([^"\']+)', r.text)
    if rss: p("      RSS:", rss[:4])
    for t, l in en[:6]: p("      -", t[:100], "|", l[:130])
