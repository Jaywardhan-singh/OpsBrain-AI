/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app/**/*.{js,ts,jsx,tsx}", "./components/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        steel: {
          50: "#f4f7f9",
          100: "#e4ebf1",
          200: "#cbd8e3",
          300: "#a7bccf",
          400: "#7c9ab4",
          500: "#5d7d9a",
          600: "#4a647f",
          700: "#3d5268",
          800: "#364657",
          900: "#303c4a",
          950: "#1f2833",
        },
        ember: {
          400: "#f0a04b",
          500: "#e8892d",
          600: "#c56e1a",
        },
        signal: {
          cyan: "#1aa6b7",
          amber: "#e8892d",
          crimson: "#c44536",
          moss: "#3d8b6e",
        },
      },
      fontFamily: {
        display: ["var(--font-display)", "system-ui", "sans-serif"],
        body: ["var(--font-body)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },
      backgroundImage: {
        "plant-grid":
          "linear-gradient(rgba(61,82,104,0.06) 1px, transparent 1px), linear-gradient(90deg, rgba(61,82,104,0.06) 1px, transparent 1px)",
        "hero-wash":
          "radial-gradient(ellipse 80% 60% at 10% 0%, rgba(26,166,183,0.18), transparent 55%), radial-gradient(ellipse 60% 50% at 90% 10%, rgba(232,137,45,0.12), transparent 50%), linear-gradient(180deg, #eef3f7 0%, #dfe8f0 45%, #d5e0ea 100%)",
      },
      backgroundSize: {
        grid: "28px 28px",
      },
    },
  },
  plugins: [],
};
