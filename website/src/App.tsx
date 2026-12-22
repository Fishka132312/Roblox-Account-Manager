import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";

const REPO = "https://github.com/Fishka132312/Roblox-Account-Manager";
const DOWNLOAD = "https://raw.githubusercontent.com/Fishka132312/Roblox-Account-Manager/main/installer/AccountManager.zip";
const FEATURES = [
  { id:"accounts", n:"01", title:"Accounts", sub:"CONTROL CENTER", icon:"◉", desc:"Keep every account organized in one place. Find profiles, check status and manage groups without jumping between windows.", points:["Built-in login browser","Groups, search and filters","Online and in-game status","Login health checks","Cookie refresh"] },
  { id:"launch", n:"02", title:"Launching", sub:"ONE CLICK, MANY CLIENTS", icon:"▷", desc:"Set up a launch once, then start the accounts you need with a predictable sequence and configurable delays.", points:["Join a game or server","Private server support","Follow a player","Launch delay controls","Reusable launch presets"] },
  { id:"layouts", n:"03", title:"Window layouts", sub:"YOUR DESKTOP, ORGANIZED", icon:"▦", desc:"Arrange running windows into a clean grid. Save a layout and bring the same workspace back whenever you need it.", points:["Monitor selection","Custom columns and spacing","Window size controls","Borderless mode","Saved layout presets"] },
  { id:"performance", n:"04", title:"Performance", sub:"MORE CONTROL, LESS CLUTTER", icon:"⌁", desc:"Tune how the clients behave and keep an eye on the resources your setup is using.", points:["FPS and graphics controls","CPU priority settings","RAM cleanup options","Custom FastFlags","Efficiency settings"] },
];
const EXTRAS = [["Presets","Save account groups and launch configurations for repeatable setups."],["Monitor tab","Keep an eye on active clients and their current state."],["System tray","Keep Account Manager close without leaving another window open."],["Discord webhook","Optional notifications when you configure a webhook."],["Macro recorder","Record and reuse supported desktop actions."],["FastFlags","Manage custom settings with import and export options."]];
const Icon = ({ children }: {children: React.ReactNode}) => <span className="icon" aria-hidden>{children}</span>;

/** Real product screenshot from public/screens — no hand-drawn UI mockup. */
function AppPreview() {
  const [missing, setMissing] = useState(false);
  if (missing) return (
    <div className="hero-image-fallback">
      <span>ACCOUNT MANAGER</span>
    </div>
  );
  return (
    <div className="hero-image-shell">
      <div className="hero-image-top"><span>● ● ●</span><b>ACCOUNT MANAGER</b></div>
      <img
        src="screens/1.png"
        alt="Real Account Manager application screenshot"
        onError={() => setMissing(true)}
      />
    </div>
  );
}

/* The six real video previews use the original random-file rotation from public/alts. */
const LEAN = [[-6, -4, -4], [0, -8, 3], [8, -2, 4], [-8, 6, 3], [2, 8, -3], [8, 4, -4]];
declare const __ALTS__: string[];
const onScreen = new Set<string>();

function take() {
  const files = typeof __ALTS__ === "undefined" ? [] : __ALTS__;
  const free = files.filter(f => !onScreen.has(f));
  const file = free[Math.floor(Math.random() * free.length)] ?? "";
  if (file) onScreen.add(file);
  return file;
}

type ClipProps = {
  file: string;
  hidden: boolean;
  waiting: boolean;
  onReady: () => void;
  onTime: (left: number) => void;
  onShown: () => void;
};

function Clip({ file, hidden, waiting, onReady, onTime, onShown }: ClipProps) {
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => () => { onScreen.delete(file); }, [file]);
  useEffect(() => { if (!hidden) video.current?.play().catch(() => {}); }, [hidden]);
  return (
    <video
      ref={video}
      src={`alts/${encodeURIComponent(file)}`}
      muted
      playsInline
      preload="auto"
      onCanPlay={onReady}
      onTimeUpdate={e => {
        const v = e.currentTarget;
        if (!waiting && v.currentTime > 0.5) onTime(v.duration - v.currentTime);
      }}
      onEnded={e => { if (!waiting) e.currentTarget.play().catch(() => {}); }}
      onTransitionEnd={onShown}
      style={{ opacity: hidden ? 0 : 1 }}
      className="video-clip"
    />
  );
}

function VideoCard({ index }: { index: number }) {
  const [clips, setClips] = useState(() => [take()].filter(Boolean));
  const [fading, setFading] = useState(false);
  const ready = useRef("");
  const onTime = (left: number) => {
    if (left <= 6 && clips.length === 1) {
      const next = take();
      if (next) setClips([clips[0], next]);
    }
    if (left <= 2 && clips[1] && ready.current === clips[1]) setFading(true);
  };
  const finish = () => {
    if (fading) {
      setClips(current => current.slice(1));
      setFading(false);
    }
  };
  const moveCard = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = (e.clientX - rect.left) / rect.width - 0.5;
    const y = (e.clientY - rect.top) / rect.height - 0.5;
    e.currentTarget.style.setProperty("--pointer-x", `${x * 22}deg`);
    e.currentTarget.style.setProperty("--pointer-y", `${-y * 22}deg`);
  };
  const resetCard = (e: React.MouseEvent<HTMLDivElement>) => {
    e.currentTarget.style.setProperty("--pointer-x", "0deg");
    e.currentTarget.style.setProperty("--pointer-y", "0deg");
  };
  return (
    <div
      className="video-card"
      onMouseMove={moveCard}
      onMouseLeave={resetCard}
      style={{ "--lean-x": `${LEAN[index][0]}px`, "--lean-y": `${LEAN[index][1]}px`, "--lean-r": `${LEAN[index][2]}deg` } as React.CSSProperties}
    >
      <div className="video-window">
        <div className="video-bar"><span>● ● ●</span><small>ACCOUNT MANAGER</small></div>
        <div className="video-stage">
          {!clips.length && <span className="video-empty"> </span>}
          {clips.map((file, n) => (
            <Clip
              key={file}
              file={file}
              waiting={n === 1}
              hidden={n === 1 && !fading}
              onReady={() => { ready.current = file; }}
              onTime={onTime}
              onShown={n === 1 ? finish : () => {}}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

function VideoShowcase() {
  return (
    <section className="video-showcase">
      <div className="section-heading">
        <p className="eyebrow">REAL GAMEPLAY · REAL WINDOWS</p>
        <h2>See it in <span>action.</span></h2>
        <p>Six live previews, randomly selected from the original video collection.</p>
      </div>
      <div className="video-grid">
        {[0, 1, 2, 3, 4, 5].map(i => <VideoCard key={i} index={i} />)}
      </div>
      <p className="video-caption">Every window at work, side by side.</p>
    </section>
  );
}


export default function App() {
  const [version,setVersion] = useState("1.1.0");
  const [active,setActive] = useState("accounts");
  const [menu,setMenu] = useState(false);
  useEffect(()=>{fetch("https://raw.githubusercontent.com/Fishka132312/Roblox-Account-Manager/main/installer/updater.json").then(r=>r.json()).then(d=>d.version&&setVersion(d.version)).catch(()=>{});},[]);
  const close=()=>setMenu(false);
  const feature=FEATURES.find(f=>f.id===active)!;
  return <div className="site">
    <header className="header"><a className="brand" href="#home"><span className="brand-icon"><i/><i/><i/><i/></span>Account<span>Manager</span></a><button className="menu-toggle" onClick={()=>setMenu(!menu)}>{menu?"×":"☰"}</button><nav className={menu?"nav nav-open":"nav"}><a href="#features" onClick={close}>Features</a><a href="#overview" onClick={close}>Overview</a><a href="#safety" onClick={close}>Safety</a><a href={REPO} target="_blank" rel="noreferrer" onClick={close}>Source ↗</a><a className="nav-cta" href={DOWNLOAD}>Download <span>↗</span></a></nav></header>
    <main id="home">
      <section className="hero"><div className="hero-glow"/><div className="hero-copy"><div className="version"><i/> VERSION {version}<span/> MADE FOR WINDOWS</div><p className="overline">YOUR ROBLOX WORKSPACE</p><h1>Every account.<br/><span>One place.</span></h1><p className="hero-desc">A cleaner way to organize your Roblox accounts, manage sessions and keep your desktop workspace in sync.</p><div className="hero-buttons"><a className="btn primary" href={DOWNLOAD}>↓ &nbsp; Download for Windows</a><a className="btn secondary" href={REPO} target="_blank" rel="noreferrer">Explore source ↗</a></div><div className="hero-foot"><span>◇ Open source</span><i/> GPL-3.0 License <i/> Free to use</div></div>
        <div className="hero-art"><div className="orbit o1"/><div className="orbit o2"/><AppPreview/></div>
        <a className="scroll" href="#overview">↓ &nbsp; SCROLL TO EXPLORE</a></section>
      <VideoShowcase />
      <section className="trust" id="overview">{[["◇","Local-first","Designed for your PC"],["▦","One workspace","Tools in one window"],["⌁","Stay in control","Clear status and settings"],["↗","Open source","GPL-3.0 licensed"]].map(x=><div key={x[1]}><b>{x[0]}</b><span>{x[1]}<small>{x[2]}</small></span></div>)}</section>
      <section className="section" id="features"><div className="section-head"><div><p className="eyebrow">BUILT AROUND YOUR WORKFLOW</p><h2>Everything in<br/><span>its right place.</span></h2></div><p>Four focused areas make it easier to manage your accounts, launch clients and organize your desktop.</p></div>
        <div className="feature-grid"><div className="feature-nav">{FEATURES.map(f=><button key={f.id} onClick={()=>setActive(f.id)} className={active===f.id?"active":""}><small>{f.n}</small><b>{f.icon}</b><span>{f.title}<em>{f.sub}</em></span><strong>→</strong></button>)}</div>
          <AnimatePresence mode="wait"><motion.article key={feature.id} className="feature-panel" initial={{opacity:0,y:12}} animate={{opacity:1,y:0}} exit={{opacity:0,y:-8}} transition={{duration:.2}}><div className="feature-symbol">{feature.icon}</div><small>{feature.sub}</small><h3>{feature.title}</h3><p>{feature.desc}</p><ul>{feature.points.map(p=><li key={p}><i>✓</i>{p}</li>)}</ul><strong className="watermark">{feature.n}</strong></motion.article></AnimatePresence>
        </div></section>
      <section className="section extras"><div className="section-head"><div><p className="eyebrow">THE SMALL DETAILS MATTER</p><h2>More tools.<br/><span>Less friction.</span></h2></div><p>Useful extras that make the whole workspace feel connected.</p></div><div className="extra-grid">{EXTRAS.map((x,i)=><article key={x[0]}><small>{String(i+1).padStart(2,"0")}</small><b>↗</b><h3>{x[0]}</h3><p>{x[1]}</p></article>)}</div></section>
      <section className="safety" id="safety"><div className="safety-inner"><div><p className="eyebrow">TRANSPARENCY FIRST</p><h2>Your accounts.<br/><span>Your responsibility.</span></h2><p className="safety-desc">Account Manager is an independent, open-source project. Understand what you store locally and keep your sign-in details private.</p><a href={REPO} target="_blank" rel="noreferrer">Review the source code →</a></div><div className="safety-grid">{[["◇","Local storage","The app states that credentials are encrypted with Windows DPAPI and stored on your PC."],["↗","Open source","Released under GPL-3.0. You can inspect the code and build the application yourself."],["◎","Keep logins private","Never share passwords, cookies, tokens or your RobloxMultiData folder. A cookie can grant account access."],["⌁","Use responsibly","Some multi-instance, automation and AFK features may conflict with Roblox rules and could lead to moderation."]].map(x=><article key={x[1]}><b>{x[0]}</b><h3>{x[1]}</h3><p>{x[2]}</p></article>)}</div></div></section>
      <section className="cta"><p className="eyebrow">READY WHEN YOU ARE</p><h2>Bring it all<br/><span>together.</span></h2><p>A more organized desktop starts with one download.</p><a className="btn primary" href={DOWNLOAD}>↓ &nbsp; Download for Windows</a><small>Free · Open source · GPL-3.0</small></section>
    </main>
    <footer><a className="brand" href="#home"><span className="brand-icon"><i/><i/><i/><i/></span>Account<span>Manager</span></a><p>An independent community project. Not affiliated with Roblox Corporation.</p><nav><a href={REPO} target="_blank" rel="noreferrer">GitHub ↗</a><a href="#safety">Safety</a><a href="#home">Back to top ↑</a></nav></footer>
  </div>;
}
