"""Alertas de tendencias para Coordenada 18.

Cada 15 minutos revisa lo que la gente está buscando AHORA en República Dominicana (Google Trends) y:
  1. Avisa por Telegram cuando algo nuevo empieza a subir (o se dispara), con las noticias que lo explican.
  2. Deja la lista en estado/tendencias.json. El bot de Coordenada 18 la lee al empezar cada ronda y pone
     de primero las noticias que tratan de esas tendencias (para llegar antes que los demás).

No publica nada. Variables: TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, GEMINI_API_KEY (opcional; sin ella la alerta
sale sin el comentario), TENDENCIA_MIN (búsquedas mínimas para avisar; 1000 por defecto).
"""
import datetime as dt
import html
import json
import os
import re
import xml.etree.ElementTree as ET

import requests

RSS = "https://trends.google.com/trending/rss?geo=DO"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
ESTADO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "estado", "tendencias.json")
MINIMO = int(os.getenv("TENDENCIA_MIN", "") or 1000)
HT = "{https://trends.google.com/trending/rss}"
RD = dt.timezone(dt.timedelta(hours=-4))


def log(*a):
    print(*a, flush=True)


def trafico(t):
    """'2,000+' / '20K+' / '1M+' → número."""
    t = (t or "").replace(",", "").replace("+", "").strip().upper()
    m = re.match(r"([\d.]+)\s*([KM]?)", t)
    if not m:
        return 0
    n = float(m.group(1))
    return int(n * {"K": 1000, "M": 1000000}.get(m.group(2), 1))


def leer_tendencias():
    r = requests.get(RSS, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    raiz = ET.fromstring(r.content)
    out = []
    for item in raiz.iter("item"):
        titulo = (item.findtext("title") or "").strip()
        if not titulo:
            continue
        noticias = []
        for n in item.findall(f"{HT}news_item"):
            noticias.append({"titulo": html.unescape((n.findtext(f"{HT}news_item_title") or "").strip()),
                             "url": (n.findtext(f"{HT}news_item_url") or "").strip(),
                             "medio": (n.findtext(f"{HT}news_item_source") or "").strip()})
        out.append({"tema": titulo, "busquedas": trafico(item.findtext(f"{HT}approx_traffic")),
                    "noticias": [x for x in noticias if x["titulo"]][:3]})
    return out


def cargar():
    try:
        with open(ESTADO, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"vistas": {}, "actuales": []}


def guardar(d):
    os.makedirs(os.path.dirname(ESTADO), exist_ok=True)
    with open(ESTADO, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


def comentar(nuevas):
    """Gemini dice en una línea de qué se trata cada tendencia y si sirve para Coordenada 18."""
    clave = os.getenv("GEMINI_API_KEY", "").strip()
    if not clave or not nuevas:
        return {}
    lineas = [f"{i} | {t['tema']} | " + " / ".join(n["titulo"] for n in t["noticias"][:2])
              for i, t in enumerate(nuevas)]
    prompt = ("Estas son búsquedas que están subiendo ahora mismo en Google en República Dominicana "
              "(id | búsqueda | titulares de noticias relacionados):\n" + "\n".join(lineas) + "\n\n"
              "Para cada una responde en JSON: {\"tendencias\": [{\"id\": n, \"de_que_trata\": \"una frase corta\", "
              "\"sirve\": true/false (¿es una noticia, suceso, polémica o tema de famosos que le sirve a un medio "
              "de noticias virales dominicano? false si es solo un partido en curso, un producto, una tienda o una "
              "búsqueda sin noticia)}]}")
    for modelo in ("gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemini-flash-latest"):
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                params={"key": clave}, timeout=60,
                json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}})
            if r.status_code != 200:
                continue
            texto = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            datos = json.loads(texto)
            return {int(x["id"]): x for x in datos.get("tendencias", []) if isinstance(x, dict) and "id" in x}
        except Exception as e:  # noqa: BLE001
            log(f"  Gemini ({modelo}) no respondió: {e}")
    return {}


def avisar(texto):
    token, chat = os.getenv("TELEGRAM_TOKEN", "").strip(), os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        log(texto)
        return
    requests.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=30,
                  data={"chat_id": chat, "text": texto, "disable_web_page_preview": True}).raise_for_status()


def main():
    ahora = dt.datetime.now(dt.timezone.utc)
    estado = cargar()
    vistas = estado.get("vistas", {})
    # se olvidan las de hace más de 2 días
    vistas = {k: v for k, v in vistas.items()
              if dt.datetime.fromisoformat(v["ultima"]) > ahora - dt.timedelta(days=2)}
    tendencias = leer_tendencias()
    log(f"{len(tendencias)} tendencias en RD")

    para_avisar = []
    for t in tendencias:
        clave = t["tema"].lower()
        antes = vistas.get(clave)
        if antes is None:
            nueva = t["busquedas"] >= MINIMO
            vistas[clave] = {"primera": ahora.isoformat(timespec="seconds"), "busquedas": t["busquedas"],
                             "avisada": False}
        else:
            # ya se conocía, pero se disparó (el doble o más, y pasó el mínimo)
            nueva = (t["busquedas"] >= max(MINIMO, 2 * antes.get("busquedas", 0)) and not antes.get("avisada")) or \
                    (antes.get("avisada") and t["busquedas"] >= 4 * antes.get("busquedas", 1) >= 4 * MINIMO)
            vistas[clave]["busquedas"] = t["busquedas"]
        vistas[clave]["ultima"] = ahora.isoformat(timespec="seconds")
        if nueva:
            para_avisar.append(t)

    comentarios = comentar(para_avisar)
    avisadas = 0
    for i, t in enumerate(para_avisar):
        c = comentarios.get(i, {})
        vistas[t["tema"].lower()]["avisada"] = True
        if c and c.get("sirve") is False:
            log(f"  no sirve: {t['tema']}")
            continue
        partes = [f"🔥 TENDENCIA EN RD: {t['tema']}",
                  f"📈 {t['busquedas']:,}+ búsquedas en Google".replace(",", ".")]
        if c.get("de_que_trata"):
            partes.append(f"💬 {c['de_que_trata']}")
        for n in t["noticias"]:
            partes.append(f"📰 {n['titulo']} ({n['medio']})\n{n['url']}")
        partes.append("El bot de Coordenada 18 la pone de primera en su próxima ronda si encuentra la noticia.")
        avisar("\n\n".join(partes))
        avisadas += 1

    # Lo que lee el bot de Coordenada 18: lo que está subiendo ahora (y no lo descartó Gemini)
    descartadas = {para_avisar[i]["tema"].lower() for i, c in comentarios.items() if c.get("sirve") is False}
    estado = {
        "actualizado": ahora.isoformat(timespec="seconds"),
        "actuales": [{"tema": t["tema"], "busquedas": t["busquedas"],
                      "desde": vistas[t["tema"].lower()]["primera"],
                      "noticias": [n["titulo"] for n in t["noticias"]]}
                     for t in sorted(tendencias, key=lambda x: -x["busquedas"])
                     if t["busquedas"] >= MINIMO and t["tema"].lower() not in descartadas][:12],
        "vistas": vistas,
    }
    guardar(estado)
    log(f"Listo: {avisadas} alerta(s); {len(estado['actuales'])} tendencias para el bot.")


if __name__ == "__main__":
    main()
