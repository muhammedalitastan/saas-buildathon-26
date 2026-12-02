/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#172321",
        muted: "#6e7c77",
        canvas: "#f6f7f3",
        line: "#e5e9e3",
        forest: "#176b54",
        mint: "#e6f4ec",
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};
