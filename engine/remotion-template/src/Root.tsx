import React from "react";
import { Composition } from "remotion";
import { MedicalScene, MedicalSceneProps } from "./MedicalScene";

const defaultProps: MedicalSceneProps = {
  sceneId: "S01",
  title: "Postgraduate Medical Mechanism",
  chapter: "Pathophysiology",
  onScreenText: "Progressive clinical visualization",
  callouts: ["Hemodynamic Load", "Receptor Signaling", "Clinical Outcome"],
  citationTag: "Clinical Guideline",
  accentColor: "#38BDF8",
  secondaryAccent: "#F59E0B",
  bgColor: "#0B1220",
  surfaceColor: "#131F33",
  textColor: "#F1F5F9",
  institution: "Postgraduate Medical Education",
  durationSec: 6,
  fps: 30,
};

const computeSceneMetadata = (
  props: MedicalSceneProps,
  defaultWidth: number,
  defaultHeight: number
) => {
  const fps = props.fps && props.fps > 0 ? Math.round(props.fps) : 30;
  const durationSec = props.durationSec && props.durationSec > 0 ? props.durationSec : 6;
  return {
    durationInFrames: Math.max(1, Math.round(durationSec * fps)),
    fps,
    width: props.width && props.width > 0 ? Math.round(props.width) : defaultWidth,
    height: props.height && props.height > 0 ? Math.round(props.height) : defaultHeight,
  };
};

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="MedicalScene"
        component={MedicalScene}
        durationInFrames={180}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={defaultProps}
        calculateMetadata={({ props }) => computeSceneMetadata(props, 1920, 1080)}
      />
      <Composition
        id="MedicalSceneVertical"
        component={MedicalScene}
        durationInFrames={180}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={defaultProps}
        calculateMetadata={({ props }) => computeSceneMetadata(props, 1080, 1920)}
      />
      <Composition
        id="MedicalSceneSquare"
        component={MedicalScene}
        durationInFrames={180}
        fps={30}
        width={1080}
        height={1080}
        defaultProps={defaultProps}
        calculateMetadata={({ props }) => computeSceneMetadata(props, 1080, 1080)}
      />
    </>
  );
};
