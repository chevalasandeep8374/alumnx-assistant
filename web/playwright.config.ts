import { defineConfig } from "@playwright/test";

const BACKEND = 8010;
const PAGE = 3010;

/** The tests open the finished page in the Chrome of this computer. The backend is made up, so nothing costs money. */
export default defineConfig({
  testDir: "tests",
  fullyParallel: true,
  workers: 4,
  reporter: "list",
  use: { baseURL: `http://localhost:${PAGE}`, channel: "chrome", locale: "en-GB" },
  projects: [
    { name: "desktop", use: { viewport: { width: 1280, height: 800 } } },
    { name: "phone", use: { viewport: { width: 360, height: 740 }, isMobile: true, hasTouch: true } },
  ],
  webServer: [
    { command: `node tests/backend.mjs ${BACKEND}`, port: BACKEND },
    {
      command: `npx next build && npx next start -p ${PAGE}`,
      port: PAGE,
      env: { BACKEND_URL: `http://127.0.0.1:${BACKEND}`, NEXT_TELEMETRY_DISABLED: "1" },
      timeout: 180_000,
    },
  ],
});
