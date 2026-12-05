// src/theme.js
// The page's colour mode, light or dark. The mode is set as data-theme on the <html> tag, and
// index.css gives each mode its own set of colours. The choice is remembered in this browser.

const THEME_KEY = 'hcso_theme';
export const THEMES = ['light', 'dark'];

// The mode chosen last time in this browser, or light mode when none was saved (or storage
// cannot be read). Output: 'light' or 'dark'.
export function readTheme() {
  try {
    const saved = localStorage.getItem(THEME_KEY);
    if (THEMES.includes(saved)) return saved;
  } catch { /* storage unavailable */ }
  return 'light';
}

// Shows the page in a mode and remembers the choice. Input: 'light' or 'dark'.
export function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem(THEME_KEY, theme); } catch { /* storage unavailable */ }
}
