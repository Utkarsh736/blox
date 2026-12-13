import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "path";
import fs from "fs";
import os from "os";

/**
 * Dev-only endpoint that exposes the local sidecar's runtime port + token.
 * In a packaged Tauri build the Rust shell injects window.__BLOX__ instead.
 */
function bloxRuntimePlugin() {
  const runtimeFile = path.join(
    os.homedir(),
    ".local",
    "share",
    "blox",
    "runtime",
    "sidecar.json"
  );
  return {
    name: "blox-runtime",
    configureServer(server: any) {
      server.middlewares.use("/__blox__", (_req: any, res: any) => {
        try {
          const info = JSON.parse(fs.readFileSync(runtimeFile, "utf8"));
          res.setHeader("Content-Type", "application/json");
          res.end(JSON.stringify({ port: info.port, token: info.token }));
        } catch {
          res.statusCode = 404;
          res.setHeader("Content-Type", "application/json");
          res.end(JSON.stringify({ detail: "Blox runtime file not found" }));
        }
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), bloxRuntimePlugin()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  clearScreen: false,
  server: {
    port: 1420,
    strictPort: true,
  },
  envPrefix: ["VITE_", "TAURI_"],
  build: {
    target: "esnext",
    minify: !process.env.TAURI_DEBUG ? "esbuild" : false,
    sourcemap: !!process.env.TAURI_DEBUG,
  },
});
