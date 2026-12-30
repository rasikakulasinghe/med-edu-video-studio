// The same bundled fonts as every other engine, so symbols, Sinhala and Tamil look alike on every machine.
import { continueRender, delayRender } from "remotion";
import latin from "../../../assets/fonts/NotoSans-Regular.ttf";
import latinBold from "../../../assets/fonts/NotoSans-Bold.ttf";
import sinhala from "../../../assets/fonts/NotoSansSinhala-Regular.ttf";
import sinhalaBold from "../../../assets/fonts/NotoSansSinhala-Bold.ttf";
import tamil from "../../../assets/fonts/NotoSansTamil-Regular.ttf";
import tamilBold from "../../../assets/fonts/NotoSansTamil-Bold.ttf";
import math from "../../../assets/fonts/NotoSansMath-Regular.ttf";

export const FONT = "'MES Sans', 'MES Sinhala', 'MES Tamil', 'MES Math', sans-serif";

const faces: [string, string, string][] = [
  ["MES Sans", latin, "400"], ["MES Sans", latinBold, "700"], ["MES Sinhala", sinhala, "400"], ["MES Sinhala", sinhalaBold, "700"],
  ["MES Tamil", tamil, "400"], ["MES Tamil", tamilBold, "700"], ["MES Math", math, "400"],
];
const wait = delayRender("Loading fonts");
Promise.all(faces.map(async ([family, url, weight]) => { document.fonts.add(await new FontFace(family, `url(${url})`, { weight }).load()); }))
  .then(() => continueRender(wait));
