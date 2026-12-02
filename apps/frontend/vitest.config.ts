import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// 화면 smoke test(V-08). 브라우저 없이 jsdom에서 실제 엔트리(main.tsx)를 마운트한다.
export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    restoreMocks: true,
  },
});
