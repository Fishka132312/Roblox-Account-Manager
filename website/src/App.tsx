import { useEffect, useState } from "react";
import { motion, MotionConfig } from "framer-motion";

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

function Feature({ n, title, note }: { n: number; title: string; note: string }) {
  const [on, setOn] = useState(false);
  return (
    <motion.li tabIndex={0} animate={{ x: on ? 10 : 0 }} className="border-b border-white/15 py-5"
      onHoverStart={() => setOn(true)} onHoverEnd={() => setOn(false)} onFocus={() => setOn(true)} onBlur={() => setOn(false)}>
      <h3 className="flex items-baseline gap-4 font-display text-3xl uppercase sm:text-4xl">
        <span className="font-sans text-sm text-slate-400">{n}</span>
        <span className="transition-[letter-spacing] duration-500" style={{ letterSpacing: on ? "0.07em" : "0" }}>{title}</span>
      </h3>
      {/* Always readable on touch; revealed on hover or focus with a mouse */}
      <p className={`mt-2 pl-6 text-slate-300 transition-opacity ${on ? "" : "[@media(hover:hover)]:opacity-0"}`}>
        <svg aria-hidden viewBox="0 0 24 12" className="mr-2 inline w-6 fill-none stroke-slate-200" strokeWidth="1.5"><path d="M0 6h22M17 1l5 5-5 5" /></svg>
        {note}
      </p>
    </motion.li>
  );
}

export default function App() {
  useLight();
  const [version, setVersion] = useState("");
  useEffect(() => {
    fetch(`${RAW}/updater.json`).then(r => r.json()).then(d => setVersion(d.version ?? "")).catch(() => {});
  }, []);

  return (
    <MotionConfig reducedMotion="user">
      <div className="mx-auto max-w-6xl px-5 sm:px-8">
        <header className="flex flex-wrap items-center justify-between gap-4 py-5">
          <a href="#top" className="flex items-center gap-2 font-semibold"><span className="orb size-5 rounded-full" />Account Manager</a>
          <nav className="flex items-center gap-5 text-sm">
            <a href="#features">Features</a>
            <a href="#safety">Safety</a>
            <a href={SOURCE}>Source</a>
            <a href={DOWNLOAD} className="btn btn-chrome !py-2">Download</a>
          </nav>
        </header>

        <main id="top">
          <section className="grid items-center gap-10 py-12 md:grid-cols-[1.4fr_1fr] md:py-20">
            <div>
              <p className="flex items-center gap-2 text-sm text-slate-300">
                <span className="size-2 rounded-full bg-emerald-400" />
                {version ? `Version ${version} is out` : "Free for Windows"}
              </p>
              <p className="mt-6 max-w-md text-lg">Run and manage many Roblox accounts at once from one window.</p>
              <h1 className="mt-4 font-display uppercase leading-[0.98] text-[clamp(4.5rem,15vw,11rem)]">
                <span className="chrome-text block">Account</span>
                <span className="chrome-text block">Manager</span>
              </h1>
            </div>
            <div aria-hidden className="relative mx-auto grid aspect-square w-3/4 max-w-sm place-items-center md:w-full">
              <div className="orb size-3/4 rounded-full" />
              <div className="ring absolute inset-0 rounded-full" />
            </div>
          </section>

          <section id="features" className="grid gap-12 py-12 md:grid-cols-[1fr_1.4fr]">
            <div>
              <p className="max-w-sm text-slate-300">Add your accounts once, launch as many as you need and arrange their windows on screen. Free and open source.</p>
              <div className="mt-6 flex flex-wrap gap-3">
                <a href={DOWNLOAD} className="btn btn-chrome">Download for Windows</a>
                <a href={SOURCE} className="btn btn-line">View the source</a>
              </div>
              <p className="mt-4 text-sm text-slate-400">Extract the zip and run AccountManager.exe.</p>
            </div>
            <ol>{FEATURES.map(([t, d], i) => <Feature key={t} n={i + 1} title={t} note={d} />)}</ol>
          </section>

          <section id="safety" className="grid gap-8 py-12 md:grid-cols-2">
            <div>
              <h2 className="font-display text-3xl uppercase">Your logins</h2>
              <p className="mt-3 text-slate-300">Cookies, passwords and tokens are encrypted with Windows DPAPI for your Windows user. Never share the RobloxMultiData folder: a cookie is a login.</p>
            </div>
            <div>
              <h2 className="font-display text-3xl uppercase">Use at your own risk</h2>
              <p className="mt-3 text-slate-300">Multi-instance, anti-AFK and macros are against Roblox’s rules and can get accounts moderated. This project is not affiliated with Roblox Corporation.</p>
            </div>
          </section>
        </main>

        <footer className="border-t border-white/15 py-8">
          <div className="flex gap-12">
            <p><strong className="chrome-text block font-display text-5xl">$0</strong>No paid tier</p>
            <p><strong className="chrome-text block font-display text-5xl">GPL-3.0</strong>Open-source license</p>
          </div>
          <div className="mt-8 overflow-hidden whitespace-nowrap font-display text-2xl uppercase text-slate-400">
            <div className="marquee flex w-max">
              {[0, 1].map(k => (
                <ul key={k} aria-hidden={k === 1} className="flex">{MARQUEE.map(m => <li key={m} className="pr-12">{m}</li>)}</ul>
              ))}
            </div>
          </div>
        </footer>
      </div>
    </MotionConfig>
  );
}
