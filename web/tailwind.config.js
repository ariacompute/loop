import animate from "tailwindcss-animate";

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#070B16",
          900: "#0B1020",
          800: "#111A2E",
          700: "#16223B",
        },
        brand: {
          cyan: "#22D3EE",
          indigo: "#6366F1",
          violet: "#8B5CF6",
        },
        state: {
          ok: "#34D399",
          deny: "#F87171",
          warn: "#FBBF24",
          info: "#38BDF8",
        },
      },
      fontFamily: {
        sans: [
          "Noto Sans",
          "Noto Sans SC",
          "PingFang SC",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "sans-serif",
        ],
        mono: ["JetBrains Mono", "SFMono-Regular", "Menlo", "monospace"],
      },
      boxShadow: {
        glow: "0 0 28px rgba(34, 211, 238, 0.22)",
        panel: "0 18px 60px rgba(2, 6, 23, 0.55)",
      },
      backgroundImage: {
        "brand-line": "linear-gradient(90deg, #22D3EE, #6366F1, #8B5CF6)",
      },
      keyframes: {
        pulseDot: {
          "0%,100%": { opacity: "1", transform: "scale(1)" },
          "50%": { opacity: "0.45", transform: "scale(0.82)" },
        },
        fadeUp: {
          "0%": { opacity: "0", transform: "translateY(10px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        sheen: {
          "0%": { backgroundPosition: "0% 50%" },
          "100%": { backgroundPosition: "200% 50%" },
        },
        breathe: {
          "0%,100%": { boxShadow: "0 0 0 0 rgba(34,211,238,0.35)" },
          "50%": { boxShadow: "0 0 0 6px rgba(34,211,238,0)" },
        },
      },
      animation: {
        pulseDot: "pulseDot 2.2s ease-in-out infinite",
        fadeUp: "fadeUp 0.38s ease-out both",
        sheen: "sheen 3.5s linear infinite",
        breathe: "breathe 2.4s ease-in-out infinite",
      },
    },
  },
  plugins: [animate],
};
