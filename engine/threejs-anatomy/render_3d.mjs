#!/usr/bin/env node
// Deterministic frame-exact headless Chrome renderer for Three.js 3D anatomy scenes.
// Supports single-scene (--project <P> --scene S01 --out <path> [--still]) and
// multi-scene batch mode (--project <P> --batch <manifest.json>) reusing one browser session.
import crypto from "node:crypto";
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
const batchPath = getArg("--batch");
const singleSceneId = getArg("--scene");
const singleOutPath = getArg("--out") ? path.resolve(getArg("--out")) : "";
const singleStill = args.includes("--still");

const project = JSON.parse(fs.readFileSync(path.join(projectDir, "project.json"), "utf8"));
const sb = JSON.parse(fs.readFileSync(path.join(projectDir, "storyboard.json"), "utf8"));
const brandPath = path.join(projectDir, "brand.json");
const brand = fs.existsSync(brandPath) ? JSON.parse(fs.readFileSync(brandPath, "utf8")) : null;

let jobs = [];
if (batchPath) {
  const manifest = JSON.parse(fs.readFileSync(path.resolve(batchPath), "utf8"));
  jobs = Array.isArray(manifest.jobs) ? manifest.jobs : [];
} else {
  jobs = [{ scene_id: singleSceneId, out_path: singleOutPath, still: singleStill }];
}

if (jobs.length === 0) {
  console.error("No render jobs supplied.");
  process.exit(2);
}

const { chromium } = await import("playwright");
const width = project.video.width;
const height = project.video.height;
const fps = project.video.fps;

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
  ".obj": "text/plain; charset=utf-8",
  ".mtl": "text/plain; charset=utf-8",
  ".bin": "application/octet-stream",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
};

// Per-run 128-bit auth token + realpath symlink containment guard
const sessionToken = crypto.randomBytes(16).toString("hex");
const realEngineDir = fs.realpathSync(__dirname);
const realProjectDir = fs.realpathSync(projectDir);

const server = http.createServer((req, res) => {
  let rawPath;
  try {
    rawPath = decodeURIComponent((req.url || "/").split("?")[0]);
  } catch {
    res.writeHead(400);
    res.end("Bad Request");
    return;
  }

  const prefix = `/${sessionToken}/`;
  if (!rawPath.startsWith(prefix)) {
    res.writeHead(403);
    res.end("Forbidden");
    return;
  }

  const urlPath = rawPath.slice(prefix.length);
  const isProj = urlPath.startsWith("project/");
  const resolvedBase = isProj ? realProjectDir : realEngineDir;
  const rel = isProj ? urlPath.slice("project/".length) : urlPath.replace(/^\/+/, "");
  const candidatePath = path.resolve(resolvedBase, rel);

  let realTarget;
  try {
    realTarget = fs.realpathSync(candidatePath);
  } catch {
    res.writeHead(404);
    res.end("Not found");
    return;
  }

  const insideBase = realTarget === resolvedBase || realTarget.startsWith(resolvedBase + path.sep);
  if (!insideBase || fs.statSync(realTarget).isDirectory()) {
    res.writeHead(403);
    res.end("Forbidden");
    return;
  }

  const ext = path.extname(realTarget).toLowerCase();
  res.writeHead(200, {
    "Content-Type": mimeTypes[ext] || "application/octet-stream",
    Connection: "close",
  });
  fs.createReadStream(realTarget).pipe(res);
});

await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const { port } = server.address();
const baseUrl = `http://127.0.0.1:${port}/${sessionToken}`;

function projectFileToUrl(absFile) {
  let realFile;
  try {
    realFile = fs.realpathSync(absFile);
  } catch {
    return null;
  }
  if (!(realFile === realProjectDir || realFile.startsWith(realProjectDir + path.sep))) {
    return null;
  }
  const rel = path.relative(realProjectDir, realFile).replace(/\\/g, "/");
  return `${baseUrl}/project/${rel.split("/").map(encodeURIComponent).join("/")}`;
}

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

  for (const job of jobs) {
    const scene = sb.scenes.find((s) => s.scene_id === job.scene_id);
    if (!scene) {
      console.error(`Scene ${job.scene_id} not found.`);
      exitCode = 2;
      break;
    }
    const outPath = path.resolve(job.out_path);
    const stillOnly = Boolean(job.still);
    fs.mkdirSync(path.dirname(outPath), { recursive: true });

    let meshUrl = null;
    let mtlUrl = null;
    if (scene.asset_path && /\.(glb|gltf|obj)$/i.test(scene.asset_path)) {
      const absMesh = path.resolve(projectDir, scene.asset_path);
      if (fs.existsSync(absMesh)) {
        meshUrl = projectFileToUrl(absMesh);
        if (/\.obj$/i.test(absMesh)) {
          const candMtl = absMesh.replace(/\.obj$/i, ".mtl");
          if (fs.existsSync(candMtl)) {
            mtlUrl = projectFileToUrl(candMtl);
          }
        }
      }
    }

    let customSceneUrl = null;
    const customRel = scene.custom_scene_script || `scenes/${scene.scene_id}.mjs`;
    const customAbs = path.resolve(projectDir, customRel);
    if (/\.(m?js)$/i.test(customAbs) && fs.existsSync(customAbs)) {
      customSceneUrl = projectFileToUrl(customAbs);
    }

    const preset = inferAnatomyPreset(scene, project);
    const showCit = project.clinical?.show_on_screen_citations !== false;

    await page.evaluate(
      (cfg) => window.loadAnatomyScene(cfg),
      {
        title: scene.title,
        engine: scene.engine_override || "3D ANATOMY",
        meshUrl,
        mtlUrl,
        customSceneUrl,
        preset,
        width,
        height,
        aspectRatio: project.video.aspect_ratio || "16:9",
        callouts: scene.callouts || [],
        citationTag: showCit ? (scene.citation_tag || "") : "",
        camera: scene.camera || null,
        cutaway: scene.cutaway || { enabled: false },
        motion: scene.motion || "orbit",
        modelRotation: scene.model_rotation || null,
        preserveScale: Boolean(scene.preserve_scale),
        scaleFactor: typeof scene.scale_factor === "number" ? scene.scale_factor : null,
        scaleBar: scene.scale_bar || null,
        bgColor: brand?.palette?.background || "#07090d",
        accentColor: brand?.palette?.accent_primary || "#22d3ee",
        secondaryAccent: brand?.palette?.accent_secondary || "#facc15",
        textColor: brand?.palette?.text_primary || "#f8fafc",
      }
    );

    if (stillOnly) {
      await page.evaluate(() => window.seekFrame(1, 3));
      await page.screenshot({ path: outPath });
    } else {
      const totalFrames = Math.max(1, Math.round(scene.duration_sec * fps));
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
      const ffCode = await ffDone;
      if (ffCode !== 0) {
        exitCode = ffCode;
        break;
      }
    }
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
