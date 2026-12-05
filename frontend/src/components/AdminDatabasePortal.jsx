// src/components/AdminDatabasePortal.jsx
import { useState, useEffect, useRef } from 'react';
import { API_URL } from '../config';
import { authHeaders } from '../auth';

// The dashboard table. Every request carries the sign-in token, and a request the backend
// refuses because the sign-in is missing, ended, or not allowed sends the user back to the
// sign-in page.
// Inputs: token (the sign-in token), username (shown in the header), onSignOut (called when
// the Sign out button is clicked) and onAuthLost (called when the backend refuses a request).
export default function AdminDatabasePortal({ token, username, onSignOut, onAuthLost }) {
  const [dbData, setDbData] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [refreshCount, setRefreshCount] = useState(0);
  const headingRef = useRef(null);
  const headingFocused = useRef(false);

  // When the table first appears (after signing in or opening the tab), the focus moves to its
  // heading, so keyboard and screen reader users are not left at the top of the page. While the
  // table reloads after Refresh, the loading message replaces it and the Refresh button with it,
  // so the focus is lost; it then moves to the heading again. A focus the user has already put
  // somewhere else is left where it is.
  useEffect(() => {
    const focusLost = document.activeElement === document.body;
    if (!loading && headingRef.current && (!headingFocused.current || focusLost)) {
      headingFocused.current = true;
      headingRef.current.focus();
    }
  }, [loading]);

  // Loads when the tab is opened and again each time Refresh is clicked
  useEffect(() => {
    fetch(`${API_URL}/api/dashboard`, { headers: authHeaders(token) })
      .then((res) => {
        if (res.status === 401 || res.status === 403) {
          onAuthLost();
          throw new Error("Your sign-in ended.");
        }
        if (!res.ok) throw new Error("Failed to pull latest database records.");
        return res.json();
      })
      .then((data) => {
        setDbData(data);
        setError(null);
        setLoading(false);
      })
      .catch((err) => {
        setError(err.message);
        setLoading(false);
      });
    // The table reloads only when Refresh is clicked, not when the parent page re-renders and
    // gives this component new copies of onAuthLost or token
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshCount]);

  // Reloads the table only, so the chat on the other tab is not lost
  const refreshTable = () => {
    setLoading(true);
    setRefreshCount((count) => count + 1);
  };

  // Download one request's readiness package (.docx) from the database
  const downloadPackage = async (row) => {
    try {
      const res = await fetch(`${API_URL}/api/dashboard/${row.id}/package`, { headers: authHeaders(token) });
      if (res.status === 401 || res.status === 403) {
        onAuthLost();
        return;
      }
      if (!res.ok) throw new Error("The readiness package could not be downloaded.");
      const url = URL.createObjectURL(await res.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = row.package_filename;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      alert(err.message);
    }
  };

  // "id" and "package_filename" drive the download button and are not shown as columns
  const columns = dbData.length > 0 ? Object.keys(dbData[0]).filter((key) => key !== 'id' && key !== 'package_filename') : [];

  if (loading) return <div style={{ padding: '20px' }}>Loading submitted requests...</div>;
  if (error) return (
    <div style={{ padding: '20px', color: 'var(--danger)' }}>
      Error: {error}{' '}
      <button onClick={refreshTable} style={{ marginLeft: '10px', padding: '6px 12px', cursor: 'pointer' }}>Try again</button>
    </div>
  );

  return (
    <div style={{ padding: '20px', fontFamily: 'Segoe UI, sans-serif' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
        <h2 ref={headingRef} tabIndex={-1} style={{ margin: 0, fontSize: '24px', fontWeight: 600, color: 'var(--heading)' }}>Submitted Grant Requests</h2>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <span style={{ fontSize: '15px', color: 'var(--muted)' }}>Signed in as {username}</span>
          <button
            onClick={refreshTable}
            style={{ padding: '8px 14px', cursor: 'pointer', background: 'var(--button)', color: 'var(--button-text)', border: 'none', borderRadius: '4px', fontWeight: 600 }}
          >
            Refresh Table
          </button>
          <button
            onClick={onSignOut}
            style={{ padding: '8px 14px', cursor: 'pointer', background: 'var(--surface)', color: 'var(--heading)', border: '1px solid var(--border)', borderRadius: '4px', fontWeight: 600 }}
          >
            Sign out
          </button>
        </div>
      </div>

      {dbData.length === 0 ? (
        <p style={{ padding: '20px', color: 'var(--muted)' }}>No submitted requests.</p>
      ) : (
        <div style={{ overflowX: 'auto', border: '1px solid var(--border)', borderRadius: '8px' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', backgroundColor: 'var(--surface)', fontSize: '16px', textAlign: 'left' }}>
            <thead>
              <tr style={{ backgroundColor: 'var(--table-head)', color: 'var(--table-head-text)' }}>
                {columns.map((key) => (
                  <th key={key} style={{ padding: '12px 16px', textTransform: 'capitalize' }}>
                    {key.replace(/_/g, ' ')}
                  </th>
                ))}
                <th style={{ padding: '12px 16px' }}>Readiness Package</th>
              </tr>
            </thead>
            <tbody>
              {dbData.map((row, index) => (
                <tr key={row.id || index} style={{ borderBottom: '1px solid var(--rule)', backgroundColor: index % 2 === 0 ? 'var(--surface)' : 'var(--row-alt)' }}>
                  {columns.map((key) => row[key]).map((val, cellIndex) => (
                    <td key={cellIndex} style={{ padding: '12px 16px', verticalAlign: 'top', color: 'var(--text)' }}>
                      {typeof val === 'object' && val !== null ? (
                        <pre style={{ margin: 0, fontSize: '13px', background: 'var(--code-bg)', padding: '6px', borderRadius: '4px', color: 'var(--text)' }}>
                          {JSON.stringify(val, null, 2)}
                        </pre>
                      ) : (
                        String(val ?? '')
                      )}
                    </td>
                  ))}
                  <td style={{ padding: '12px 16px', verticalAlign: 'top' }}>
                    <button
                      onClick={() => downloadPackage(row)}
                      disabled={!row.package_filename}
                      title={row.package_filename ? row.package_filename : 'No package has been created for this request'}
                      style={{ padding: '6px 10px', cursor: row.package_filename ? 'pointer' : 'not-allowed', opacity: row.package_filename ? 1 : 0.5, background: 'var(--button)', color: 'var(--button-text)', border: 'none', borderRadius: '4px', fontWeight: 600, whiteSpace: 'nowrap' }}
                    >
                      Download Readiness Package
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
