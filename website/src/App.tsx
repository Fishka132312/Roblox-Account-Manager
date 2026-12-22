import { useEffect, useState } from "react";
import { useRef } from "react";
import { motion, MotionConfig, useScroll, useSpring } from "framer-motion";

const REPO = "Fishka132312/Roblox-Account-Manager";
const RAW = `https://raw.githubusercontent.com/${REPO}/main/installer`;
const DOWNLOAD = `${RAW}/AccountManager.zip`;
const SOURCE = `https://github.com/${REPO}`;

// title, short text, then [function, what it does]
const FEATURES: [string, string, [string, string][]][] = [
  ["Accounts", "Log in through the built-in browser or add a cookie. Groups, avatars and live status.", [
    ["Two ways to add", "Log in in the built-in browser or paste a cookie."],
    ["Groups and search", "Sort accounts into groups and find the one you need quickly."],
    ["Live status", "See who is online and who is in a game."],
    ["Login check", "Checks all saved logins when the app starts, so you know which ones stopped working."],
    ["Cookie refresh", "Can refresh an account’s cookie before launching it."],
  ]],
  ["Launching", "Start many accounts into a game, a private server or after a player, with a delay between them.", [
    ["Join anywhere", "A game, a specific server by Job ID, a private server, or follow a player."],
    ["Game and server search", "Find a game by name and pick a server from the list."],
    ["Launch delay", "Accounts start one after another with the pause you set."],
    ["Auto-relaunch", "Starts a client again if it closes."],
    ["Presets", "Save a set of accounts and launch them together, even when the app starts."],
  ]],
  ["Window layouts", "Arrange Roblox windows in a grid across your monitors and save the setup as a preset.", [
    ["Grid", "Choose the monitor, columns, gaps and margins, or set a custom window size."],
    ["Borderless", "Removes window borders to save screen space."],
    ["Small windows", "Makes windows smaller than Roblox’s usual minimum."],
    ["Keep in place", "Holds windows where the layout put them."],
  ]],
  ["Performance", "FPS cap, RAM cleaner, CPU priority and a low-load mode for AFK farming.", [
    ["Efficiency mode", "Lowers how much of your PC the Roblox clients use."],
    ["RAM cleaner", "Frees memory with one click or automatically when usage is high."],
    ["CPU priority", "Set it for running clients or apply it after every launch."],
    ["Graphics and FPS", "FPS cap, lower graphics and custom FastFlags with import and export."],
    ["Minimal load", "Makes all clients as light as possible for AFK farming."],
  ]],
];
const MARQUEE = ["Presets", "Anti-AFK", "Macro recorder", "Monitor tab", "Discord webhook", "System tray", "FastFlags"];

/** Eases --x/--y toward the mouse, one update per frame, and stops once settled. */
function useLight() {
  useEffect(() => {
    const s = document.documentElement.style;
    let x = 0.35, y = 0.3, gx = x, gy = y, raf = 0;
    const tick = () => {
      x += (gx - x) * 0.045;
      y += (gy - y) * 0.045;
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
    return () => { removeEventListener("pointermove", move); cancelAnimationFrame(raf); ["--x", "--y", "--tx", "--ty"].forEach(v => s.removeProperty(v)); };
  }, []);
}

const rise = { initial: { opacity: 0, y: 80 }, whileInView: { opacity: 1, y: 0 }, viewport: { once: true }, transition: { duration: 0.8, ease: [0.16, 1, 0.3, 1] as const } };
/** Smoothly grows and turns toward the pointer while it is over the card. */
function Tilt({ children, grow, onActive }: { children: React.ReactNode; grow: number; onActive?: (on: boolean) => void }) {
  const soft = { stiffness: 70, damping: 20 };
  const rx = useSpring(0, soft), ry = useSpring(0, soft), sc = useSpring(1, soft);
  const enter = () => { sc.set(grow); onActive?.(true); };
  const leave = () => { rx.set(0); ry.set(0); sc.set(1); onActive?.(false); };
  return (
    <div className="relative hover:z-20 focus-within:z-20" onPointerEnter={enter} onPointerLeave={leave} onFocus={enter} onBlur={leave}
      onPointerMove={e => {
        if (e.pointerType !== "mouse") return;
        const b = e.currentTarget.getBoundingClientRect();
        const clamp = (n: number) => Math.max(-0.5, Math.min(0.5, n));
        ry.set(clamp((e.clientX - b.left) / b.width - 0.5) * 30);
        rx.set(clamp((e.clientY - b.top) / b.height - 0.5) * -30);
      }}>
      <motion.div style={{ rotateX: rx, rotateY: ry, scale: sc, transformPerspective: 800 }}>{children}</motion.div>
    </div>
  );
}

// fixed lean of each card: x px, y px, degrees
const LEAN = [[-6, -4, -4], [0, -8, 3], [8, -2, 4], [-8, 6, 3], [2, 8, -3], [8, 4, -4]];

declare const __ALTS__: string[]; // file names in public/alts, listed at build time
const onScreen = new Set<string>(); // videos in use, so two cards never show the same one

/** Takes a random video that no card is showing, or "" if there is none. */
function take() {
  const free = __ALTS__.filter(f => !onScreen.has(f));
  const file = free[Math.floor(Math.random() * free.length)] ?? "";
  if (file) onScreen.add(file);
  return file;
}

type ClipProps = { file: string; hidden: boolean; waiting: boolean; onReady: () => void; onTime: (left: number) => void; onShown: () => void };

/** One video. A waiting one loads invisibly on top, so the switch never shows an empty card. */
function Clip({ file, hidden, waiting, onReady, onTime, onShown }: ClipProps) {
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => () => { onScreen.delete(file); }, [file]);
  useEffect(() => { if (!hidden) video.current?.play().catch(() => {}); }, [hidden]);
  return (
    <video ref={video} src={`alts/${encodeURIComponent(file)}`} muted playsInline preload="auto"
      onCanPlay={onReady}
      onTimeUpdate={e => { const v = e.currentTarget; if (!waiting && v.currentTime > 0.5) onTime(v.duration - v.currentTime); }}
      onEnded={e => { if (!waiting) e.currentTarget.play().catch(() => {}); }}
      onTransitionEnd={onShown}
      style={{ opacity: hidden ? 0 : 1 }}
      className="absolute inset-0 size-full object-cover transition-opacity duration-[2000ms] ease-linear" />
  );
}

function Win({ i }: { i: number }) {
  // clips[0] is playing, clips[1] is the next one
  const [clips, setClips] = useState(() => [take()].filter(Boolean));
  const [fading, setFading] = useState(false);
  const ready = useRef("");
  const onTime = (left: number) => {
    if (left <= 6 && clips.length === 1) {
      const found = take();
      if (found) setClips([clips[0], found]); // start loading it early
    }
    if (left <= 2 && clips[1] && ready.current === clips[1]) setFading(true);
  };
  const finish = () => { if (fading) { setClips(c => c.slice(1)); setFading(false); } };
  return (
    <div className="relative hover:z-20 focus-within:z-20">
      <div className="lean" style={{ "--t": `${LEAN[i][0]}px ${LEAN[i][1]}px`, "--r": `${LEAN[i][2]}deg` } as React.CSSProperties}>
      <Tilt grow={1.1}>
        <div className="flex aspect-video w-full flex-col overflow-hidden glass frame rounded-2xl">
          <span className="metal flex h-5 w-full shrink-0 items-center justify-end gap-1 px-2 sm:h-7">{[0, 1, 2].map(k => <span key={k} className="size-1.5 rounded-full bg-black/70" />)}</span>
          <span className="relative grid w-full flex-1 place-items-center overflow-hidden">
            {!clips.length && <span className="chrome-text font-display text-2xl uppercase sm:text-5xl">Alt {i + 1}</span>}
            {clips.map((file, n) => (
              <Clip key={file} file={file} waiting={n === 1} hidden={n === 1 && !fading}
                onReady={() => { ready.current = file; }} onTime={onTime} onShown={n === 1 ? finish : () => {}} />
            ))}
          </span>
        </div>
      </Tilt>
      </div>
    </div>
  );
}

const NOTES = [["Accounts", "Your list with groups and live status."], ["Launching", "Join a game or server with several accounts."], ["Layouts", "Arrange every window into a grid."]];

/** A glass window around real content. */
function Frame({ children }: { children: React.ReactNode }) {
  return (
    <div className="glass frame overflow-hidden rounded-2xl">
      <div className="flex gap-1.5 border-b border-white/10 px-4 py-3">{[0, 1, 2].map(k => <span key={k} className="metal size-2.5 rounded-full" />)}</div>
      {children}
    </div>
  );
}

/** Hero visual: your first screenshot, or a simple schematic until it exists. */
function HeroVisual() {
  const [missing, setMissing] = useState(false);
  return (
    <div className="relative mx-auto mt-16 w-full max-w-4xl">
      <Tilt grow={1.02}>
        <Frame>
          {missing ? (
            <div aria-hidden className="grid aspect-video grid-cols-[1fr_2.4fr] gap-3 p-4">
              <div className="space-y-3">{[0, 1, 2, 3].map(k => <div key={k} className="glass h-[18%] rounded-lg" />)}</div>
              <div className="grid grid-cols-3 gap-3">{[0, 1, 2, 3, 4, 5].map(k => <div key={k} className="glass rounded-lg" />)}</div>
            </div>
          ) : <img src="screens/1.png" alt="Account Manager main window" onError={() => setMissing(true)} className="w-full" />}
        </Frame>
      </Tilt>
      {[["Multi-instance", "-left-4 top-1/4"], ["Window grid", "-right-4 top-1/2"], ["Presets", "left-1/4 -bottom-5"]].map(([t, at]) => (
        <span key={t} aria-hidden className={`glass float pointer-events-none absolute z-30 hidden rounded-full px-5 py-2.5 text-sm sm:block ${at}`}>{t}</span>
      ))}
    </div>
  );
}

/** Screenshots from public/screens. Hidden until at least one file loads. */
function Screens() {
  const [found, setFound] = useState<string[]>([]);
  useEffect(() => {
    [1, 2, 3, 4, 5, 6].forEach(n => {
      const src = `screens/${n}.png`;
      const img = new Image();
      img.onload = () => setFound(f => f.includes(src) ? f : [...f, src].sort());
      img.src = src;
    });
  }, []);
  if (!found.length) return null;
  return (
    <section className="mx-auto max-w-6xl px-4 py-24 sm:px-10">
      <motion.h2 {...rise} className="chrome-text text-center font-display text-5xl uppercase sm:text-7xl">The interface</motion.h2>
      <div className="mt-12 grid gap-8 md:grid-cols-2">
        {found.map((src, i) => (
          <motion.div key={src} {...rise} className={i ? "" : "md:col-span-2"}>
            <Tilt grow={1.03}><Frame><img src={src} alt={`Account Manager window ${i + 1}`} className="w-full" /></Frame></Tilt>
          </motion.div>
        ))}
      </div>
      <ul className="mt-16 grid gap-4 sm:grid-cols-3">
        {NOTES.map(([t, d]) => <li key={t} className="glass rounded-2xl p-5"><strong>{t}</strong><p className="mt-1 text-slate-300">{d}</p></li>)}
      </ul>
    </section>
  );
}

function Layout() {
  return (
    <section className="px-4 py-24 sm:px-10">
      <motion.h2 {...rise} className="text-center font-display text-5xl uppercase sm:text-7xl">See it in action</motion.h2>
      <div className="mx-auto my-12 grid max-w-7xl grid-cols-1 gap-x-5 sm:grid-cols-2 gap-y-10 md:grid-cols-3 md:gap-x-10 md:gap-y-20">
        {[0, 1, 2, 3, 4, 5].map(i => <Win key={i} i={i} />)}
      </div>
      <p className="mx-auto max-w-xl text-center text-slate-300">Every window at work, side by side.</p>
    </section>
  );
}

function Band({ reverse }: { reverse?: boolean }) {
  return (
    <div className={`w-[110vw] -translate-x-[5vw] overflow-hidden whitespace-nowrap py-3 font-display text-3xl uppercase sm:text-5xl ${reverse ? "rotate-2 border-y border-white/20" : "band -rotate-2 text-black"}`}>
      <div className="marquee flex w-max" style={{ animationDirection: reverse ? "reverse" : "normal" }}>
        {[0, 1].map(k => <ul key={k} aria-hidden={k === 1 || reverse} className="flex">{[...MARQUEE, ...MARQUEE].map((m, i) => <li key={i} className="px-6">{m}</li>)}</ul>)}
      </div>
    </div>
  );
}

const ICONS = ["M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4 21c1-9 15-9 16 0", "M7 4l13 8-13 8Z", "M3 3h8v8H3ZM13 3h8v8h-8ZM3 13h8v8H3ZM13 13h8v8h-8Z", "M13 2 4 14h7l-1 8 10-13h-7Z"];

/** Schematic of each feature: a list, a queue, a grid, load bars. */
function Demo({ i }: { i: number }) {
  return (
    <div aria-hidden className={`glass mb-4 grid h-28 gap-2 rounded-xl p-3 ${["grid-rows-3", "grid-cols-6 items-center", "grid-cols-4 grid-rows-2", "grid-cols-8 items-end"][i]}`}>
      {Array.from({ length: [3, 6, 8, 8][i] }, (_, k) => (
        <span key={k} className="pulse metal rounded" style={{ animationDelay: `${k * 0.2}s`, height: i === 1 ? "2rem" : i === 3 ? `${30 + (k * 37) % 70}%` : undefined }} />
      ))}
    </div>
  );
}

function Feature({ i, title, text, items, open, toggle }: { i: number; title: string; text: string; items: [string, string][]; open: boolean; toggle: () => void }) {
  return (
    <motion.article {...rise} id={`feature-${i}`} className="glass scroll-mt-24 overflow-hidden rounded-3xl">
      <h3>
        <button type="button" aria-expanded={open} onClick={toggle} className="grid w-full cursor-pointer grid-cols-[auto_1fr_auto] items-center gap-x-5 gap-y-2 p-6 text-left sm:p-10">
          <svg aria-hidden viewBox="0 0 24 24" className="size-9 fill-none stroke-[#9fb4ff]" strokeWidth="1.5" strokeLinejoin="round"><path d={ICONS[i]} /></svg>
          <span className="chrome-text font-display text-4xl uppercase sm:text-6xl">{title}</span>
          <span aria-hidden className={`text-4xl font-light transition-transform duration-500 ${open ? "rotate-45" : ""}`}>+</span>
          <span className="col-span-3 max-w-2xl text-lg text-slate-300">{text}</span>
        </button>
      </h3>
      <motion.div initial={false} animate={{ height: open ? "auto" : 0, opacity: open ? 1 : 0 }} transition={{ duration: 0.5, ease: "easeInOut" }} inert={!open} className="overflow-hidden">
        <div className="px-6 pb-8 sm:px-10">
          <Demo i={i} />
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {items.map(([name, what]) => (
              <li key={name} className="glass rounded-xl p-5"><strong className="text-lg">{name}</strong><p className="mt-2 text-slate-300">{what}</p></li>
            ))}
          </ul>
        </div>
      </motion.div>
    </motion.article>
  );
}

export default function App() {
  useLight();
  const [version, setVersion] = useState("");
  useEffect(() => {
    fetch(`${RAW}/updater.json`).then(r => r.json()).then(d => setVersion(d.version ?? "")).catch(() => {});
  }, []);
  const { scrollYProgress } = useScroll();
  const [openF, setOpenF] = useState(-1);
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const on = () => setScrolled(scrollY > 20);
    on();
    addEventListener("scroll", on, { passive: true });
    return () => removeEventListener("scroll", on);
  }, []);

  return (
    <MotionConfig reducedMotion="never">
      <motion.div aria-hidden style={{ scaleX: scrollYProgress }} className="metal fixed inset-x-0 top-0 z-50 h-1 origin-left" />
      <header className={`fixed inset-x-0 top-0 z-40 flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3 transition-colors duration-300 sm:px-10 ${scrolled ? "border-white/10 bg-[#07080b]/60 backdrop-blur-md" : "border-transparent"}`}>
        <a href="#top" className="flex items-center gap-2 font-semibold"><img src="https://github.com/Fishka132312/Roblox-Account-Manager/blob/main/icon.ico?raw=true" alt="" className="size-7 shrink-0" />Account Manager</a>
        <nav className="flex items-center gap-4 text-sm sm:gap-7">
          <a className="link" href="#features">Features</a>
          <a className="link" href="#safety">Safety</a>
          <a className="link" href={SOURCE}>Source</a>
          <a href={DOWNLOAD} className="btn btn-chrome !py-2">Download</a>
        </nav>
      </header>

      <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
        <span className="blob -left-40 top-0 bg-[#3b5bdb]" style={{ "--d": "-140px" } as React.CSSProperties} />
        <span className="blob -right-40 top-1/3 bg-[#7048e8]" style={{ "--d": "180px" } as React.CSSProperties} />
        <span className="blob -bottom-60 left-1/3 bg-[#8f98a8]" style={{ "--d": "-220px" } as React.CSSProperties} />
      </div>
      <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
        {[[6, 18, 90], [78, 12, -130], [12, 70, -80], [70, 68, 150], [44, 42, 50]].map(([l, t, d]) => (
          <span key={l} className="depth metal absolute h-28 w-44 rounded-xl opacity-15 blur-[4px]" style={{ left: `${l}%`, top: `${t}%`, "--d": `${d}px` } as React.CSSProperties} />
        ))}
      </div>

      <div aria-hidden className="glow" />

      <main id="top">
        <section className="relative flex min-h-svh flex-col items-center justify-center overflow-hidden px-4 py-24 text-center">
          <p className="glass relative flex items-center gap-2 rounded-full px-4 py-1.5 text-sm"><span className="size-2 rounded-full bg-emerald-400" />{version ? `Version ${version} is out` : "Free for Windows"}</p>
          <h1 style={{ "--d": "45px" } as React.CSSProperties} className="depth relative my-6 flex flex-col font-display uppercase leading-[1.02] text-[25vw] md:flex-row md:gap-[0.22em] md:text-[12vw]">
            {["Account", "Manager"].map((w, i) => (
              <span key={w} className="block">
                <span className="chrome-text gleam block">{w}</span>
              </span>
            ))}
          </h1>
          <p style={{ "--d": "45px" } as React.CSSProperties} className="depth relative max-w-xl text-lg sm:text-2xl">All your Roblox accounts, running at once, from one window.</p>
          <div style={{ "--d": "45px" } as React.CSSProperties} className="depth relative mt-8 flex flex-wrap justify-center gap-4">
            <a href={DOWNLOAD} className="btn btn-chrome shine !px-10 !py-4 text-lg">Download for Windows</a>
            <a href={SOURCE} className="btn btn-line !px-10 !py-4 text-lg">View the source</a>
          </div>
          <HeroVisual />
        </section>

        <Band />
        <Layout />
        <Screens />

        <section id="features" className="mx-auto max-w-6xl scroll-mt-20 space-y-5 px-4 py-20 sm:px-10">
          <div className="flex flex-wrap justify-center gap-3 pb-6">
            {FEATURES.map(([title], i) => (
              <button key={title} type="button" className="glass link cursor-pointer rounded-full px-5 py-2" onClick={() => { setOpenF(i); document.getElementById(`feature-${i}`)?.scrollIntoView(); }}>{title}</button>
            ))}
          </div>
          {FEATURES.map(([title, text, items], i) => <Feature key={title} i={i} title={title} text={text} items={items} open={openF === i} toggle={() => setOpenF(openF === i ? -1 : i)} />)}
        </section>

        <div className="py-16"><Band reverse /></div>

        <section id="safety" className="mx-auto max-w-6xl scroll-mt-20 px-4 py-24 sm:px-10">
          <motion.h2 {...rise} className="chrome-text text-center font-display text-5xl uppercase sm:text-7xl">Safety and trust</motion.h2>
          <div className="mt-12 grid gap-5 md:grid-cols-2">
            {[["Stays on your PC", "Cookies, passwords and tokens are encrypted with Windows DPAPI. The app talks to Roblox, to GitHub for updates, and to Discord only if you set it up."],
              ["Open source", "Released under GPL-3.0. You can read the code or build the exe yourself."],
              ["Never share your logins", "Do not send anyone your cookies, password or RobloxMultiData folder. A cookie is a login."],
              ["Use at your own risk", "Multi-instance, anti-AFK and macros are against Roblox’s rules and can get accounts moderated. Not affiliated with Roblox Corporation."]].map(([t, d]) => (
              <motion.div key={t} {...rise} className="glass rounded-3xl p-8"><h3 className="text-2xl font-semibold">{t}</h3><p className="mt-3 text-slate-300">{d}</p></motion.div>
            ))}
          </div>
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
