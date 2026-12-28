"""Diagnóstico 3: rendimiento real de las publicaciones, más fotos y buscadores. No publica nada."""
import datetime as dt, html, json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus, urljoin, urlparse, unquote, parse_qs
import feedparser, requests
sys.path.insert(0, ".")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
H = {"User-Agent": UA, "Accept-Language": "es-419,es;q=0.9"}
AH = dt.datetime.now(dt.timezone.utc); RD = dt.timezone(dt.timedelta(hours=-4))
def p(*a): print(*a, flush=True)
def bajar(u, t=20, h=None):
    try: return requests.get(u, headers=h or H, timeout=(8, t))
    except Exception as e: return e
G = "https://graph.facebook.com/v27.0"; TK = os.environ["META_PAGE_TOKEN"].strip()
def g(ruta, **q):
    r = requests.get(f"{G}/{ruta}", params={**q, "access_token": TK}, timeout=60)
    try: d = r.json()
    except ValueError: return {"error": {"message": f"HTTP {r.status_code}"}}
    return d
page = os.getenv("META_PAGE_ID", "").strip() or g("me", fields="id").get("id")
p("=" * 30, "CUENTAS")
d = g(page, fields="name,followers_count,fan_count,instagram_business_account{id,username,followers_count,media_count}")
p(json.dumps({k: v for k, v in d.items() if k != "id"}, ensure_ascii=False)[:500])
ig = os.getenv("META_IG_ID", "").strip() or (d.get("instagram_business_account") or {}).get("id")
p("=" * 30, "INSTAGRAM: publicaciones")
m = g(f"{ig}/media", fields="id,caption,media_type,media_product_type,timestamp,like_count,comments_count", limit=60)
if "error" in m: p("error", m["error"].get("message"))
primero = True
for x in m.get("data", []):
    t = dt.datetime.strptime(x["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(RD)
    met = "views,reach,shares,saved,total_interactions" + (",ig_reels_avg_watch_time" if x.get("media_product_type") == "REELS" else ",follows,profile_visits")
    i = g(f"{x['id']}/insights", metric=met)
    if "error" in i:
        if primero: p("insights:", i["error"].get("message")[:200]); primero = False
        v = {}
    else: v = {a["name"]: (a.get("values") or [{}])[0].get("value") for a in i.get("data", [])}
    w = v.get("ig_reels_avg_watch_time"); w = f"{w/1000:.1f}s" if w else ""
    p(t.strftime("%d/%m %H:%M"), "REEL " if x.get("media_product_type") == "REELS" else "img  ", "vistas", v.get("views"), "alcance", v.get("reach"), "env", v.get("shares"), "guard", v.get("saved"), "like", x.get("like_count"), "com", x.get("comments_count"), "| ve", w, "|", (x.get("caption") or "").split("\n")[0][:80])
p("=" * 30, "INSTAGRAM: cuenta")
for met in ("reach", "views", "profile_views", "follows_and_unfollows"):
    i = g(f"{ig}/insights", metric=met, period="day", metric_type="total_value", since=int((AH - dt.timedelta(days=7)).timestamp()), until=int(AH.timestamp()), **({"breakdown": "follow_type"} if met in ("follows_and_unfollows", "reach") else {}))
    p(met, json.dumps(i.get("data", i.get("error", {})), ensure_ascii=False)[:420])
p("=" * 30, "FACEBOOK: reels")
r = g(f"{page}/video_reels", fields="id,description,created_time,video_insights.metric(blue_reels_play_count,post_impressions_unique,post_video_avg_time_watched,post_video_followers)", limit=40)
if "error" in r: p("error", r["error"].get("message")[:250]); r = g(f"{page}/video_reels", fields="id,description,created_time", limit=40)
for x in r.get("data", []):
    v = {a["name"]: (a.get("values") or [{}])[0].get("value") for a in (x.get("video_insights") or {}).get("data", [])}
    t = dt.datetime.strptime(x["created_time"], "%Y-%m-%dT%H:%M:%S%z").astimezone(RD)
    p(t.strftime("%d/%m %H:%M"), json.dumps(v)[:170], "|", (x.get("description") or "").split("\n")[0][:80])

p("=" * 30, "RSS 3")
for u in ("https://elnacional.com.do/rss/fama-y-vida/arte-y-espectaculos.xml", "https://elnacional.com.do/rss/fama-y-vida.xml", "https://hoy.com.do/rss/vivir.xml",
          "https://eldia.com.do/feed/?paged=2", "https://elnuevodiario.com.do/feed/?paged=2", "https://n.com.do/feed/?paged=2", "https://deultimominuto.com/feed/?paged=2", "https://robertocavada.com/feed/?paged=2",
          "https://ntelemicro.com/feed/?paged=2", "https://teleradioamerica.com/feed/?s=farandula", "https://n.com.do/?s=alofoke&feed=rss2", "https://eldia.com.do/?s=alofoke&feed=rss2",
          "https://www.elcaribe.com.do/gente/feed/", "https://diariodigital.com.do/feed/", "https://atardecer.com.do/feed/", "https://lanaciondominicana.com/rss", "https://ifmnoticias.com/feed/"):
    r = bajar(u)
    if isinstance(r, Exception) or r.status_code != 200: p("✗", u, r if isinstance(r, Exception) else r.status_code); continue
    e = feedparser.parse(r.content).entries; p("✓" if e else "·", u, len(e)); [p("      -", (x.get("published") or "")[:22], html.unescape(x.get("title", ""))[:100]) for x in e[:5]]

p("=" * 30, "FOTOS por artículos (Bing Noticias, último mes)")
def og(u):
    r = bajar(u, 15)
    if isinstance(r, Exception) or r.status_code != 200: return u, None
    k = re.search(r'<meta[^>]+property=["\']og:image(?::secure_url)?["\'][^>]+content=["\']([^"\']+)', r.text) or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', r.text)
    return u, html.unescape(k.group(1)) if k else None
for q in ("Andrea Valdiri", "Isaura Taveras", "Frank Reyes", "Fefita la Grande", "Vakeró"):
    for iv in ("9",):
        r = bajar(f"https://www.bing.com/news/search?q={quote_plus(chr(34)+q+chr(34))}&format=rss&setlang=es&cc=DO&qft=interval%3d%22{iv}%22")
        if isinstance(r, Exception) or r.status_code != 200: p("✗", q); continue
        ent = feedparser.parse(r.content).entries
        us = [parse_qs(urlparse(e.link).query).get("url", [e.link])[0] for e in ent][:10]
        with ThreadPoolExecutor(8) as ex: fs = list(ex.map(og, us))
        p(q, "|", len(ent), "noticias,", sum(1 for _, f in fs if f), "con foto"); [p("      -", urlparse(u).netloc, "|", (f or "")[:110]) for u, f in fs]
p("=" * 30, "COMMONS y Bing fotos")
W = {"User-Agent": "Coordenada18Farandula/1.0 (https://github.com/carlR3/coordenada18-farandula)"}
for q in ("Andrea Valdiri", "Fefita la Grande", "Raphy Pina", "Yailin", "David Ortiz"):
    r = bajar(f"https://commons.wikimedia.org/w/api.php?action=query&format=json&generator=search&gsrsearch={quote_plus(q)}&gsrnamespace=6&gsrlimit=6&prop=imageinfo&iiprop=url|size", h=W)
    try: pg = (r.json().get("query") or {}).get("pages", {}); p("Commons", q, "|", len(pg), [x["title"][5:60] for x in list(pg.values())[:5]])
    except Exception as e: p("Commons", q, "✗", getattr(r, "status_code", r), str(getattr(r, "text", ""))[:120])
r = bajar("https://www.bing.com/images/search?q=Fefita+la+Grande&form=HDRSC2&first=1"); t = r.text
p("Bing fotos:", r.status_code, len(t), "| título:", re.findall(r"<title>([^<]*)", t)[:1], "| captcha:", "captcha" in t.lower(), "| iusc:", t.count("iusc"), "| murl:", t.count("murl"), "| th?id=", t.count("th?id="), "| tse:", len(re.findall(r"tse\d\.mm\.bing", t)))
r = bajar("https://www.bing.com/search?q=" + quote_plus("Andrea Valdiri site:tiktok.com") + "&setlang=es&count=20"); t = r.text
p("Bing web:", r.status_code, len(t), re.findall(r"<title>([^<]*)", t)[:1], "| b_algo:", t.count("b_algo"), "| captcha:", "captcha" in t.lower(), "| tiktok:", t.count("tiktok.com"), "|", [html.unescape(re.sub("<[^>]+>", "", x))[:80] for x in re.findall(r"<h2[^>]*>(.*?)</h2>", t, re.S)[:5]])
