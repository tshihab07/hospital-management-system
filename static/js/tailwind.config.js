/*
 * IHMS — Tailwind design tokens ("Clinical Teal & Emerald").
 * Loaded after the Tailwind Play CDN so tokens are available globally.
 */
tailwind.config = {
  darkMode: ["class", '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        primary: {
          50: "#F0FDFA",
          100: "#CCFBF1",
          200: "#99F6E4",
          300: "#5EEAD4",
          400: "#2DD4BF",
          500: "#0D9488",
          600: "#0F766E",
          700: "#115E59",
          800: "#134E4A",
          900: "#0B2E2C",
          950: "#051B1A",
        },
        clinical: {
          50: "#ECFDF5",
          100: "#D1FAE5",
          400: "#34D399",
          500: "#10B981",
          600: "#059669",
        },
        success: {
          50: "#ECFDF5",
          100: "#D1FAE5",
          500: "#10B981",
          600: "#059669",
          700: "#047857",
        },
        danger: {
          50: "#FEF2F2",
          100: "#FEE2E2",
          500: "#EF4444",
          600: "#DC2626",
          700: "#B91C1C",
        },
        surface: "#FFFFFF",
        page: "#F8FAFC",
        muted: "#F1F5F9",
        dept: {
          opd: "#0D9488",
          ipd: "#0284C7",
          icu: "#DC2626",
          emergency: "#EA580C",
          lab: "#0891B2",
          pharmacy: "#10B981",
          billing: "#D97706",
          ot: "#7C3AED",
        },
      },
      fontFamily: {
        sans: ["Inter", "Noto Sans Bengali", "system-ui", "sans-serif"],
        display: ["Manrope", "Noto Sans Bengali", "sans-serif"],
        mono: ["JetBrains Mono", "monospace"],
      },
      borderRadius: {
        xl: "14px",
        "2xl": "20px",
      },
      boxShadow: {
        sm: "0 1px 2px rgba(15,23,42,0.04)",
        md: "0 4px 14px -2px rgba(15,23,42,0.07), 0 2px 6px -2px rgba(15,23,42,0.04)",
        lg: "0 14px 34px -4px rgba(15,23,42,0.10), 0 4px 12px -4px rgba(15,23,42,0.05)",
      },
      keyframes: {
        "fade-up": {
          "0%": { opacity: "0", transform: "translateY(6px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        shimmer: {
          "100%": { transform: "translateX(100%)" },
        },
        pulseDot: {
          "0%,100%": { opacity: "1", transform: "scale(1)" },
          "50%": { opacity: "0.4", transform: "scale(0.85)" },
        },
      },
      animation: {
        "fade-up": "fade-up 220ms cubic-bezier(0.16, 1, 0.3, 1) both",
        shimmer: "shimmer 1.5s infinite",
        "pulse-dot": "pulseDot 1.6s ease-in-out infinite",
      },
    },
  },
};
