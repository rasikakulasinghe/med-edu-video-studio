#!/usr/bin/env node
// Deterministic frame-exact headless Chrome renderer for Three.js 3D anatomy scenes.
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const getArg = (flag, def = "") => {
  const idx = args.indexOf(flag);
  return idx >= 0 && idx + 1 < args.length ? args[idx + 1] : def;
};

const projectDir = path.resolve(getArg("--project"));
const sceneId = getArg("--scene");
const outPath = path.resolve(getArg("--out"));
const stillOnly = args.includes("--still");

const project = JSON.parse(fs.readFileSync(path.join(projectDir, "project.json"), "utf8"));
const sb = JSON.parse(fs.readFileSync(path.join(projectDir, "storyboard.json"), "utf8"));
const scene = sb.scenes.find((s) => s.scene_id === sceneId);
if (!scene) {
  console.error(`Scene ${sceneId} not found.`);
  process.exit(2);
}

const { chromium } = await import("playwright");
const width = project.video.width;
const height = project.video.height;
const fps = project.video.fps;
const totalFrames = stillOnly ? 1 : Math.max(1, Math.round(scene.duration_sec * fps));

const framesDir = path.join(projectDir, "build", `frames_${sceneId}`);
fs.mkdirSync(framesDir, { recursive: true });

const browser = await chromium.launch({
  headless: true,
  args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"],
});
const page = await browser.newPage({ viewport: { width, height } });
await page.goto(`file://${path.join(__dirname, "anatomy_viewer.html")}`);

const meshUrl = scene.asset_path && /\.(glb|gltf)$/i.test(scene.asset_path)
  ? `file://${path.resolve(projectDir, scene.asset_path)}`
  : null;

function inferAnatomyPreset(sc, proj) {
  if (sc.anatomy_preset) return sc.anatomy_preset;
  const haystack = `${sc.title || ""} ${sc.visual_directive || ""} ${proj.clinical?.specialty || ""}`.toLowerCase();
  if (/(heart|cardiac|aortic|mitral|ventric|coronary|myocard)/.test(haystack)) return "heart";
  if (/(artery|vein|vascular|lumen|plaque|athero|endothel|stenosis)/.test(haystack)) return "vessel";
  if (/(biliary|calot|gallbladder|cystic|hepatic|liver|cholecyst)/.test(haystack)) return "biliary";
  if (/(brain|cerebr|cortex|stroke|circle of willis|neuro|brainstem)/.test(haystack)) return "brain";
  if (/(kidney|renal|nephron|glomerul|ureter)/.test(haystack)) return "kidney";
  if (/(lung|pulmon|bronch|trachea|alveol|thorac)/.test(haystack)) return "lung";
  if (/(synap|neuron|axon|receptor|neurotransmitt|action potential)/.test(haystack)) return "synapse";
  return "cell";
}

const preset = inferAnatomyPreset(scene, project);

await page.evaluate(
  (cfg) => window.loadAnatomyScene(cfg),
  { title: scene.title, engine: scene.engine_override || "3D ANATOMY", meshUrl, preset }
);

if (stillOnly) {
  await page.evaluate(() => window.seekFrame(1, 3));
  await page.screenshot({ path: outPath });
  await browser.close();
  process.exit(0);
}

for (let f = 0; f < totalFrames; f++) {
  await page.evaluate(({ frame, total }) => window.seekFrame(frame, total), { frame: f, total: totalFrames });
  const fp = path.join(framesDir, `frame_${String(f).padStart(5, "0")}.png`);
  await page.screenshot({ path: fp });
}
await browser.close();

const enc = spawnSync(
  "ffmpeg",
  ["-y", "-v", "error", "-framerate", String(fps), "-i", path.join(framesDir, "frame_%05d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", outPath],
  { stdio: "inherit" }
);
fs.rmSync(framesDir, { recursive: true, force: true });
process.exit(enc.status ?? 0);
