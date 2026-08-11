import { defineConfig } from "vite";

// anna-app dev / publish reads the UI bundle from ./bundle (the CLI default),
// so Vite must emit straight into `bundle/`. `base: "./"` keeps asset URLs
// relative so the built index.html works when served from any bundle mount.
export default defineConfig({
  base: "./",
  build: {
    outDir: "bundle",
    emptyOutDir: true,
    target: "es2020",
    // Keep identifiers readable in the bundle: `anna-app validate --strict`
    // greps the emitted JS for `anna.<ns>.<method>(` calls to enforce the
    // host_api ACL, which minification would rename into a no-op check.
    minify: false,
  },
});
