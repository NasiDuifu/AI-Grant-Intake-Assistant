// src/auth.js
// The page's side of the mock sign-in. It only sends what the user types to the backend and
// keeps the token the backend gives back; it never checks a user name or password itself.
import { API_URL } from './config';

const AUTH_KEY = 'grant_auth';

// The sign-in kept for this browser tab, so a page reload does not sign the user out and
// closing the tab does. Output: {token, username, role}, or null when nobody is signed in.
export function readAuth() {
  try {
    const raw = sessionStorage.getItem(AUTH_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

// Keeps the sign-in for this tab. Input: {token, username, role}.
export function storeAuth(auth) {
  try { sessionStorage.setItem(AUTH_KEY, JSON.stringify(auth)); } catch { /* storage unavailable */ }
}

// Forgets the sign-in kept for this tab.
export function clearAuth() {
  try { sessionStorage.removeItem(AUTH_KEY); } catch { /* storage unavailable */ }
}

// The header that proves who is making a dashboard request. Input: the token. Output: headers.
export function authHeaders(token) {
  return { Authorization: `Bearer ${token}` };
}

// Asks the backend to sign a user in. Inputs: the user name and password as typed.
// Output: {token, username, role}. Throws an error with a message for the user when the
// sign-in is refused or the server cannot be reached.
export async function signIn(username, password) {
  let response;
  try {
    response = await fetch(`${API_URL}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    });
  } catch {
    throw new Error('The server could not be reached. Please try again.');
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || 'Sign-in failed. Please try again.');
  return { token: data.token, username: data.username, role: data.role };
}

// Asks the backend to end a token. A failure is ignored, because the page forgets the token
// either way. Input: the token.
export async function signOutOnServer(token) {
  try {
    await fetch(`${API_URL}/api/auth/logout`, { method: 'POST', headers: authHeaders(token) });
  } catch {
    /* the token also ends by itself when it has been idle for too long */
  }
}
