import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

// The browser calls the API under `/v1` (`src/api/client.js`), so the dev server
// forwards that prefix to the backend and the app and the API share one origin.
// `VITE_API_URL` names another backend, which is what docker/docker-compose.dev.yml
// sets for the containerized stack.
const backend = process.env.VITE_API_URL || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [vue()],
  // The Assets screen lives at `/assets`, so the built files go under `/static`;
  // otherwise the bundle's own `assets/` directory answers that path with a 404.
  build: {
    assetsDir: "static",
  },
  server: {
    proxy: {
      "/v1": { target: backend, changeOrigin: true },
    },
  },
});
