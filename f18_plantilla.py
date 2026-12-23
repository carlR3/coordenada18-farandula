#!/usr/bin/env python3
"""Plantilla de noticia de Coordenada 18 Farándula (1080x1350, 4:5).

Es la misma plantilla de Coordenada 18 (foto arriba, banda abajo con la franja de color, pestaña de la
sección, título en blanco con lo más fuerte en amarillo y el logo arriba a la derecha), pero con los
colores de Coordenada 18 Farándula (la paleta se escoge con la variable PALETA; ver PALETAS) y el logo de
Farándula (círculo del 18, «COORDENADA 18» y la cinta «FARÁNDULA»).

- render_imagen(): la noticia en imagen (foto + plantilla).
- capa_video(): lo que va encima del video del reel (todo lo demás transparente).
- logo_farandula(): el logo apilado.
- tarjeta_siguenos(): el cierre de 1.5 segundos de los reels.

Sin crédito de foto, sin «IMAGEN ILUSTRATIVA» y sin «ÚLTIMO MINUTO».
Título: va en blanco; lo que va entre <a> y </a> sale en amarillo.
"""
import argparse
import os

from PIL import Image, ImageDraw, ImageFilter

import c18_render as R

W, H = 1080, 1350
AMARILLO = R.AMARILLO
# Paletas de colores (la variable PALETA escoge una). banda_l/banda_r: degradado de la banda;
# acento: franja, filo de la banda y cinta del logo; tab_fondo/tab_texto: la pestaña de la sección;
# resaltado: lo más fuerte del título (lo que va entre <a> y </a>); fondo: detrás de la foto y del cierre.
PALETAS = {
    "morado": {"banda_l": (40, 10, 66), "banda_r": (74, 18, 108), "acento": (232, 28, 120),
               "tab_fondo": (255, 255, 255), "tab_texto": (232, 28, 120), "resaltado": AMARILLO,
               "cinta_texto": (255, 255, 255), "fondo": (14, 12, 38)},
    "negro_fucsia": {"banda_l": (10, 10, 12), "banda_r": (40, 38, 46), "acento": (236, 30, 121),
                     "tab_fondo": (255, 255, 255), "tab_texto": (236, 30, 121), "resaltado": (255, 72, 152),
                     "cinta_texto": (255, 255, 255), "fondo": (10, 10, 12)},
    "negro_dorado": {"banda_l": (8, 8, 8), "banda_r": (38, 33, 26), "acento": (212, 168, 58),
                     "tab_fondo": (212, 168, 58), "tab_texto": (12, 12, 12), "resaltado": (240, 198, 84),
                     "cinta_texto": (12, 12, 12), "fondo": (8, 8, 8)},
    "negro_fucsia_dorado": {"banda_l": (10, 10, 12), "banda_r": (40, 38, 46), "acento": (236, 30, 121),
                            "tab_fondo": (255, 255, 255), "tab_texto": (236, 30, 121), "resaltado": (240, 198, 84),
                            "cinta_texto": (255, 255, 255), "fondo": (10, 10, 12)},
    "grafito_coral": {"banda_l": (22, 22, 28), "banda_r": (50, 48, 58), "acento": (255, 94, 77),
                      "tab_fondo": (255, 255, 255), "tab_texto": (232, 70, 54), "resaltado": (255, 138, 104),
                      "cinta_texto": (255, 255, 255), "fondo": (22, 22, 28)},
}
PAL = dict(PALETAS.get(os.getenv("PALETA", "").strip().lower(), PALETAS["negro_dorado"]))  # escogida por Carlos


def usar_paleta(nombre):
    """Cambia la paleta en uso (para las muestras)."""
    PAL.clear()
    PAL.update(PALETAS[nombre])
BLANCO = R.BLANCO
AQUI = os.path.dirname(os.path.abspath(__file__))
LOGO_CIRCULO = os.path.join(AQUI, "logo_circulo.png")


# ----------------------------------------------------------------------------- logo

def _circulo():
    """El círculo del 18 (logo_circulo.png; si no está, se recorta de logo_c18.png)."""
    if os.path.exists(LOGO_CIRCULO):
        return Image.open(LOGO_CIRCULO).convert("RGBA")
    return Image.open(os.path.join(AQUI, "logo_c18.png")).convert("RGBA").crop((0, 0, 230, 194))


def _con_borde(img, grosor=7):
    """Borde blanco alrededor de lo que no es transparente (como el logo de Coordenada 18)."""
    pad = grosor + 2
    marco = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
    marco.alpha_composite(img, (pad, pad))
    alfa = marco.split()[3].filter(ImageFilter.MaxFilter(grosor if grosor % 2 else grosor + 1))
    borde = Image.new("RGBA", marco.size, (255, 255, 255, 0))
    borde.putalpha(alfa)
    out = Image.new("RGBA", marco.size, (0, 0, 0, 0))
    out.alpha_composite(borde)
    out.alpha_composite(marco)
    return out


def _txt_contorno(d, x, y, t, f, color, trk, grosor=3, contorno=(14, 12, 20)):
    """Texto con contorno oscuro (se lee sobre fotos claras y oscuras), letra por letra con espaciado."""
    for c in t:
        d.text((x, y), c, font=f, fill=color, stroke_width=grosor, stroke_fill=contorno)
        x += f.getlength(c) + trk
    return x


def logo_farandula(lado=170):
    """Logo apilado: el círculo del 18 y, debajo, «COORDENADA 18» y la cinta «FARÁNDULA» en el color de acento."""
    R.asegurar_fuentes()
    circ = _con_borde(_circulo().resize((lado, int(lado * _circulo().height / _circulo().width)), Image.LANCZOS))
    f1 = R.fuente("Montserrat.ttf", max(14, int(lado * 0.135)), 900)
    f2 = R.fuente("Montserrat.ttf", max(13, int(lado * 0.125)), 900)
    t1, t2 = "COORDENADA 18", "FARÁNDULA"
    trk1, trk2 = lado * 0.006, lado * 0.02
    w1, w2 = R.ancho_txt(f1, t1, trk1), R.ancho_txt(f2, t2, trk2)
    alto_cinta = int(f2.getbbox("H")[3] * 1.75)
    pad_x = int(alto_cinta * 0.45)
    ancho = int(max(circ.width, w1 + 12, w2 + 2 * pad_x + 4))
    alto1 = f1.getbbox("H")[3]
    alto = circ.height + 4 + alto1 + 10 + alto_cinta + 4
    img = Image.new("RGBA", (ancho, alto), (0, 0, 0, 0))
    img.alpha_composite(circ, ((ancho - circ.width) // 2, 0))
    d = ImageDraw.Draw(img)
    y = circ.height + 2
    _txt_contorno(d, (ancho - w1) / 2, y, t1, f1, BLANCO, trk1, max(2, round(lado / 60)))
    y += alto1 + 10
    x0 = (ancho - w2) / 2 - pad_x
    d.rounded_rectangle([x0, y, x0 + w2 + 2 * pad_x, y + alto_cinta], radius=alto_cinta // 3, fill=PAL["acento"])
    R.dibujar_txt(d, x0 + pad_x, y + (alto_cinta - f2.getbbox("H")[3]) / 2 - 1, t2, f2, PAL["cinta_texto"], trk2)
    return img


def pegar_con_sombra(lienzo, capa, pos, radio=6, alfa=150):
    sombra = Image.new("RGBA", lienzo.size, (0, 0, 0, 0))
    sombra.paste(Image.new("RGBA", capa.size, (0, 0, 0, alfa)), (pos[0] + 3, pos[1] + 5), capa.split()[3])
    lienzo = Image.alpha_composite(lienzo, sombra.filter(ImageFilter.GaussianBlur(radio)))
    lienzo.alpha_composite(capa, pos)
    return lienzo


# ----------------------------------------------------------------------------- banda

def medidas(titulo, tam_max=52, tam_min=30, ancho=W - 66 - 44):
    """Título lo más grande posible: hasta 3 líneas (4 si la letra ya es pequeña)."""
    R.asegurar_fuentes()
    toks = R.tokens(titulo)
    for tam in range(tam_max, tam_min - 1, -2):
        f = R.fuente("Montserrat.ttf", tam, 720)
        trk = tam * 0.085
        lineas = R.maquetar(toks, f, trk, ancho, 0)
        if len(lineas) <= (3 if tam > 44 else 4):
            break
    alto_linea = int(tam * 1.38)
    banda_alto = 46 + alto_linea * len(lineas) + 32
    return {"tam": tam, "f": f, "trk": trk, "lineas": lineas, "alto_linea": alto_linea,
            "banda_alto": banda_alto, "banda_y": H - banda_alto}


SECCIONES = ("FAMOSOS RD", "INTERNACIONAL", "POLÉMICA", "LUTO")


def _dibujar_banda(lienzo, m, categoria):
    """Banda con la franja de acento, pestaña con la sección y el título (colores de la paleta)."""
    banda_y, banda_alto = m["banda_y"], m["banda_alto"]
    banda = Image.new("RGBA", (W, banda_alto))
    db = ImageDraw.Draw(banda)
    for x in range(W):
        t = x / W
        db.line([(x, 0), (x, banda_alto)],
                fill=tuple(int(PAL["banda_l"][i] * (1 - t) + PAL["banda_r"][i] * t) for i in range(3)) + (255,))
    db.rectangle([0, 0, 34, banda_alto], fill=PAL["acento"] + (255,))
    db.rectangle([34, 0, W, 3], fill=PAL["acento"] + (255,))  # filo arriba de la banda
    lienzo.alpha_composite(banda, (0, banda_y))
    d = ImageDraw.Draw(lienzo)

    fc = R.fuente("Montserrat.ttf", 24, 800)
    cat = (categoria or SECCIONES[0]).upper()
    wc = R.ancho_txt(fc, cat, 2.2)
    tx0, ty0, th, sk = 66, banda_y - 20, 40, 14
    tx1 = tx0 + wc + 70
    d.polygon([(tx0 + sk, ty0), (tx1 + sk, ty0), (tx1, ty0 + th), (tx0, ty0 + th)], fill=PAL["tab_fondo"])
    R.dibujar_txt(d, tx0 + 35 + sk / 2, ty0 + 6, cat, fc, PAL["tab_texto"], 2.2)

    f, trk = m["f"], m["trk"]
    y = banda_y + 44
    for linea in m["lineas"]:
        x = 66
        for j, (w, c, pg) in enumerate(linea):
            if j > 0:
                x += trk if pg else f.getlength(" ") + 2 * trk
            x = R.dibujar_txt(d, x, y, w, f, PAL["resaltado"] if c == AMARILLO else c, trk) - trk
        y += m["alto_linea"]
    return lienzo


# ----------------------------------------------------------------------------- imagen

def render_imagen(foto, titulo, categoria, salida, foco=0.35):
    """Noticia en imagen: la foto arriba y la plantilla de Farándula. foto: ruta o imagen PIL."""
    m = medidas(titulo)
    img = foto if isinstance(foto, Image.Image) else Image.open(foto)
    base = R.cubrir(img.convert("RGB"), W, m["banda_y"] + 20, foco)
    lienzo = Image.new("RGB", (W, H), PAL["fondo"])
    lienzo.paste(base, (0, 0))
    lienzo = lienzo.convert("RGBA")
    # sombra suave arriba para que el logo se lea en fotos claras
    sombra = Image.new("RGBA", (W, 330), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sombra)
    for y in range(330):
        ds.line([(0, y), (W, y)], fill=(0, 0, 0, int(95 * (1 - y / 330) ** 2)))
    lienzo.alpha_composite(sombra, (0, 0))
    lienzo = _dibujar_banda(lienzo, m, categoria)
    lg = logo_farandula(178)
    lienzo = pegar_con_sombra(lienzo, lg, (W - 50 - lg.width, 48))
    lienzo.convert("RGB").save(salida, quality=95)
    return salida


# ----------------------------------------------------------------------------- video

def medidas_video(titulo):
    """En el reel el título es un poco más chico, para dejarle más espacio al video."""
    # el título termina en x=930: más a la derecha lo tapan los botones de me gusta, comentar y compartir
    m = medidas(titulo, tam_max=46, tam_min=28, ancho=W - 66 - 150)
    m["banda_alto"] = 44 + m["alto_linea"] * len(m["lineas"]) + 30
    m["banda_y"] = H - m["banda_alto"]
    return m


def capa_video(titulo, categoria, salida):
    """Todo lo que va encima del video (lo demás transparente). Devuelve banda_y."""
    m = medidas_video(titulo)
    lienzo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    lienzo = _dibujar_banda(lienzo, m, categoria)
    lg = logo_farandula(150)
    # más abajo que en la imagen: arriba Instagram y Facebook ponen su barra encima del reel
    lienzo = pegar_con_sombra(lienzo, lg, (W - 46 - lg.width, 140))
    lienzo.save(salida)
    return m["banda_y"]


# ----------------------------------------------------------------------------- cierre

def tarjeta_siguenos(ruta_png, w=W, h=H, texto="para más farándula"):
    """Cierre del reel: fondo de la paleta, el logo y «SÍGUENOS»."""
    R.asegurar_fuentes()
    img = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=tuple(int(PAL["fondo"][i] * (1 - t) + PAL["banda_r"][i] * t) for i in range(3)) + (255,))
    lg = logo_farandula(min(230, int(w * 0.22)))  # el círculo original mide unos 200 px: más grande se ve borroso
    lg = lg.resize((int(lg.width * 1.25), int(lg.height * 1.25)), Image.LANCZOS)
    y0 = int(h * 0.24)
    img = pegar_con_sombra(img, lg, ((w - lg.width) // 2, y0))
    d = ImageDraw.Draw(img)
    y = y0 + lg.height + 60
    for t, tam, peso, color in (("SÍGUENOS", 118, 900, PAL["resaltado"]), (texto, 52, 700, BLANCO)):
        f = R.fuente("Montserrat.ttf", tam, peso)
        ancho = d.textlength(t, font=f)
        d.text(((w - ancho) / 2, y), t, font=f, fill=color, stroke_width=3 if tam > 100 else 0,
               stroke_fill=(0, 0, 0))
        y += 135 if tam > 100 else 70
    img.convert("RGB").save(ruta_png)
    return ruta_png


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--titulo", required=True)
    p.add_argument("--categoria", default="FARÁNDULA")
    p.add_argument("--foto", required=True)
    p.add_argument("--foco", type=float, default=0.35)
    p.add_argument("--salida", default="noticia.jpg")
    a = p.parse_args()
    print(render_imagen(a.foto, a.titulo, a.categoria, a.salida, a.foco))
