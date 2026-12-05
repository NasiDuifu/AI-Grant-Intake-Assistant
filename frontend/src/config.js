// src/config.js
// Address of the backend API. By default it is empty, so requests go to the same
// address the page was loaded from (for example http://192.168.1.20:5173/api/...),
// and the Vite dev server forwards /api to the backend (see vite.config.js).
// This lets other computers on the network use the site. Set VITE_API_URL in
// frontend/.env only if the backend is at a different address.
export const API_URL = (import.meta.env.VITE_API_URL ?? '').replace(/\/+$/, '');

// The longest message the message box accepts is not set here: the page asks the backend
// (GET /api/config), which reads it from config/app_config.json and enforces the same limit.

// The message box grows with its text up to this many lines, then scrolls
export const MAX_INPUT_LINES = 5;
