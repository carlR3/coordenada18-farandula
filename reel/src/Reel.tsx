import React from "react";
import { loadFont } from "@remotion/fonts";
import { Audio } from "@remotion/media";
import {
  AbsoluteFill,
  Easing,
  Img,
  interpolate,
  random,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

loadFont({ family: "Montserrat", url: staticFile("fonts/Montserrat.ttf"), weight: "100 900" });

// Colores de Coordenada 18 Farándula (los mismos de las láminas)
const NAVY = "rgb(14, 12, 38)"; // noche
const NAVY_2 = "rgb(52, 16, 78)"; // morado
const ROJO = "rgb(232, 28, 120)"; // magenta
const AMARILLO = "rgb(245, 196, 48)";
const BLANCO = "#ffffff";
const FUENTE = "Montserrat, sans-serif";

const FOTO_ALTO = 1500; // zona de la foto nítida, arriba
const SEGMENTO = 2.1; // un cambio de imagen cada ~2 segundos
const GANCHO_SEG = 1.7; // lo que dura el gancho en pantalla

export type Foto = { src: string; fx: number; fy: number; fondo?: string };
export type Palabra = { t: string; ini: number; fin: number };
export type ReelProps = {
  voz: string | null;
  fotos: Foto[];
  palabras: Palabra[];
  gancho: string;
  categoria: string;
  alerta: boolean;
  cifra: { valor: string; texto: string; ini: number } | null;
  claves: string[];
  musica: boolean;
  duracion: number;
};

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

// ------------------------------------------------------------------ cortes de imagen

type Corte = { ini: number; fin: number; foto: number; modo: number };

function cortes(palabras: Palabra[], total: number, nFotos: number): Corte[] {
  const marcas = [0];
  let objetivo = SEGMENTO;
  for (const p of palabras) {
    if (p.ini >= objetivo - 0.25 && p.ini - marcas[marcas.length - 1] >= 1.4) {
      marcas.push(p.ini);
      objetivo = p.ini + SEGMENTO;
    }
  }
  while (marcas.length > 1 && total - marcas[marcas.length - 1] < 1.3) marcas.pop();
  if (total - marcas[marcas.length - 1] > SEGMENTO * 1.6) {
    for (let t = marcas[marcas.length - 1] + SEGMENTO; t < total - 1.3; t += SEGMENTO) marcas.push(t);
  }
  return marcas.map((ini, i) => {
    const fin = i + 1 < marcas.length ? marcas[i + 1] : total;
    const ultimo = i === marcas.length - 1 && i > 0;
    return { ini, fin, foto: ultimo ? 0 : i % nFotos, modo: ultimo ? -1 : i % 5 };
  });
}

const FotoMovida: React.FC<{ foto: Foto; corte: Corte; apretada: boolean; borrosa?: boolean }> = ({
  foto,
  corte,
  apretada,
  borrosa,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const largo = Math.max(1, (corte.fin - corte.ini) * fps);
  const p = interpolate(frame, [0, largo], [0, 1], clamp);
  const base = apretada ? 1.38 : 1.12;
  let escala = base;
  let dx = 0;
  let dy = 0;
  switch (corte.modo) {
    case -1: // cierre: vuelve al encuadre del inicio para que el video empalme al repetirse
      escala = interpolate(p, [0, 1], [1.12, 1.3]);
      break;
    case 0:
      escala = interpolate(p, [0, 1], [base, base + 0.14]);
      break;
    case 1:
      escala = interpolate(p, [0, 1], [base + 0.15, base]);
      break;
    case 2:
      escala = base + 0.1;
      dx = interpolate(p, [0, 1], [4, -4]);
      break;
    case 3:
      escala = base + 0.1;
      dx = interpolate(p, [0, 1], [-4, 4]);
      break;
    default:
      escala = base + 0.1;
      dy = interpolate(p, [0, 1], [3, -3]);
  }
  // golpe de zoom al entrar cada imagen
  const golpe = corte.ini === 0 ? 0.18 : 0.07;
  escala += interpolate(frame, [0, 7], [golpe, 0], { ...clamp, easing: Easing.out(Easing.cubic) });
  const pos = `${(foto.fx * 100).toFixed(1)}% ${(foto.fy * 100).toFixed(1)}%`;
  const listo = borrosa && foto.fondo;
  return (
    <Img
      src={staticFile(listo ? (foto.fondo as string) : foto.src)}
      style={{
        position: "absolute",
        width: "100%",
        height: "100%",
        objectFit: "cover",
        objectPosition: pos,
        transformOrigin: pos,
        scale: String(escala),
        translate: `${dx}% ${dy}%`,
        filter: listo ? undefined : borrosa ? "blur(38px) brightness(0.45) saturate(1.2)" : "contrast(1.06) saturate(1.12)",
      }}
    />
  );
};

const Fondo: React.FC<{ lista: Corte[]; fotos: Foto[]; unaSola: boolean }> = ({ lista, fotos, unaSola }) => {
  const { fps } = useVideoConfig();
  return (
    <>
      {/* fondo borroso de toda la pantalla */}
      <AbsoluteFill>
        {lista.map((c, i) => (
          <Sequence key={`b${i}`} from={Math.round(c.ini * fps)} durationInFrames={Math.max(1, Math.round((c.fin - c.ini) * fps))}>
            <FotoMovida foto={fotos[c.foto]} corte={c} apretada={false} borrosa />
          </Sequence>
        ))}
      </AbsoluteFill>
      {/* foto nítida arriba, que se funde con el fondo */}
      <div
        style={{
          position: "absolute",
          left: 0,
          top: 0,
          width: 1080,
          height: FOTO_ALTO,
          overflow: "hidden",
          maskImage: "linear-gradient(to bottom, black 74%, transparent 100%)",
          WebkitMaskImage: "linear-gradient(to bottom, black 74%, transparent 100%)",
        }}
      >
        {lista.map((c, i) => (
          <Sequence key={`f${i}`} from={Math.round(c.ini * fps)} durationInFrames={Math.max(1, Math.round((c.fin - c.ini) * fps))}>
            <FotoMovida foto={fotos[c.foto]} corte={c} apretada={unaSola && i % 2 === 1} />
          </Sequence>
        ))}
      </div>
      {/* oscurecido arriba y abajo para que se lea el texto */}
      <AbsoluteFill
        style={{
          background:
            "linear-gradient(to bottom, rgba(14,12,38,0.7) 0%, rgba(14,12,38,0) 17%, rgba(14,12,38,0) 48%, rgba(40,10,60,0.6) 64%, rgba(30,8,50,0.9) 82%, rgba(14,12,38,0.95) 100%)",
        }}
      />
    </>
  );
};

// Destello blanco en cada corte
const Destellos: React.FC<{ lista: Corte[] }> = ({ lista }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  let opacidad = 0;
  for (const c of lista) {
    const f0 = Math.round(c.ini * fps);
    const fuerza = c.ini === 0 ? 1 : 0.55;
    opacidad = Math.max(opacidad, interpolate(frame, [f0, f0 + 5], [fuerza, 0], clamp) * (frame >= f0 ? 1 : 0));
  }
  return <AbsoluteFill style={{ backgroundColor: BLANCO, opacity: opacidad }} />;
};

// ------------------------------------------------------------------ elementos fijos

const Barra: React.FC = () => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  return (
    <div style={{ position: "absolute", left: 0, top: 0, width: 1080, height: 14, backgroundColor: "rgba(0,0,0,0.45)" }}>
      <div
        style={{
          height: "100%",
          width: `${interpolate(frame, [0, durationInFrames - 1], [0, 100], clamp)}%`,
          backgroundColor: AMARILLO,
          boxShadow: `0 0 18px ${AMARILLO}`,
        }}
      />
    </div>
  );
};

const Cabecera: React.FC<{ categoria: string; alerta: boolean }> = ({ categoria }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const entra = spring({ frame: frame - 2, fps, config: { damping: 14, stiffness: 160 } });
  return (
    <div
      style={{
        position: "absolute",
        left: 40,
        top: 120,
        display: "flex",
        flexDirection: "column",
        alignItems: "flex-start",
        gap: 14,
        translate: `${interpolate(entra, [0, 1], [-520, 0])}px 0px`,
      }}
    >
      <Img src={staticFile("marca_f18.png")} style={{ height: 120, filter: "drop-shadow(0 6px 14px rgba(0,0,0,0.6))" }} />
      <div
        style={{
          backgroundColor: ROJO,
          color: BLANCO,
          fontFamily: FUENTE,
          fontWeight: 900,
          fontSize: 34,
          letterSpacing: 2.5,
          padding: "6px 22px",
          borderRadius: 40,
          boxShadow: "0 6px 18px rgba(0,0,0,0.45)",
        }}
      >
        {categoria}
      </div>
    </div>
  );
};

// ------------------------------------------------------------------ gancho

const Gancho: React.FC<{ texto: string; fin: number }> = ({ texto, fin }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const ff = Math.round(fin * fps);
  const entra = spring({ frame, fps, config: { damping: 11, stiffness: 220, mass: 0.7 } });
  const sale = interpolate(frame, [ff - 5, ff], [1, 0], clamp);
  const temblor = frame >= 2 && frame < 14 ? (14 - frame) / 12 : 0;
  const tx = (random(`x${frame}`) - 0.5) * 26 * temblor;
  const ty = (random(`y${frame}`) - 0.5) * 26 * temblor;
  const limpio = texto.toUpperCase().trim();
  const tam = limpio.length <= 12 ? 150 : limpio.length <= 20 ? 124 : 104;
  const lineas = partir(limpio, limpio.length <= 12 ? 12 : 14);
  if (frame > ff) return null;
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", paddingBottom: 300 }}>
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 14,
          scale: String(interpolate(entra, [0, 1], [2.6, 1]) * interpolate(sale, [0, 1], [0.7, 1])),
          rotate: "-3deg",
          translate: `${tx}px ${ty}px`,
          opacity: Math.min(interpolate(frame, [0, 2], [0, 1], clamp), sale),
        }}
      >
        {lineas.map((l, i) => (
          <div
            key={i}
            style={{
              backgroundColor: i % 2 === 0 ? AMARILLO : ROJO,
              color: i % 2 === 0 ? NAVY : BLANCO,
              fontFamily: FUENTE,
              fontWeight: 900,
              fontSize: tam,
              lineHeight: 1.02,
              letterSpacing: -2,
              padding: "6px 30px 12px",
              borderRadius: 10,
              boxShadow: "0 14px 40px rgba(0,0,0,0.55)",
              whiteSpace: "nowrap",
            }}
          >
            {l}
          </div>
        ))}
      </div>
    </AbsoluteFill>
  );
};

function partir(texto: string, maximo: number): string[] {
  const out: string[] = [];
  let actual = "";
  for (const w of texto.split(/\s+/)) {
    if (actual && (actual + " " + w).length > maximo) {
      out.push(actual);
      actual = w;
    } else {
      actual = actual ? actual + " " + w : w;
    }
  }
  if (actual) out.push(actual);
  return out.slice(0, 3);
}

// ------------------------------------------------------------------ subtítulos palabra por palabra

type Grupo = { palabras: Palabra[]; ini: number; fin: number };

function agrupar(palabras: Palabra[], desde: number): Grupo[] {
  const grupos: Grupo[] = [];
  let actual: Palabra[] = [];
  const cerrar = () => {
    if (actual.length) grupos.push({ palabras: actual, ini: actual[0].ini, fin: actual[actual.length - 1].fin });
    actual = [];
  };
  for (const p of palabras) {
    if (p.fin <= desde) continue;
    const letras = actual.map((x) => x.t).join(" ").length + p.t.length;
    if (actual.length >= 3 || (actual.length && letras > 17)) cerrar();
    actual.push(p);
    if (/[.,;:!?]$/.test(p.t)) cerrar();
  }
  cerrar();
  for (let i = 0; i < grupos.length; i++) {
    const sig = grupos[i + 1];
    grupos[i].fin = sig ? sig.ini : grupos[i].fin + 0.35;
  }
  return grupos;
}

const esClave = (t: string, claves: string[]) => {
  const n = t.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  return /\d/.test(n) || claves.some((c) => c && n === c.toLowerCase().replace(/[^\p{L}\p{N}]/gu, ""));
};

const Subtitulos: React.FC<{ grupos: Grupo[]; claves: string[] }> = ({ grupos, claves }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const g = grupos.find((x) => t >= x.ini && t < x.fin);
  if (!g) return null;
  const f0 = Math.round(g.ini * fps);
  const pop = spring({ frame: frame - f0, fps, config: { damping: 12, stiffness: 260, mass: 0.6 } });
  return (
    <div
      style={{
        position: "absolute",
        left: 60,
        right: 150,
        top: 1215,
        display: "flex",
        flexWrap: "wrap",
        justifyContent: "center",
        gap: "4px 22px",
        scale: String(interpolate(pop, [0, 1], [0.72, 1])),
        translate: `0px ${interpolate(pop, [0, 1], [26, 0])}px`,
      }}
    >
      {g.palabras.map((p, i) => {
        const sig = g.palabras[i + 1];
        const activa = t >= p.ini - 0.03 && (!sig || t < sig.ini - 0.03);
        const clave = esClave(p.t, claves);
        return (
          <span
            key={i}
            style={{
              fontFamily: FUENTE,
              fontWeight: 900,
              fontSize: 96,
              lineHeight: 1.12,
              textTransform: "uppercase",
              color: clave ? BLANCO : activa ? AMARILLO : BLANCO,
              backgroundColor: clave ? ROJO : "transparent",
              borderRadius: 12,
              padding: clave ? "0 16px" : 0,
              WebkitTextStroke: clave ? "0px" : "9px #000",
              paintOrder: "stroke fill",
              textShadow: clave ? "none" : "0 8px 22px rgba(0,0,0,0.75)",
            }}
          >
            {p.t.replace(/[.,;:]+$/, "")}
          </span>
        );
      })}
    </div>
  );
};

// ------------------------------------------------------------------ cifra grande

const Cifra: React.FC<{ valor: string; texto: string; largo: number }> = ({ valor, texto, largo }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const entra = spring({ frame, fps, config: { damping: 13, stiffness: 170 } });
  const sale = interpolate(frame, [largo - 6, largo], [0, 1], { ...clamp, easing: Easing.in(Easing.cubic) });
  return (
    <AbsoluteFill style={{ alignItems: "center", top: 450 }}>
      <div
        style={{
          translate: `${interpolate(entra, [0, 1], [1150, 0]) - sale * 1150}px 0px`,
          rotate: "-2deg",
          backgroundColor: NAVY,
          border: `6px solid ${ROJO}`,
          borderRadius: 26,
          padding: "18px 56px 26px",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          boxShadow: "0 24px 60px rgba(0,0,0,0.6)",
          maxWidth: 900,
        }}
      >
        <div style={{ fontFamily: FUENTE, fontWeight: 900, fontSize: valor.length > 8 ? 130 : 190, color: AMARILLO, lineHeight: 1.05, letterSpacing: -4 }}>
          {valor}
        </div>
        <div
          style={{
            fontFamily: FUENTE,
            fontWeight: 800,
            fontSize: 48,
            color: BLANCO,
            textTransform: "uppercase",
            textAlign: "center",
            letterSpacing: 1,
          }}
        >
          {texto}
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------ cierre

const Siguenos: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const entra = spring({ frame, fps, config: { damping: 12, stiffness: 200 } });
  return (
    <AbsoluteFill style={{ alignItems: "center", top: 1225 }}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 22,
          backgroundColor: ROJO,
          padding: "14px 40px 14px 18px",
          borderRadius: 80,
          scale: String(entra),
          boxShadow: "0 16px 40px rgba(0,0,0,0.55)",
        }}
      >
        <Img src={staticFile("emblema_f18.png")} style={{ height: 96 }} />
        <div style={{ fontFamily: FUENTE, fontWeight: 900, fontSize: 52, color: BLANCO, letterSpacing: 1 }}>SÍGUENOS</div>
      </div>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------ video completo

export const Reel: React.FC<ReelProps> = (props) => {
  const { fps, durationInFrames } = useVideoConfig();
  const total = durationInFrames / fps;
  const fotos = props.fotos.length ? props.fotos : [{ src: "emblema_f18.png", fx: 0.5, fy: 0.5 }];
  const lista = cortes(props.palabras, total, fotos.length);
  const ganchoFin = props.gancho ? GANCHO_SEG : 0;
  const grupos = agrupar(props.palabras, ganchoFin);
  const ultima = props.palabras.length ? props.palabras[props.palabras.length - 1].fin : total - 1.2;
  const cierreIni = Math.min(ultima + 0.15, total - 0.9);
  const cifraIni = props.cifra ? Math.min(Math.max(props.cifra.ini, ganchoFin + 0.3), cierreIni - 2.4) : 0;
  const cifraLargo = Math.round(2.3 * fps);

  return (
    <AbsoluteFill style={{ backgroundColor: NAVY_2 }}>
      <Fondo lista={lista} fotos={fotos} unaSola={fotos.length === 1} />
      <Destellos lista={lista} />
      <Cabecera categoria={props.categoria} alerta={props.alerta} />
      {props.cifra && cifraIni > 0 ? (
        <Sequence from={Math.round(cifraIni * fps)} durationInFrames={cifraLargo}>
          <Cifra valor={props.cifra.valor} texto={props.cifra.texto} largo={cifraLargo} />
        </Sequence>
      ) : null}
      <Sequence durationInFrames={Math.round(cierreIni * fps)}>
        <Subtitulos grupos={grupos} claves={props.claves} />
      </Sequence>
      <Sequence from={Math.round(cierreIni * fps)}>
        <Siguenos />
      </Sequence>
      {props.gancho ? <Gancho texto={props.gancho} fin={ganchoFin} /> : null}
      <Barra />

      {/* sonido */}
      {props.voz ? <Audio src={staticFile(props.voz)} /> : null}
      {props.musica ? (
        <Audio
          src={staticFile("sfx/pulso.wav")}
          loop
          volume={(f) => 0.11 * interpolate(f, [durationInFrames - 15, durationInFrames - 1], [1, 0], clamp)}
        />
      ) : null}
      <Audio src={staticFile("sfx/impacto.wav")} volume={0.9} />
      {lista.slice(1).map((c, i) => (
        <Sequence key={`w${i}`} from={Math.max(0, Math.round(c.ini * fps) - 4)} durationInFrames={18}>
          <Audio src={staticFile("sfx/whoosh.wav")} volume={0.45} />
        </Sequence>
      ))}
      {props.cifra && cifraIni > 0 ? (
        <Sequence from={Math.round(cifraIni * fps)} durationInFrames={24}>
          <Audio src={staticFile("sfx/ding.wav")} volume={0.55} />
        </Sequence>
      ) : null}
    </AbsoluteFill>
  );
};
