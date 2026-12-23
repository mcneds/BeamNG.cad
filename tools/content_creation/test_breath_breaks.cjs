// Run from the repository root with a development-run directory as the argument.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const { pathToFileURL } = require("node:url");
const { chromium } = require(path.resolve(__dirname, "../../website/node_modules/playwright"));

async function check(directory) {
  const work = fs.mkdtempSync(path.join(directory, "breath-check-"));
  execFileSync("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "color=s=160x90:r=30",
    "-t", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p", path.join(work, "test.mp4")]);
  const shots = [0, 1, 2].map(i => [i, i + 1, "Clip " + i, "", "Read."]);
  const data = { title: "Test", wpm: 185, video: "test.mp4", shots, wordStarts: shots.map(() => [0]) };
  const pagePath = path.join(work, "test.html");
  const template = fs.readFileSync(path.join(__dirname, "teleprompter.html"), "utf8");
  fs.writeFileSync(pagePath, template.replace("__DESK_DATA__", JSON.stringify(data)));
  const browser = await chromium.launch({ channel: "chrome", headless: true,
    args: ["--autoplay-policy=no-user-gesture-required", "--disable-background-timer-throttling"] });
  try {
    const page = await browser.newPage({ acceptDownloads: true });
    await page.addInitScript(() => {
      navigator.mediaDevices.getUserMedia = async () => {
        const ctx = new AudioContext();
        const oscillator = ctx.createOscillator();
        const dest = ctx.createMediaStreamDestination();
        oscillator.frequency.value = 400;
        oscillator.connect(dest);
        oscillator.start();
        await ctx.resume();
        window.breakCount = 0;
        const cue = document.getElementById("breathCue");
        new MutationObserver(() => {
          oscillator.frequency.value = cue.hidden ? 400 : 1700;
          if (!cue.hidden) window.breakCount++;
        }).observe(cue, { attributes: true, attributeFilter: ["hidden"] });
        return dest.stream;
      };
    });
    await page.goto(pathToFileURL(pagePath).href);
    await page.waitForFunction(() => document.querySelector("video").readyState >= 2);
    assert.equal(await page.locator("#breathSeconds").inputValue(), "1");
    await page.locator("#rec").click();
    await page.locator("#breathCue").waitFor({ state: "visible" });
    const videoTime = () => page.locator("video").evaluate(v => v.currentTime);
    const pausedAt = await videoTime();
    await page.waitForTimeout(300);
    assert.equal(await videoTime(), pausedAt);
    const take = page.locator("#takes a");
    await take.waitFor({ timeout: 15000 });
    assert.equal(await page.evaluate(() => window.breakCount), 2);
    const download = page.waitForEvent("download");
    await take.click();
    const file = path.join(work, "take.wav");
    await (await download).saveAs(file);
    const pcm = execFileSync("ffmpeg", ["-v", "error", "-i", file, "-ar", "16000",
      "-ac", "1", "-f", "f32le", "-"]);
    assert.ok(Math.abs(pcm.length / (4 * 16000) - 3) <= 1 / 16000, "audio must follow picture time");
    // Integrate narrow-band energy in 10 ms blocks. Both tones span whole cycles.
    function energy(hz) {
      let total = 0;
      for (let offset = 0; offset + 640 <= pcm.length; offset += 640) {
        let real = 0, imag = 0;
        for (let i = 0; i < 160; i++) {
          const value = pcm.readFloatLE(offset + i * 4);
          const angle = 2 * Math.PI * hz * i / 16000;
          real += value * Math.cos(angle);
          imag += value * Math.sin(angle);
        }
        total += real * real + imag * imag;
      }
      return total;
    }
    assert.ok(energy(1700) < energy(400) * 0.003, "audio during the break leaked into the take");
    console.log("Passed microphone and playback break check.");
  } finally {
    await browser.close();
  }
}

check(process.argv[2]).catch(error => { console.error(error); process.exitCode = 1; });

