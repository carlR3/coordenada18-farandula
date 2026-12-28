#!/bin/bash
# Una ronda de verdad con las noticias de hoy, SIN publicar ni mandar nada a Telegram. El resultado va a la rama «muestras».
set -o pipefail
python bot_farandula.py --sin-enviar 2>&1 | tee /tmp/ronda.log
mkdir -p /tmp/m && cp /tmp/ronda.log /tmp/m/
for v in salida/reel*.mp4; do
  [ -f "$v" ] || continue
  n=$(basename "$v" .mp4)
  cp "$v" /tmp/m/ ; cp "salida/$n.txt" /tmp/m/ 2>/dev/null
  ffmpeg -y -loglevel error -i "$v" -vf "fps=1/1.8,scale=360:-1,tile=5x3" -frames:v 1 "/tmp/m/hoja_$n.jpg"
done
cp salida/imagen.jpg salida/imagen.txt /tmp/m/ 2>/dev/null
cd /tmp/m && ls -la && git init -q -b muestras && git add -A && git -c user.name=farandula-bot -c user.email=farandula-bot@users.noreply.github.com commit -qm "Muestra" && git push -qf "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}" muestras && echo "muestra guardada"
