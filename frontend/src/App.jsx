// src/App.jsx
import { useState } from 'react';
import UnifiedChatIntake from './components/UnifiedChatIntake'; // The new consolidated workspace
import AdminDatabasePortal from './components/AdminDatabasePortal'; // Your updated safe database viewer table
import SignIn from './components/SignIn';
import { readAuth, storeAuth, clearAuth, signOutOnServer } from './auth';
import { readTheme, applyTheme } from './theme';

// Style of a top-bar tab. Input: whether the tab is the one shown. Output: the style object.
function tabStyle(selected) {
  return {
    padding: '8px 12px',
    cursor: 'pointer',
    background: selected ? 'var(--tab-selected-bg)' : 'transparent',
    color: 'var(--nav-text)',
    border: '1px solid var(--border)',
    borderBottom: selected ? '3px solid var(--tab-selected-line)' : '1px solid var(--border)',
    borderRadius: '4px',
    fontWeight: 600,
    fontSize: '16px'
  };
}

export default function App() {
  // The colour mode, 'light' or 'dark' (see theme.js)
  const [theme, setTheme] = useState(readTheme);

  // Switches between light and dark mode and remembers the choice
  const toggleTheme = () => {
    const next = theme === 'light' ? 'dark' : 'light';
    applyTheme(next);
    setTheme(next);
  };

  // 'workspace' displays the integrated chat/intake, 'admin' displays the PostgreSQL table
  const [view, setView] = useState('workspace');

  // Who is signed in to the dashboard: {token, username, role}, or null when nobody is. The
  // request tab needs no sign-in; only the dashboard tab does.
  const [auth, setAuth] = useState(readAuth);
  const [signInNotice, setSignInNotice] = useState('');

  // Keeps the sign-in that the backend just accepted. Input: {token, username, role}.
  const handleSignedIn = (signedIn) => {
    storeAuth(signedIn);
    setAuth(signedIn);
    setSignInNotice('');
  };

  // Signs out: ends the token on the backend, then forgets it here and shows the sign-in page.
  const handleSignOut = async () => {
    await signOutOnServer(auth.token);
    clearAuth();
    setAuth(null);
    setSignInNotice('');
  };

  // The backend refused a dashboard request because the sign-in ended or is not allowed
  const handleAuthLost = () => {
    clearAuth();
    setAuth(null);
    setSignInNotice('Your sign-in ended. Please sign in again.');
  };

  return (
    <div style={{ fontFamily: 'Segoe UI, sans-serif', minHeight: '100vh', backgroundColor: 'var(--bg)' }}>

      {/* Top Navigation Menu Bar */}
      <nav style={{ display: 'flex', gap: '15px', padding: '15px 30px', backgroundColor: 'var(--nav-bg)', borderBottom: '1px solid var(--border)', alignItems: 'center' }}>
        <h2 style={{ color: 'var(--nav-text)', margin: '0 30px 0 0', fontSize: '22px' }}>HCSO Grant Portal</h2>

        <button onClick={() => setView('workspace')} aria-pressed={view === 'workspace'} style={tabStyle(view === 'workspace')}>
          Workspace
        </button>

        <button onClick={() => setView('admin')} aria-pressed={view === 'admin'} style={tabStyle(view === 'admin')}>
          Admin Database
        </button>

        {/* Colour mode button: it names the mode it switches to */}
        <button
          onClick={toggleTheme}
          style={{ marginLeft: 'auto', padding: '8px 14px', cursor: 'pointer', background: 'var(--surface)', color: 'var(--nav-text)', border: '1px solid var(--border)', borderRadius: '4px', fontWeight: 600, fontSize: '16px' }}
        >
          {theme === 'light' ? 'Dark mode' : 'Light mode'}
        </button>
      </nav>

      {/* Primary Display Content Canvas Area */}
      <main style={{ padding: '30px' }}>
        {/* The workspace stays mounted and is only hidden, so switching tabs keeps
            the conversation, questions and score. The dashboard is mounted when its
            tab is opened, so it loads fresh data each time and never before that. */}
        <div style={{ display: view === 'workspace' ? 'block' : 'none' }}>
          <UnifiedChatIntake />
        </div>
        {view === 'admin' && (auth ? (
          <AdminDatabasePortal token={auth.token} username={auth.username} onSignOut={handleSignOut} onAuthLost={handleAuthLost} />
        ) : (
          <SignIn onSignedIn={handleSignedIn} notice={signInNotice} />
        ))}
      </main>
      
    </div>
  );
}
