#!/usr/bin/env node
// Deterministic frame-exact headless Chrome renderer for Three.js 3D anatomy scenes.
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";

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
const brandPath = path.join(projectDir, "brand.json");
const brand = fs.existsSync(brandPath) ? JSON.parse(fs.readFileSync(brandPath, "utf8")) : null;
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

fs.mkdirSync(path.dirname(outPath), { recursive: true });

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

let meshUrl = null;
let meshBase64 = null;
if (scene.asset_path && /\.(glb|gltf)$/i.test(scene.asset_path)) {
  const absMesh = path.resolve(projectDir, scene.asset_path);
  if (fs.existsSync(absMesh)) {
    meshUrl = pathToFileURL(absMesh).href;
    if (/\.glb$/i.test(absMesh) && fs.statSync(absMesh).size <= 64 * 1024 * 1024) {
      meshBase64 = fs.readFileSync(absMesh).toString("base64");
    }
  }
}

const preset = inferAnatomyPreset(scene, project);
const browser = await chromium.launch({
  headless: true,
  args: [
    "--use-gl=angle",
    "--use-angle=swiftshader",
    "--enable-webgl",
    "--ignore-gpu-blocklist",
    "--allow-file-access-from-files",
  ],
});

try {
  const page = await browser.newPage({ viewport: { width, height } });
  await page.goto(pathToFileURL(path.join(__dirname, "anatomy_viewer.html")).href);

  await page.evaluate(
    (cfg) => window.loadAnatomyScene(cfg),
    {
      title: scene.title,
      engine: scene.engine_override || "3D ANATOMY",
      meshUrl,
      meshBase64,
      preset,
      bgColor: brand?.palette?.background || "#07090d",
      accentColor: brand?.palette?.accent_primary || "#22d3ee",
      textColor: brand?.palette?.text_primary || "#f8fafc",
    }
  );

  if (stillOnly) {
    await page.evaluate(() => window.seekFrame(1, 3));
    await page.screenshot({ path: outPath });
    process.exitCode = 0;
  } else {
    // Stream PNG frames directly into FFmpeg stdin (zero temp disk I/O + overlapped encoding)
    const ff = spawn(
      "ffmpeg",
      [
        "-y", "-v", "error",
        "-f", "image2pipe", "-vcodec", "png", "-framerate", String(fps), "-i", "-",
        "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p", "-crf", "18",
        "-r", String(fps), "-an", outPath,
      ],
      { stdio: ["pipe", "inherit", "inherit"] }
    );

    const ffDone = new Promise((resolve, reject) => {
      ff.on("error", reject);
      ff.on("close", (code) => resolve(code ?? 0));
    });

    for (let f = 0; f < totalFrames; f++) {
      await page.evaluate(({ frame, total }) => window.seekFrame(frame, total), { frame: f, total: totalFrames });
      const buf = await page.screenshot({ type: "png" });
      if (!ff.stdin.write(buf)) {
        await new Promise((r) => ff.stdin.once("drain", r));
      }
    }
    ff.stdin.end();
    const exitCode = await ffDone;
    process.exitCode = exitCode;
  }
} finally {
  await browser.close();
}
