import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        ink: "#173331",
        moss: "#315b4c",
        sand: "#f7f5ef",
        coral: "#e57c58",
      },
      boxShadow: {
        card: "0 16px 48px rgba(23, 51, 49, 0.08)",
      },
    },
  },
  plugins: [],
};

export default config;
