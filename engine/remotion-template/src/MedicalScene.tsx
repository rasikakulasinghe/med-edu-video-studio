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
  const isSquare = Math.abs(width - height) <= 4;
  // Scale typography and safe margins proportionally across 720p, 1080p, and 4K
  const s = Math.min(width, height) / 1080;
  const px = (val: number) => Math.round(val * s);

  const padX = px(isVertical ? 64 : isSquare ? 68 : 84);
  const padTop = px(isVertical ? 220 : isSquare ? 68 : 72);
  const padBottom = px(isVertical ? 280 : isSquare ? 72 : 84);

  const headerEnter = spring({ frame, fps, config: { damping: 18, stiffness: 120 } });
  const headerY = interpolate(headerEnter, [0, 1], [px(28), 0]);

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
          borderRadius: px(24),
          border: `1px solid ${gridColor}`,
          borderTop: `${Math.max(4, px(8))}px solid ${accentColor}`,
          padding: px(isVertical || isSquare ? 36 : 48),
          transform: `translateY(${headerY}px)`,
          opacity: headerEnter,
          boxShadow: `0 ${px(24)}px ${px(60)}px rgba(0,0,0,0.22)`,
          flex: 1,
          overflow: "hidden",
          display: "flex",
          flexDirection: "column",
          gap: px(20),
        }}
      >
        <div
          style={{
            fontSize: px(22),
            fontWeight: 700,
            letterSpacing: 1.6 * s,
            color: accentColor,
            textTransform: "uppercase",
          }}
        >
          {sceneId ? `${chapter} · ${sceneId}` : chapter}
        </div>
        <div style={{ fontSize: px(isVertical || isSquare ? 46 : 54), fontWeight: 700, lineHeight: 1.15 }}>
          {title}
        </div>
        {onScreenText ? (
          <div style={{ fontSize: px(isVertical || isSquare ? 28 : 32), lineHeight: 1.45, opacity: 0.9 }}>
            {onScreenText}
          </div>
        ) : null}

        <div style={{ display: "flex", flexDirection: "column", gap: px(14), marginTop: px(10) }}>
          {callouts.slice(0, 6).map((item, idx) => {
            const delay = Math.round(fps * (0.45 + idx * 0.4));
            const prog = spring({ frame: Math.max(0, frame - delay), fps, config: { damping: 16 } });
            const tx = interpolate(prog, [0, 1], [-px(32), 0]);
            return (
              <div
                key={idx}
                style={{
                  opacity: prog,
                  transform: `translateX(${tx}px)`,
                  borderLeft: `${Math.max(3, px(6))}px solid ${idx % 2 === 0 ? accentColor : secondaryAccent}`,
                  backgroundColor: surfaceAltColor,
                  borderRadius: px(12),
                  padding: `${px(14)}px ${px(22)}px`,
                  fontSize: px(isVertical || isSquare ? 26 : 30),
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
            paddingTop: px(18),
            borderTop: `1px solid ${gridColor}`,
            display: "flex",
            justifyContent: "space-between",
            fontSize: px(22),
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
