#!/usr/bin/env node
// Draws Three.js 3D scenes frame by frame in a headless browser and pipes them to FFmpeg.
// Called by scripts/render_orchestrator.py with --project <P> --batch <manifest.json>. Every job holds the scene id, the
// output path and the frame (title, labels, source) that scripts/overlay.py laid out around the picture.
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

const project = JSON.parse(fs.readFileSync(path.join(projectDir, "project.json"), "utf8"));
const sb = JSON.parse(fs.readFileSync(path.join(projectDir, "storyboard.json"), "utf8"));
const brandPath = path.join(projectDir, "brand.json");
const brand = fs.existsSync(brandPath) ? JSON.parse(fs.readFileSync(brandPath, "utf8")) : null;

const jobs = batchPath ? JSON.parse(fs.readFileSync(path.resolve(batchPath), "utf8")).jobs || [] : [];

if (jobs.length === 0) {
  console.error("Nothing to render. Start this engine through scripts/render_orchestrator.py.");
  process.exit(2);
}

// Python holds this pipe open. When it is stopped, this process must not go on drawing in the background.
process.stdin.on("end", () => process.exit(1)).on("error", () => process.exit(1)).resume();

const { chromium } = await import("playwright");
const width = project.video.width;
const height = project.video.height;
const fps = project.video.fps;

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
  ".wasm": "application/wasm",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
};

// Per-run 128-bit auth token + realpath symlink containment guard
const sessionToken = crypto.randomBytes(16).toString("hex");
const realEngineDir = fs.realpathSync(__dirname);
const realLibraryDir = path.resolve(realEngineDir, "../../assets/anatomy");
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
  const [resolvedBase, prefixLength] = urlPath.startsWith("project/") ? [realProjectDir, 8]
    : urlPath.startsWith("anatomy/") ? [realLibraryDir, 8] : [realEngineDir, 0];
  const rel = urlPath.slice(prefixLength).replace(/^\/+/, "");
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

// Without a graphics card the browser draws in software; asking for that on a machine that has one would waste it.
const launchArgs = process.env.MED_EDU_GL === "gpu"
  ? ["--ignore-gpu-blocklist", "--enable-gpu"]
  : ["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader"];
const systemBrowser = process.env.MED_EDU_BROWSER; // a Chrome, Edge or Chromium that the Python side found
let browser;
let exitCode = 0;
try {
  try {
    browser = await chromium.launch({ headless: true, args: launchArgs });
  } catch (e) {
    const others = [...(systemBrowser ? [{ executablePath: systemBrowser }] : []), { channel: "chrome" }, { channel: "msedge" }];
    for (const which of others) browser ??= await chromium.launch({ ...which, headless: true, args: launchArgs }).catch(() => undefined);
    if (!browser) throw new Error(`no browser for the 3D engine; run skill_ops.py --install (${e.message.split("\n")[0]})`);
  }

  const problems = [];
  const openPage = async () => {
    const fresh = await browser.newPage({ viewport: { width, height } });
    fresh.on("pageerror", (e) => problems.push(e.message));
    fresh.on("console", (m) => m.type() === "error" && problems.push(m.text()));
    await fresh.goto(`${baseUrl}/anatomy_viewer.html`, { waitUntil: "load" });
    await fresh.waitForFunction(() => window.viewerReady === true, null, { timeout: 60000 }).catch(() => {
      throw new Error(`the 3D viewer did not start: ${problems.join(" | ") || "no message from the browser"}`);
    });
    return fresh;
  };
  let page = await openPage();

  const draw = async (job) => {
    const scene = sb.scenes.find((s) => s.scene_id === job.scene_id);
    if (!scene) throw new Error(`Scene ${job.scene_id} not found.`);
    const finalPath = path.resolve(job.out_path), outPath = finalPath.replace(/(\.\w+)$/, `.part-${process.pid}$1`);
    const stillOnly = Boolean(job.still);
    fs.mkdirSync(path.dirname(outPath), { recursive: true });

    problems.length = 0;
    let meshUrl = null;
    let mtlUrl = null;
    if (scene.asset_path && /\.(glb|gltf|obj)$/i.test(scene.asset_path)) {
      const absMesh = path.resolve(projectDir, scene.asset_path);
      meshUrl = projectFileToUrl(absMesh);
      if (!meshUrl) throw new Error(`${job.scene_id}: 3D file not found inside the project: ${scene.asset_path}`);
      if (/\.obj$/i.test(absMesh)) {
        // The OBJ names its own material file; the two do not have to share a name.
        const named = /^\s*mtllib\s+(.+?)\s*$/m.exec(fs.readFileSync(absMesh, "utf8"))?.[1];
        const mtl = named && path.resolve(path.dirname(absMesh), named.replace(/\\/g, "/"));
        if (mtl && fs.existsSync(mtl)) mtlUrl = projectFileToUrl(mtl);
      }
    }

    let library = null;
    if (scene.anatomy_model && !meshUrl) {
      const info = JSON.parse(fs.readFileSync(path.join(realLibraryDir, scene.anatomy_model, "model.json"), "utf8"));
      const alias = { ...info.either_side };
      for (const s of info.structures) for (const other of s.synonyms || []) alias[other] = s.name;
      library = { alias, landmarks: info.landmarks, section: info.section, solids: info.solids };
      meshUrl = `${baseUrl}/anatomy/${encodeURIComponent(info.id)}/${info.file}`;
    }

    let customSceneUrl = null;
    const customAbs = path.resolve(projectDir, scene.custom_scene_script || `scenes/${scene.scene_id}.mjs`);
    if (/\.m?js$/i.test(customAbs) && fs.existsSync(customAbs)) customSceneUrl = projectFileToUrl(customAbs);
    if (scene.custom_scene_script && !customSceneUrl) throw new Error(`${job.scene_id}: custom scene script not found: ${scene.custom_scene_script}`);
    if (!meshUrl && !customSceneUrl && !scene.anatomy_preset) {
      throw new Error(`${job.scene_id}: no 3D model is named. Set anatomy_model or anatomy_preset, or asset_path to a .glb, .gltf or .obj file.`);
    }

    try {
      await page.evaluate((cfg) => window.loadAnatomyScene(cfg), {
        title: scene.title, library, hide: scene.hide_structures || [], seeThrough: scene.see_through_structures || [], meshUrl, mtlUrl, customSceneUrl, preset: scene.anatomy_preset, width, height, fps, seconds: scene.duration_sec,
        media: job.media, boxes: job.boxes || [], scaleBar: job.scale_bar || null,
        frameImage: job.frame_png ? `data:image/png;base64,${fs.readFileSync(job.frame_png).toString("base64")}` : null,
        camera: scene.camera || null, cutaway: scene.cutaway || null, motion: scene.motion || "orbit", modelRotation: scene.model_rotation || null,
        heartRateBpm: scene.heart_rate_bpm || null, preserveScale: Boolean(scene.preserve_scale),
        scaleFactor: typeof scene.scale_factor === "number" ? scene.scale_factor : null,
        bgColor: brand?.palette?.background || "#07090d", accentColor: brand?.palette?.accent_primary || "#22d3ee", textColor: brand?.palette?.text_primary || "#f8fafc",
        callouts: (scene.callouts || []).map((c) => (typeof c === "string" ? c : c.text)),
      });
    } catch (e) {
      throw new Error(`${job.scene_id}: ${String(e.message).replace(/^page\.evaluate: (Error: )?/, "").split("\n")[0]}`);
    }
    const totalFrames = Math.max(1, Math.round(scene.duration_sec * fps));

    if (stillOnly) {
      const at = scene.cutaway?.enabled ? 0.65 : 0.5; // a section is complete by then
      await page.evaluate(({ f, n }) => window.seekFrame(f, n), { f: Math.round((totalFrames - 1) * at), n: totalFrames });
      await page.screenshot({ path: outPath });
    } else {
      const ff = spawn(
        "ffmpeg",
        [
          "-y", "-v", "error",
          "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", String(fps), "-i", "-",
          "-vf", "scale=in_color_matrix=bt601:in_range=full:out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p",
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

      ff.stdin.on("error", () => {}); // FFmpeg's own exit code tells what went wrong
      let buf = null;
      for (let f = 0; f < totalFrames; f++) {
        const changed = await page.evaluate(({ frame, total }) => window.seekFrame(frame, total), { frame: f, total: totalFrames });
        if (changed || !buf) buf = await page.screenshot({ type: "jpeg", quality: 95 });
        if (!ff.stdin.write(buf)) {
          await Promise.race([new Promise((r) => ff.stdin.once("drain", r)), ffDone]);
        }
      }
      ff.stdin.end();
      const ffCode = await ffDone;
      if (ffCode !== 0) throw new Error(`FFmpeg stopped with code ${ffCode}`);
    }
    if (problems.length) throw new Error(problems[0]);
    fs.renameSync(outPath, finalPath); // a file with the final name is always complete
    return page.evaluate(() => window.unpointed());
  };

  // One line of JSON for each scene as soon as it is ready: a scene that fails, or a stop halfway, does not lose the others.
  for (const job of jobs) {
    const began = Date.now(), result = { scene_id: job.scene_id };
    try {
      result.unpointed = await draw(job);
    } catch (e) {
      result.error = String(e.message).split("\n")[0].replace(`${job.scene_id}: `, "");
      problems.length = 0;
      await page.close().catch(() => {});
      page = await openPage();
    }
    result.seconds = Math.round((Date.now() - began) / 100) / 10;
    process.stdout.write(`${JSON.stringify(result)}\n`);
  }
} catch (e) {
  console.error(`Error: ${e.message}`);
  exitCode = exitCode || 1;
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
