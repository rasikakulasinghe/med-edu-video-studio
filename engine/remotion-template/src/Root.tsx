import React from "react";
import { Composition } from "remotion";
import { MedicalScene, MedicalSceneProps } from "./MedicalScene";

const defaultProps: MedicalSceneProps = {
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
      />
      <Composition
        id="MedicalSceneVertical"
        component={MedicalScene}
        durationInFrames={180}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={defaultProps}
      />
    </>
  );
};
