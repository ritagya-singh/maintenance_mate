export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "system-ui", "sans-serif"] },
      colors: {
        paper: "#FAF8F4",
        ink: { DEFAULT: "#1F2933", soft: "#52606D" },
        line: "#E6E1D8",
        brand: { DEFAULT: "#2F6FB3", dark: "#1F4F85", tint: "#E8F0F9" },
        ok: { DEFAULT: "#2F7A4F", tint: "#E5F2EA" },
        warn: { DEFAULT: "#A15C00", tint: "#FFF1D6" },
        crit: { DEFAULT: "#B3261E", tint: "#FBE7E5" },
      },
      borderRadius: { card: "18px" },
    },
  },
  plugins: [],
};
