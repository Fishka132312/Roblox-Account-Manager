import { useEffect, useState } from "react";
import { useRef } from "react";
import { motion, MotionConfig, useReducedMotion, useScroll, useSpring, useTransform, type MotionValue } from "framer-motion";

const REPO = "Fishka132312/Roblox-Account-Manager";
const RAW = `https://raw.githubusercontent.com/${REPO}/main/installer`;
const DOWNLOAD = `${RAW}/AccountManager.zip`;
const SOURCE = `https://github.com/${REPO}`;

const FEATURES = [
  ["Accounts", "Log in through the built-in browser or add a cookie. Groups, avatars and live status."],
  ["Launching", "Start many accounts into a game, a private server or after a player, with a delay between them."],
  ["Window layouts", "Arrange Roblox windows in a grid across your monitors and save the setup as a preset."],
  ["Performance", "FPS cap, RAM cleaner, CPU priority and a low-load mode for AFK farming."],
];
const MARQUEE = ["Presets", "Anti-AFK", "Macro recorder", "Monitor tab", "Discord alerts", "System tray", "FastFlags"];

/** Eases --x/--y toward the mouse, one update per frame, and stops once settled. */
function useLight() {
  useEffect(() => {
    if (!matchMedia("(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)").matches) return;
    const s = document.documentElement.style;
    let x = 0.35, y = 0.3, gx = x, gy = y, raf = 0;
    const tick = () => {
      x += (gx - x) * 0.09;
      y += (gy - y) * 0.09;
      s.setProperty("--x", `${x * 100}%`);
      s.setProperty("--y", `${y * 100}%`);
      s.setProperty("--tx", `${x - 0.5}`);
      s.setProperty("--ty", `${y - 0.5}`);
      raf = Math.abs(gx - x) + Math.abs(gy - y) > 0.002 ? requestAnimationFrame(tick) : 0;
    };
    const move = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      gx = e.clientX / innerWidth;
      gy = e.clientY / innerHeight;
      raf ||= requestAnimationFrame(tick);
    };
    addEventListener("pointermove", move);
    return () => { removeEventListener("pointermove", move); cancelAnimationFrame(raf); };
  }, []);
}

const rise = { initial: { opacity: 0, y: 80 }, whileInView: { opacity: 1, y: 0 }, viewport: { once: true }, transition: { duration: 0.8, ease: [0.16, 1, 0.3, 1] as const } };
// scattered start of each window: x %, y %, rotation
const SCATTER = [[-60, -45, -18], [10, -80, 12], [75, -35, 22], [-80, 55, 14], [-5, 85, -10], [65, 60, -24]];

function Win({ i, p }: { i: number; p: MotionValue<number> }) {
  const [x, y, r] = SCATTER[i];
  const tx = useTransform(p, [0, 1], [`${x}%`, "0%"]);
  const ty = useTransform(p, [0, 1], [`${y}%`, "0%"]);
  const rotate = useTransform(p, [0, 1], [r, 0]);
  return (
    <motion.div style={{ x: tx, y: ty, rotate }} className="flex aspect-video flex-col overflow-hidden rounded-lg border border-white/25 bg-[#10131b] shadow-2xl">
      <div className="metal flex h-5 shrink-0 items-center justify-end gap-1 px-2 sm:h-7">{[0, 1, 2].map(k => <span key={k} className="size-1.5 rounded-full bg-black/70" />)}</div>
      <div className="grid flex-1 place-items-center"><span className="chrome-text font-display text-2xl uppercase sm:text-5xl">Alt {i + 1}</span></div>
    </motion.div>
  );
}

/** The product in one picture: scattered windows snap into a grid as you scroll. */
function Layout() {
  const ref = useRef<HTMLElement>(null);
  const still = useReducedMotion();
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start start", "end end"] });
  const smooth = useSpring(scrollYProgress, { stiffness: 90, damping: 22 });
  const done = useTransform(smooth, [0, 0.75], [0, 1]);
  const full = useTransform(() => 1);
  return (
    <section ref={ref} className={still ? "py-20" : "h-[260svh]"}>
      <div className={`flex flex-col justify-center gap-10 overflow-hidden px-4 sm:px-10 ${still ? "" : "sticky top-0 h-svh"}`}>
        <h2 className="text-center font-display text-5xl uppercase sm:text-7xl">Chaos in. Grid out.</h2>
        <div aria-hidden className="mx-auto grid w-full max-w-[min(100%,110svh)] grid-cols-2 gap-3 md:grid-cols-3">
          {SCATTER.map((_, i) => <Win key={i} i={i} p={still ? full : done} />)}
        </div>
        <p className="mx-auto max-w-xl text-center text-slate-300">Pick rows and columns or let the app do it. Your Roblox windows line up across every monitor.</p>
      </div>
    </section>
  );
}

function Band({ reverse }: { reverse?: boolean }) {
  return (
    <div className={`w-[110vw] -translate-x-[5vw] overflow-hidden whitespace-nowrap py-3 font-display text-3xl uppercase sm:text-5xl ${reverse ? "rotate-2 border-y border-white/20" : "metal -rotate-2 text-black"}`}>
      <div className="marquee flex w-max" style={{ animationDirection: reverse ? "reverse" : "normal" }}>
        {[0, 1].map(k => <ul key={k} aria-hidden={k === 1 || reverse} className="flex">{[...MARQUEE, ...MARQUEE].map((m, i) => <li key={i} className="px-6">{m}</li>)}</ul>)}
      </div>
    </div>
  );
}

export default function App() {
  useLight();
  const [version, setVersion] = useState("");
  useEffect(() => {
    fetch(`${RAW}/updater.json`).then(r => r.json()).then(d => setVersion(d.version ?? "")).catch(() => {});
  }, []);
  const { scrollYProgress } = useScroll();

  return (
    <MotionConfig reducedMotion="user">
      <motion.div aria-hidden style={{ scaleX: scrollYProgress }} className="metal fixed inset-x-0 top-0 z-50 h-1 origin-left" />
      <header className="fixed inset-x-0 top-0 z-40 flex items-center justify-between gap-4 bg-[#07080b]/70 px-4 py-4 backdrop-blur-md sm:px-10">
        <a href="#top" className="flex items-center gap-2 font-semibold"><span className="orb size-6 shrink-0 rounded-full" />Account Manager</a>
        <nav className="flex items-center gap-6 text-sm">
          <a className="hidden sm:block" href="#features">Features</a>
          <a className="hidden sm:block" href="#safety">Safety</a>
          <a className="hidden sm:block" href={SOURCE}>Source</a>
          <a href={DOWNLOAD} className="btn btn-chrome !py-2">Download</a>
        </nav>
      </header>

      <main id="top">
        <section className="relative flex min-h-svh flex-col items-center justify-center overflow-hidden px-4 py-24 text-center">
          <div aria-hidden className="float absolute grid aspect-square w-[min(80vw,75svh)] place-items-center opacity-50">
            <div className="orb size-3/4 rounded-full" />
            <div className="ring absolute inset-0 rounded-full" />
            <div className="ring absolute -inset-[14%] rounded-full [animation-direction:reverse]" />
          </div>
          <p className="relative flex items-center gap-2"><span className="size-2 rounded-full bg-emerald-400" />{version ? `Version ${version} is out` : "Free for Windows"}</p>
          <h1 className="relative my-6 flex flex-col font-display uppercase leading-[1.02] text-[27vw] drop-shadow-[0_20px_40px_#000] md:flex-row md:gap-[0.22em] md:text-[13vw]">
            {["Account", "Manager"].map((w, i) => (
              <motion.span key={w} className="block" initial={{ opacity: 0, y: "40%", rotateX: -70 }} animate={{ opacity: 1, y: 0, rotateX: 0 }} transition={{ delay: i * 0.18, duration: 1, ease: [0.16, 1, 0.3, 1] }}>
                <span className="chrome-text block">{w}</span>
              </motion.span>
            ))}
          </h1>
          <p className="relative max-w-xl text-lg sm:text-2xl">All your Roblox accounts, running at once, from one window.</p>
          <div className="relative mt-8 flex flex-wrap justify-center gap-4">
            <a href={DOWNLOAD} className="btn btn-chrome shine !px-10 !py-4 text-lg">Download for Windows</a>
            <a href={SOURCE} className="btn btn-line !px-10 !py-4 text-lg">View the source</a>
          </div>
        </section>

        <Band />
        <Layout />

        <section id="features" className="scroll-mt-20">
          {FEATURES.map(([t, d]) => (
            <motion.article key={t} {...rise} className="row grid items-center gap-4 border-t border-white/15 px-4 py-12 sm:px-10 md:grid-cols-[1.4fr_1fr] md:py-20">
              <h3 className="font-display text-[13vw] uppercase leading-none md:text-[7vw]">{t}</h3>
              <p className="max-w-lg text-lg md:text-2xl">{d}</p>
            </motion.article>
          ))}
        </section>

        <div className="py-16"><Band reverse /></div>

        <section id="safety" className="grid scroll-mt-20 gap-px bg-white/15 md:grid-cols-2">
          {[["Your logins", "Cookies, passwords and tokens are encrypted with Windows DPAPI for your Windows user. Never share the RobloxMultiData folder: a cookie is a login."],
            ["Use at your own risk", "Multi-instance, anti-AFK and macros are against Roblox’s rules and can get accounts moderated. This project is not affiliated with Roblox Corporation."]].map(([t, d]) => (
            <div key={t} className="bg-[#07080b] px-4 py-16 sm:px-10">
              <motion.div {...rise}><h2 className="font-display text-4xl uppercase sm:text-6xl">{t}</h2><p className="mt-4 max-w-xl text-lg text-slate-300">{d}</p></motion.div>
            </div>
          ))}
        </section>

        <section className="overflow-hidden px-4 py-32 text-center">
          <motion.div {...rise}>
            <h2 className="chrome-text font-display text-[22vw] uppercase leading-none">Get it</h2>
            <a href={DOWNLOAD} className="btn btn-chrome shine mt-8 !px-12 !py-5 text-xl">Download for Windows</a>
            <p className="mt-5 text-slate-400">Free, GPL-3.0. Extract the zip and run AccountManager.exe.</p>
          </motion.div>
        </section>
      </main>
    </MotionConfig>
  );
}
