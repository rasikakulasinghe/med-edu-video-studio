import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";

export interface MedicalSceneProps {
  sceneId?: string;
  title: string;
  chapter?: string;
  onScreenText?: string;
  callouts?: string[];
  citationTag?: string;
  accentColor?: string;
  secondaryAccent?: string;
  bgColor?: string;
  surfaceColor?: string;
  surfaceAltColor?: string;
  gridColor?: string;
  textColor?: string;
  institution?: string;
  durationSec?: number;
  fps?: number;
  width?: number;
  height?: number;
}

export const MedicalScene: React.FC<MedicalSceneProps> = ({
  sceneId = "",
  title,
  chapter = "CLINICAL MECHANISM",
  onScreenText = "",
  callouts = [],
  citationTag = "",
  accentColor = "#38BDF8",
  secondaryAccent = "#F59E0B",
  bgColor = "#0B1220",
  surfaceColor = "#131F33",
  surfaceAltColor = "#1B2B45",
  gridColor = "#263652",
  textColor = "#F1F5F9",
  institution = "Postgraduate Medical Education",
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isVertical = height > width;
  const padX = isVertical ? 64 : 84;
  const padTop = isVertical ? 220 : 72;
  const padBottom = isVertical ? 280 : 84;

  const headerEnter = spring({ frame, fps, config: { damping: 18, stiffness: 120 } });
  const headerY = interpolate(headerEnter, [0, 1], [28, 0]);

  return (
    <AbsoluteFill
      style={{
        backgroundColor: bgColor,
        color: textColor,
        fontFamily: "Inter, -apple-system, BlinkMacSystemFont, sans-serif",
        padding: `${padTop}px ${padX}px ${padBottom}px ${padX}px`,
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
      }}
    >
      <div
        style={{
          backgroundColor: surfaceColor,
          borderRadius: 24,
          border: `1px solid ${gridColor}`,
          borderTop: `8px solid ${accentColor}`,
          padding: isVertical ? 36 : 48,
          transform: `translateY(${headerY}px)`,
          opacity: headerEnter,
          boxShadow: "0 24px 60px rgba(0,0,0,0.22)",
          flex: 1,
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
          gap: 24,
        }}
      >
        <div style={{ fontSize: 22, fontWeight: 700, letterSpacing: 1.6, color: accentColor, textTransform: "uppercase" }}>
          {sceneId ? `${chapter} · ${sceneId}` : chapter}
        </div>
        <div style={{ fontSize: isVertical ? 48 : 54, fontWeight: 700, lineHeight: 1.15 }}>{title}</div>
        {onScreenText ? (
          <div style={{ fontSize: isVertical ? 30 : 32, lineHeight: 1.45, opacity: 0.9 }}>{onScreenText}</div>
        ) : null}

        <div style={{ display: "flex", flexDirection: "column", gap: 16, marginTop: 12 }}>
          {callouts.slice(0, 6).map((item, idx) => {
            const delay = Math.round(fps * (0.45 + idx * 0.4));
            const prog = spring({ frame: Math.max(0, frame - delay), fps, config: { damping: 16 } });
            const tx = interpolate(prog, [0, 1], [-32, 0]);
            return (
              <div
                key={idx}
                style={{
                  opacity: prog,
                  transform: `translateX(${tx}px)`,
                  borderLeft: `6px solid ${idx % 2 === 0 ? accentColor : secondaryAccent}`,
                  backgroundColor: surfaceAltColor,
                  borderRadius: 12,
                  padding: "16px 24px",
                  fontSize: isVertical ? 28 : 30,
                  fontWeight: 600,
                }}
              >
                {item}
              </div>
            );
          })}
        </div>

        <div
          style={{
            marginTop: "auto",
            paddingTop: 20,
            borderTop: `1px solid ${gridColor}`,
            display: "flex",
            justifyContent: "space-between",
            fontSize: 22,
            opacity: 0.82,
          }}
        >
          <span>{institution}</span>
          {citationTag ? <span style={{ color: secondaryAccent }}>Ref: {citationTag}</span> : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
