#!/usr/bin/env node
// Deterministic frame-exact headless Chrome renderer for Three.js 3D anatomy scenes.
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { spawn } from "node:child_process";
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

const mimeTypes = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".glb": "model/gltf-binary",
  ".gltf": "model/gltf+json",
  ".bin": "application/octet-stream",
  ".png": "image/png",
  ".jpg": "image/jpeg",
};

const server = http.createServer((req, res) => {
  const urlPath = decodeURIComponent((req.url || "/").split("?")[0]);
  const isProj = urlPath.startsWith("/project/");
  const resolvedBase = path.resolve(isProj ? projectDir : __dirname);
  const rel = isProj ? urlPath.slice("/project/".length) : urlPath.replace(/^\/+/, "");
  const filePath = path.resolve(resolvedBase, rel);
  const insideBase = filePath === resolvedBase || filePath.startsWith(resolvedBase + path.sep);
  if (!insideBase || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
    res.writeHead(404);
    res.end("Not found");
    return;
  }
  const ext = path.extname(filePath).toLowerCase();
  res.writeHead(200, {
    "Content-Type": mimeTypes[ext] || "application/octet-stream",
    Connection: "close",
  });
  fs.createReadStream(filePath).pipe(res);
});

await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const { port } = server.address();
const baseUrl = `http://127.0.0.1:${port}`;

let meshUrl = null;
let meshBase64 = null;
if (scene.asset_path && /\.(glb|gltf)$/i.test(scene.asset_path)) {
  const absMesh = path.resolve(projectDir, scene.asset_path);
  if (fs.existsSync(absMesh)) {
    const relMesh = path.relative(projectDir, absMesh).replace(/\\/g, "/");
    if (!relMesh.startsWith("..") && !path.isAbsolute(relMesh)) {
      meshUrl = `${baseUrl}/project/${relMesh.split("/").map(encodeURIComponent).join("/")}`;
    }
    if (/\.glb$/i.test(absMesh) && fs.statSync(absMesh).size <= 64 * 1024 * 1024) {
      meshBase64 = fs.readFileSync(absMesh).toString("base64");
    }
  }
}

const preset = inferAnatomyPreset(scene, project);
const launchArgs = [
  "--use-gl=angle",
  "--use-angle=swiftshader",
  "--enable-webgl",
  "--ignore-gpu-blocklist",
];
let browser;
let exitCode = 0;
try {
  try {
    browser = await chromium.launch({ headless: true, args: launchArgs });
  } catch {
    try {
      browser = await chromium.launch({ channel: "chrome", headless: true, args: launchArgs });
    } catch {
      browser = await chromium.launch({ channel: "msedge", headless: true, args: launchArgs });
    }
  }

  const page = await browser.newPage({ viewport: { width, height } });
  await page.goto(`${baseUrl}/anatomy_viewer.html`, { waitUntil: "networkidle" });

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
    exitCode = 0;
  } else {
    // Stream PNG frames directly into FFmpeg stdin (zero temp disk I/O + overlapped encoding)
    const ff = spawn(
      "ffmpeg",
      [
        "-y", "-v", "error",
        "-f", "image2pipe", "-vcodec", "png", "-framerate", String(fps), "-i", "-",
        "-vf", "setsar=1,format=yuv420p",
        "-c:v", "libx264", "-profile:v", "high", "-preset", "fast", "-pix_fmt", "yuv420p", "-crf", "18",
        "-r", String(fps), "-g", String(Math.max(1, fps)),
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-movflags", "+faststart", "-an", outPath,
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
    exitCode = await ffDone;
  }
} finally {
  if (browser) {
    await Promise.race([
      browser.close().catch(() => {}),
      new Promise((resolve) => setTimeout(resolve, 5000)),
    ]);
  }
  server.closeAllConnections?.();
  server.close();
  server.unref();
}
process.exit(exitCode);
