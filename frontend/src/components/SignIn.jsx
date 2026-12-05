// src/components/SignIn.jsx
import { useState } from 'react';
import { signIn } from '../auth';

// The sign-in page shown in the dashboard tab until someone has signed in. It is a demo
// sign-in: it only sends the user name and password to the backend and shows the result.
// Inputs: onSignedIn (called with {token, username, role} after a successful sign-in) and an
// optional notice to show above the form (for example that an earlier sign-in ended).
export default function SignIn({ onSignedIn, notice }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [working, setWorking] = useState(false);

  // Sends the user name and password to the backend; shows its answer
  const handleSubmit = async (e) => {
    e.preventDefault();
    if (working) return;

    setWorking(true);
    setError('');
    try {
      onSignedIn(await signIn(username, password));
    } catch (err) {
      setError(err.message);
      setWorking(false);
    }
  };

  const fieldStyle = { display: 'block', width: '100%', boxSizing: 'border-box', padding: '10px', marginTop: '4px', fontSize: '16px', fontFamily: 'inherit', border: '1px solid var(--control-border)', borderRadius: '4px', color: 'var(--input-text)', background: 'var(--input-bg)' };
  const labelStyle = { display: 'block', marginBottom: '14px', fontSize: '15px', fontWeight: 600, color: 'var(--text)' };

  return (
    <div style={{ maxWidth: '380px', margin: '40px auto', background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '8px', padding: '28px' }}>
      <h2 style={{ margin: '0 0 6px', fontSize: '24px', fontWeight: 600, color: 'var(--heading)' }}>Dashboard sign-in</h2>
      <p style={{ margin: '0 0 18px', fontSize: '15px', color: 'var(--muted)' }}>
        This is a demo sign-in. It is not real security, so do not use it to protect sensitive information.
      </p>

      {notice && <p role="status" style={{ margin: '0 0 14px', fontSize: '15px', color: 'var(--text)' }}>{notice}</p>}

      <form onSubmit={handleSubmit}>
        <label style={labelStyle}>
          User name
          <input type="text" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required style={fieldStyle} />
        </label>
        <label style={labelStyle}>
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required style={fieldStyle} />
        </label>

        {error && <p role="alert" style={{ margin: '0 0 14px', fontSize: '15px', color: 'var(--danger)' }}>{error}</p>}

        <button type="submit" disabled={working} style={{ width: '100%', padding: '10px', background: 'var(--button)', color: 'var(--button-text)', border: 'none', borderRadius: '4px', fontWeight: 600, fontSize: '16px', cursor: working ? 'not-allowed' : 'pointer', opacity: working ? 0.5 : 1 }}>
          {working ? 'Signing in...' : 'Sign in'}
        </button>
      </form>
    </div>
  );
}
