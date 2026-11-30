import React from "react";
import { CalculateMetadataFunction, Composition } from "remotion";
import { Reel, ReelProps } from "./Reel";

const FPS = 30;

// Datos de ejemplo para abrir el proyecto en Remotion Studio; el bot manda los reales con --props
const ejemplo: ReelProps = {
  voz: null,
  fotos: [],
  palabras: [],
  gancho: "¡SE ARMÓ EL LÍO!",
  categoria: "FARÁNDULA RD",
  alerta: false,
  cifra: null,
  claves: [],
  musica: true,
  duracion: 6,
  alto: 1350,
  zona: 1080,
};

const calcular: CalculateMetadataFunction<ReelProps> = ({ props }) => {
  const ultima = props.palabras.length ? props.palabras[props.palabras.length - 1].fin : 0;
  const segundos = Math.max(props.duracion || 0, ultima + 1.2, 4);
  return { durationInFrames: Math.ceil(segundos * FPS), height: props.alto || 1350 };
};

export const RemotionRoot: React.FC = () => (
  <Composition
    id="Reel"
    component={Reel}
    durationInFrames={FPS * 18}
    fps={FPS}
    width={1080}
    height={1350}
    defaultProps={ejemplo}
    calculateMetadata={calcular}
  />
);
