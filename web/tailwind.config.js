/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        page: '#F8FAFC',
        ink: '#0F172A',
        muted: '#64748B',
        accent: '#1D4ED8',
        borderline: '#E2E8F0',
        high: '#DC2626',
        medium: '#D97706',
        ok: '#059669',
      },
    },
  },
  plugins: [],
};
