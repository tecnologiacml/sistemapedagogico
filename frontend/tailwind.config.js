// Gerar o CSS: npx tailwindcss@3.4.17 -c frontend/tailwind.config.js -i frontend/entrada.css -o static/css/tailwind.css --minify
module.exports = {
  content: ['./templates/**/*.html'],
  important: true,
  // visibility desligado: a classe .collapse do Tailwind escondia os itens expansíveis do Bootstrap
  corePlugins: { preflight: false, visibility: false },
  theme: { screens: { sm: '640px', md: '768px', lg: '992px', xl: '1280px' }, extend: { colors: { brand: {
    50: '#FDF2F4', 100: '#FCE7EB', 800: '#740E1A', 900: '#560912' } } } },
};
