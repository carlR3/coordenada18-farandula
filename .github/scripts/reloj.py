#!/usr/bin/env python3
"""El reloj de las rondas de Farándula (ver .github/workflows/farandula.yml).

  reloj.py decidir → "publicar=si/no" y "seguir=si/no": si a esta hora toca hacer una ronda y si la cadena sigue.
  reloj.py espera  → segundos que faltan para la próxima ronda, o "fin" si ya se acabó el día.
"""
import datetime as dt
import os
import sys

RD = dt.timezone(dt.timedelta(hours=-4))   # República Dominicana, sin horario de verano
MINUTO = 47                                # minuto 47: para no chocar con las rondas de Coordenada 18 (:34)
PRIMERA, ULTIMA = 7, 22                    # de 7:47 a. m. a 10:47 p. m.
MADRUGADA = 3                              # un arranque desde las 3 a. m. se queda esperando la primera ronda
MINIMO = 35                                # minutos mínimos entre una ronda y otra
ARCHIVO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "estado", "ultima_ronda.txt")


def ahora():
    fijo = os.getenv("AHORA_PRUEBA", "")   # solo para probar este archivo
    return dt.datetime.fromisoformat(fijo).replace(tzinfo=RD) if fijo else dt.datetime.now(RD)


def en_horario(t):
    """Desde un rato antes de la primera ronda hasta un rato después de la última."""
    return (PRIMERA, MINUTO - 10) <= (t.hour, t.minute) <= (ULTIMA + 1, 15)


def minutos_desde_la_ultima(t):
    try:
        with open(ARCHIVO, encoding="utf-8") as f:
            u = dt.datetime.fromisoformat(f.read().strip().replace("Z", "+00:00"))
        return (t - u).total_seconds() / 60
    except (OSError, ValueError):
        return 10 ** 6


def espera(t):
    """Segundos hasta el próximo :47 dentro del horario; None si hoy ya no quedan rondas."""
    p = t.replace(minute=MINUTO, second=0, microsecond=0)
    if p <= t + dt.timedelta(minutes=5):   # si faltan menos de 5 minutos (o ya pasó), la de la otra hora
        p += dt.timedelta(hours=1)
    if p.hour > ULTIMA or p.date() != t.date():
        return None
    if p.hour < PRIMERA:
        if t.hour < MADRUGADA:
            return None
        p = p.replace(hour=PRIMERA)
    return int((p - t).total_seconds())


def main():
    t = ahora()
    if sys.argv[1] == "espera":
        e = espera(t)
        print("fin" if e is None else e)
        return
    cadena = os.getenv("CADENA") == "si"
    if not cadena:                         # a mano: se hace la ronda y no se encadena nada
        print("publicar=si\nseguir=no")
        return
    publicar = en_horario(t)
    if publicar and os.getenv("EVENTO") == "schedule" and minutos_desde_la_ultima(t) < MINIMO:
        publicar = False                   # ya hubo una hace poco: solo se retoma la cadena
    print(f"publicar={'si' if publicar else 'no'}\nseguir={'si' if espera(t) is not None else 'no'}")


if __name__ == "__main__":
    main()
