import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

// Builds the side panel into ../extension/panel (MV3: everything bundled, no remote code).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: "./",
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  build: {
    outDir: "../extension/panel",
    emptyOutDir: true,
    assetsInlineLimit: 0,
    rollupOptions: { input: path.resolve(__dirname, "index.html") },
  },
});
