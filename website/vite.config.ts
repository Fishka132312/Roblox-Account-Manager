import { existsSync, readdirSync } from "node:fs";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwind from "@tailwindcss/vite";

// every video in public/alts, whatever it is called
const dir = new URL("./public/alts/", import.meta.url);
const alts = existsSync(dir) ? readdirSync(dir).filter(f => /\.(mp4|webm)$/i.test(f)) : [];

export default defineConfig({ base: "./", define: { __ALTS__: JSON.stringify(alts) }, plugins: [react(), tailwind()] });
