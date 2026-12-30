import React, { useLayoutEffect, useRef, useState } from "react";
import { AbsoluteFill, cancelRender, continueRender, delayRender, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { FONT } from "./fonts";
import { Graphic, GraphicData, Theme } from "./Graphic";

export type MedicalSceneProps = {
  sceneId?: string;
  title: string;
  chapter?: string;
  onScreenText?: string;
  callouts?: string[];
  graphic?: GraphicData | null;
  citationTag?: string;
  disclaimer?: string;
  captionBand?: number;
  accentColor?: string;
  secondaryAccent?: string;
  bgColor?: string;
  surfaceColor?: string;
  surfaceAltColor?: string;
  gridColor?: string;
  textColor?: string;
  secondaryText?: string;
  alertColor?: string;
  positiveColor?: string;
  series?: string[];
  institution?: string;
  durationSec?: number;
  fps?: number;
  width?: number;
  height?: number;
};

export const MedicalScene: React.FC<MedicalSceneProps> = ({
  sceneId = "",
  title,
  chapter = "",
  onScreenText = "",
  callouts = [],
  graphic = null,
  citationTag = "",
  disclaimer = "",
  captionBand = 0,
  accentColor = "#38BDF8",
  secondaryAccent = "#F59E0B",
  bgColor = "#0B1220",
  surfaceColor = "#131F33",
  surfaceAltColor = "#1B2B45",
  gridColor = "#263652",
  textColor = "#F1F5F9",
  secondaryText = "#CBD5E1",
  alertColor = "#F87171",
  positiveColor = "#34D399",
  series = ["#38BDF8", "#F59E0B", "#34D399", "#C084FC"],
  institution = "",
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const vertical = height > width, wide = width > height * 1.2;
  const s = Math.min(width, height) / 1080;
  // Text shrinks a little when it does not fit. If it still does not fit, the render stops: nothing is ever cut off silently.
  const [k, setK] = useState(1);
  const [box, setBox] = useState<{ w: number; h: number } | null>(null);
  const [wait] = useState(() => delayRender("Fitting the text"));
  const card = useRef<HTMLDivElement>(null), area = useRef<HTMLDivElement>(null);
  const px = (v: number) => Math.round(v * s), tx = (v: number) => v * s * k;

  useLayoutEffect(() => {
    let live = true;
    document.fonts.ready.then(() => {
      if (!live || !card.current) return;
      if (area.current) {
        const w = area.current.clientWidth, h = area.current.clientHeight;
        if (!box || box.w !== w || box.h !== h) return setBox({ w, h });
      }
      const boxes = [card.current, ...Array.from(card.current.querySelectorAll<HTMLElement>("[data-fit]"))];
      const over = boxes.find((n) => n.clientHeight > 0 && (n.scrollHeight > n.clientHeight + 2 || n.scrollWidth > n.clientWidth + 2));
      // Words inside a drawing have no box of their own, so they are compared with the drawing.
      const room = area.current?.getBoundingClientRect();
      const cut = room && Array.from(area.current!.querySelectorAll<SVGTextElement>("svg text")).find((n) => {
        const r = n.getBoundingClientRect();
        return r.width > 0 && (r.left < room.left - 3 || r.right > room.right + 3 || r.top < room.top - 3 || r.bottom > room.bottom + 3);
      });
      const small = area.current && box && box.h < height * 0.3;
      if (!over && !cut && !small) return continueRender(wait);
      if (k > 0.68) return setK(k - 0.04);
      cancelRender(new Error(`Scene ${sceneId}: the text does not fit on the slide${over || cut ? ` ("${((over || cut)!.textContent || "").slice(0, 60)}")` : ""}. Shorten it or split the scene.`));
    });
    return () => { live = false; };
  }, [k, box, wait, sceneId, height]);

  const enter = spring({ frame, fps, config: { damping: 18, stiffness: 120 } });
  const theme: Theme = { text: textColor, soft: secondaryText, grid: gridColor, surface: surfaceColor, box: surfaceAltColor, accent: accentColor, alert: alertColor, positive: positiveColor, series };
  const padBottom = Math.max(px(vertical ? 280 : 48), captionBand + px(16));
  const chips = callouts.map((item, i) => {
    const at = Math.min(fps * (0.45 + i * 0.4), durationInFrames * (0.15 + (0.4 * i) / Math.max(1, callouts.length)));
    const p = spring({ frame: Math.max(0, frame - Math.round(at)), fps, config: { damping: 16 } });
    return (
      <div key={i} style={{ opacity: p, transform: `translateX(${interpolate(p, [0, 1], [-px(32), 0])}px)`, borderLeft: `${Math.max(3, px(6))}px solid ${i % 2 ? secondaryAccent : accentColor}`, backgroundColor: surfaceAltColor, borderRadius: px(12), padding: `${tx(12)}px ${tx(20)}px`, fontSize: tx(graphic ? 24 : 30), lineHeight: 1.3, fontWeight: 700, overflowWrap: "break-word" }}>
        {item}
      </div>
    );
  });

  return (
    <AbsoluteFill style={{ backgroundColor: bgColor, color: textColor, fontFamily: FONT, padding: `${px(vertical ? 220 : 48)}px ${px(vertical ? 64 : 64)}px ${padBottom}px`, display: "flex", flexDirection: "column" }}>
      <div ref={card} style={{ backgroundColor: surfaceColor, borderRadius: px(24), border: `1px solid ${gridColor}`, borderTop: `${Math.max(4, px(8))}px solid ${accentColor}`, padding: px(vertical || !wide ? 34 : 40), opacity: enter, flex: 1, minHeight: 0, display: "flex", flexDirection: "column", gap: tx(14) }}>
        {chapter ? <div style={{ fontSize: tx(22), fontWeight: 700, letterSpacing: 1.4 * s, color: accentColor }}>{chapter.toUpperCase()}</div> : null}
        <div style={{ fontSize: tx(graphic ? 42 : wide ? 54 : 46), fontWeight: 700, lineHeight: 1.2, overflowWrap: "break-word" }}>{title}</div>
        {onScreenText ? <div style={{ fontSize: tx(graphic ? 26 : wide ? 32 : 28), lineHeight: 1.4, color: secondaryText, overflowWrap: "break-word" }}>{onScreenText}</div> : null}
        {graphic ? (
          <div style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: wide ? "row" : "column", gap: px(28) }}>
            <div ref={area} style={{ flex: 1, minWidth: 0, minHeight: 0, position: "relative" }}>
              <div style={{ position: "absolute", inset: 0 }}>
                {box ? <Graphic graphic={graphic} w={box.w} h={box.h} fs={tx(vertical ? 27 : 25)} t={frame / Math.max(1, durationInFrames - 1)} c={theme} /> : null}
              </div>
            </div>
            {chips.length ? <div style={{ width: wide ? "24%" : "100%", display: "flex", flexDirection: "column", gap: tx(12) }}>{chips}</div> : null}
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: tx(14), marginTop: px(10) }}>{chips}</div>
        )}
        <div style={{ marginTop: "auto", paddingTop: px(12), borderTop: `1px solid ${gridColor}`, display: "flex", flexWrap: "wrap", columnGap: px(32), justifyContent: "space-between", fontSize: tx(20), color: secondaryText }}>
          {citationTag ? <span style={{ color: textColor }}>Source: {citationTag}</span> : null}
          {disclaimer ? <span>{disclaimer}</span> : null}
          {institution ? <span>{institution}</span> : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
