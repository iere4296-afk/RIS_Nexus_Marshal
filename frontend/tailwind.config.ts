import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#eef4ff", 100: "#dce7fd", 200: "#c0d4fb", 300: "#94b8f8",
          400: "#6192f2", 500: "#3d6dec", 600: "#274de0", 700: "#1f3ac4",
          800: "#1f329e", 900: "#1f2f7d", 950: "#171f4c",
        },
      },
      boxShadow: {
        card: "0 1px 2px rgba(16,24,40,.05), 0 8px 24px -12px rgba(16,24,40,.12)",
        glow: "0 0 0 1px rgba(61,109,236,.15), 0 8px 40px -12px rgba(61,109,236,.35)",
      },
      keyframes: {
        fadeUp: { "0%": { opacity: "0", transform: "translateY(6px)" }, "100%": { opacity: "1", transform: "none" } },
      },
      animation: { fadeUp: "fadeUp .35s ease both" },
    },
  },
  plugins: [],
};
export default config;
