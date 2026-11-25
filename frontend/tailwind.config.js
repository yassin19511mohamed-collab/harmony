/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        mint: {
          50: '#f1faf6',
          100: '#ddf3e9',
          200: '#bde7d6',
          300: '#8fd4bb',
          400: '#5cbb9b',
          500: '#38a181',
          600: '#28836a',
          700: '#226957',
          800: '#1f5446',
          900: '#1b453b',
        },
        ink: {
          900: '#12211c',
          700: '#33463f',
          500: '#5d716a',
          400: '#7d8f88',
        },
        sand: '#fbfaf7',
      },
      fontFamily: {
        sans: [
          '"Inter var"',
          'Inter',
          'system-ui',
          '-apple-system',
          '"Segoe UI"',
          '"Noto Sans Arabic"',
          '"Geeza Pro"',
          '"Segoe UI Historic"',
          'sans-serif',
        ],
        display: ['"Fraunces"', 'Georgia', 'serif'],
      },
      boxShadow: {
        soft: '0 1px 2px rgba(18, 33, 28, 0.04), 0 8px 24px -12px rgba(18, 33, 28, 0.12)',
        lift: '0 2px 4px rgba(18, 33, 28, 0.04), 0 18px 40px -20px rgba(18, 33, 28, 0.22)',
      },
      borderRadius: {
        '4xl': '2rem',
      },
    },
  },
  plugins: [],
}
