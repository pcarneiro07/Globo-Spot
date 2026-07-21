/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          "Inter",
          "Segoe UI",
          "Roboto",
          "Arial",
          "sans-serif"
        ]
      },
      colors: {
        globospot: {
          bg: "#07111f",
          bg2: "#0b1728",
          panel: "#101f33",
          panel2: "#14263d",
          border: "#263a57",
          text: "#f8fafc",
          muted: "#94a3b8",
          blue: "#2f80ed",
          blue2: "#56ccf2",
          green: "#22c55e",
          red: "#ef4444",
          amber: "#f59e0b",
          purple: "#8b5cf6"
        }
      },
      boxShadow: {
        soft: "0 18px 60px rgba(0, 0, 0, 0.28)",
        card: "0 12px 36px rgba(0, 0, 0, 0.22)"
      },
      borderRadius: {
        "2xl": "1rem",
        "3xl": "1.5rem"
      }
    }
  },
  plugins: []
};