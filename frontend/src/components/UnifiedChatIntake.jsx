// src/components/UnifiedChatIntake.jsx
import { useState, useEffect, useRef } from 'react';
import { API_URL, MAX_INPUT_LINES } from '../config';

const SESSION_KEY = 'grant_session_id';

// The session ID is kept for this browser tab so the server can find our grant state again
function readSessionId() {
  try { return sessionStorage.getItem(SESSION_KEY) || ''; } catch { return ''; }
}

function storeSessionId(id) {
  try { sessionStorage.setItem(SESSION_KEY, id); } catch { /* storage unavailable */ }
}

// Colors used by this workspace. Each is a colour of the current light or dark mode, set in
// index.css, so the whole page changes when the mode changes. Red is reserved for warnings.
const COLORS = {
  heading: 'var(--heading)',
  accent: 'var(--accent)',
  text: 'var(--text)',
  muted: 'var(--muted)',
  faint: 'var(--faint)',
  border: 'var(--border)',
  // The outline of the message box, which must stand out from its background (3:1)
  controlBorder: 'var(--control-border)',
  rule: 'var(--rule)',
  panel: 'var(--panel)',
  surface: 'var(--surface)',
  danger: 'var(--danger)',
  dangerBackground: 'var(--danger-bg)',
  dangerBorder: 'var(--danger-border)',
  // Buttons, the user's own messages and the message box
  button: 'var(--button)',
  buttonText: 'var(--button-text)',
  userBubble: 'var(--user-bubble)',
  userBubbleText: 'var(--user-bubble-text)',
  userBubbleBorder: 'var(--user-bubble-border)',
  inputBackground: 'var(--input-bg)',
  inputDisabledBackground: 'var(--input-disabled-bg)',
  inputText: 'var(--input-text)',
  // Field statuses and checklist marks in the stored information panel
  good: 'var(--good)',
  warn: 'var(--warn)',
  bad: 'var(--bad)',
  requiredTag: 'var(--required-tag)',
  requiredTagText: 'var(--required-tag-text)',
  optionalTag: 'var(--optional-tag)',
  optionalTagText: 'var(--optional-tag-text)',
};

// Turns a JSON key (a group key or a field key) into a plain-text label: underscores and
// hyphens become single spaces, and the first letter of each word is made uppercase while
// the other letters stay as they are ("ROI_estimate" becomes "ROI Estimate"). Used only for
// the stored information box; it matches key_to_label() in backend/package_config.py.
// Input: a key. Output: the label. Throws an error when the key is empty.
function keyLabel(key) {
  const words = String(key).split(/[_\-\s]+/).filter(Boolean);
  if (words.length === 0) throw new Error('A key cannot be empty');
  return words.map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ');
}

// Plain-language name for one entry of readiness.missing_required: a required intake
// field, or a list group that has fewer items than its minimum. This is not the stored
// information box, so it does not use keyLabel().
const REQUIRED_GROUP_LABELS = { goals: 'at least one goal', budget: 'at least one budget item', partners: 'a partner' };
function requiredLabel(name) {
  return REQUIRED_GROUP_LABELS[name] || name.replace(/_/g, ' ');
}

// The list groups of the stored information, in display order: the key in the stored
// data and the heading of one item of it. The heading of the group itself is keyLabel(key).
const LIST_GROUPS = [
  ['goals', 'Goal'],
  ['budget', 'Budget item'],
  ['partners', 'Partner'],
];

// True when a stored value has nothing in it. A number (including 0) and false count as values.
// Input: a stored value. Output: true or false.
function isEmptyValue(value) {
  return value === null || value === undefined || (typeof value === 'string' && value.trim() === '');
}

// The text shown for one stored value: "[empty]" when it has nothing, Yes/No for true/false.
// Input: a stored value. Output: the text.
function displayValue(value) {
  if (isEmptyValue(value)) return '[empty]';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  return String(value);
}

// One label and value row of the stored information box.
// Input: the stored key (or a heading) and its value. Output: the row.
function StoredRow({ fieldKey, value }) {
  const empty = isEmptyValue(value);
  return (
    <div style={{ marginBottom: '4px', fontSize: '16px', display: 'flex', justifyContent: 'space-between', gap: '12px', background: COLORS.surface, padding: '6px 10px', borderRadius: '4px', border: `1px solid ${COLORS.rule}` }}>
      <span style={{ fontWeight: 600, color: COLORS.text }}>{keyLabel(fieldKey)}</span>
      <span style={{ color: empty ? COLORS.faint : COLORS.heading, textAlign: 'right', overflowWrap: 'anywhere' }}>{displayValue(value)}</span>
    </div>
  );
}

// How each field status from the backend (field_status) is shown: a mark and words, so the
// status is never shown by colour alone, and the colour of the mark, words and left bar
const STATUS_DISPLAY = {
  filled: { mark: '✓', text: 'Filled', color: COLORS.good },
  needs_detail: { mark: '!', text: 'Needs more detail', color: COLORS.warn },
  unchecked: { mark: '…', text: 'Not checked yet', color: COLORS.warn },
  empty: { mark: '○', text: 'Empty', color: COLORS.border },
};

// A word with its first letter in capitals ("quantity" becomes "Quantity").
// Input: the text. Output: the text with a capital first letter.
function capitalize(text) {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

// The "Required" or "Optional" tag shown next to a field's or item's name.
// Inputs: whether it is required, and the text for a required one. Output: the tag.
function RequiredTag({ required, text = 'Required' }) {
  return (
    <span style={{ fontSize: '12px', fontWeight: 600, padding: '1px 6px', borderRadius: '10px', marginLeft: '6px', verticalAlign: '2px', background: required ? COLORS.requiredTag : COLORS.optionalTag, color: required ? COLORS.requiredTagText : COLORS.optionalTagText }}>
      {required ? text : 'Optional'}
    </span>
  );
}

// The status words at the right of a row, such as "✓ Filled".
// Input: the status (a STATUS_DISPLAY key). Output: the status text.
function StatusText({ status }) {
  const shown = STATUS_DISPLAY[status] || STATUS_DISPLAY.empty;
  return (
    <span style={{ fontSize: '14px', fontWeight: 600, whiteSpace: 'nowrap', color: status === 'empty' ? COLORS.muted : shown.color }}>
      {shown.mark} {shown.text}
    </span>
  );
}

// One line of a checklist: a mark (✓ met, ✗ not met, ○ not checked yet), the check, and
// whether the check is required or optional.
// Inputs: whether it is met (true, false or null), its text, and its kind. Output: the line.
function CheckLine({ met, text, kind }) {
  const mark = met === true ? '✓' : met === false ? '✗' : '○';
  const color = met === true ? COLORS.good : met === false ? COLORS.bad : COLORS.faint;
  const meaning = met === true ? 'met' : met === false ? 'not met' : 'not checked yet';
  return (
    <li style={{ display: 'flex', gap: '6px', margin: '2px 0' }}>
      <span role="img" aria-label={meaning} style={{ width: '16px', flex: 'none', fontWeight: 700, textAlign: 'center', color }}>{mark}</span>
      <span>{text}</span>
      <span style={{ color: COLORS.muted, fontStyle: 'italic', whiteSpace: 'nowrap', marginLeft: 'auto', paddingLeft: '8px' }}>{kind}</span>
    </li>
  );
}

// The box around one field or list item, with a left bar in its status colour.
// Inputs: the status and the box's contents. Output: the box.
function StatusBox({ status, children }) {
  const shown = STATUS_DISPLAY[status] || STATUS_DISPLAY.empty;
  return (
    <div style={{ marginBottom: '6px', background: COLORS.surface, border: `1px solid ${COLORS.rule}`, borderLeft: `4px solid ${shown.color}`, borderRadius: '4px', padding: '8px 10px', fontSize: '16px' }}>
      {children}
    </div>
  );
}

// The checklist under a field or item, separated from the answer by a dashed line.
// Input: the CheckLine elements. Output: the list.
function CheckList({ children }) {
  return <ul style={{ listStyle: 'none', margin: '6px 0 0', padding: '6px 0 0', borderTop: `1px dashed ${COLORS.rule}`, fontSize: '14px' }}>{children}</ul>;
}

// One intake field of the stored information panel: its name, whether it is required, its
// status, its answer, and its checklist (or, for a field without one, that it is filled once it
// has an answer). Without status information from the backend the plain row is shown.
// Inputs: the field key, its stored value, and its entry in field_status.intake (or undefined).
// Output: the field's box.
function IntakeField({ fieldKey, value, info }) {
  if (!info) return <StoredRow fieldKey={fieldKey} value={value} />;
  const empty = isEmptyValue(value);
  return (
    <StatusBox status={info.status}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px' }}>
        <span><span style={{ fontWeight: 600 }}>{keyLabel(fieldKey)}</span><RequiredTag required={info.required} /></span>
        <StatusText status={info.status} />
      </div>
      <div style={{ marginTop: '4px', color: empty ? COLORS.faint : COLORS.heading, overflowWrap: 'anywhere' }}>{displayValue(value)}</div>
      {info.checks.length === 0 ? (
        <div style={{ fontSize: '14px', color: COLORS.muted, marginTop: '4px' }}>Filled once it has an answer.</div>
      ) : (
        <CheckList>
          {info.checks.map((check) => (
            <CheckLine key={check.text} met={check.met} text={check.text} kind={check.must ? 'required' : 'optional'} />
          ))}
        </CheckList>
      )}
    </StatusBox>
  );
}

// The status of one goal, budget item or partner: its heading, its status, and which of the
// details it needs it has (with their values). The item's stored details are shown below it.
// Inputs: the heading ("Budget item 1"), whether one item is required, and the item's entry in
// field_status (its status and needed details). Output: the item's status box.
function ItemStatus({ heading, required, info }) {
  return (
    <StatusBox status={info.status}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px' }}>
        <span><span style={{ fontWeight: 600, color: COLORS.heading }}>{heading}</span><RequiredTag required={required} text="At least 1 required" /></span>
        <StatusText status={info.status} />
      </div>
      <CheckList>
        {info.requires.map((need) => (
          <CheckLine
            key={need.label}
            met={need.met}
            text={need.met ? `${capitalize(need.label)}: ${displayValue(need.value)}` : capitalize(need.label)}
            kind={need.label.includes(' or ') ? 'required (one of them)' : 'required'}
          />
        ))}
      </CheckList>
    </StatusBox>
  );
}

// A small heading above a group of stored rows.
// Input: the heading text. Output: the heading.
function StoredHeading({ children }) {
  return <h5 style={{ margin: '14px 0 6px', fontSize: '16px', letterSpacing: '0.04em', textTransform: 'uppercase', color: COLORS.muted }}>{children}</h5>;
}

// What the user is told when the server no longer has their session, and whether that has
// already been shown (so several failing requests show it only once)
const SESSION_EXPIRED_MESSAGE = 'Your session has expired because it was idle for too long or the server restarted. Click OK to start a new session.';
let sessionExpiredShown = false;

// Handles a session that has ended: tells the user, and once they click OK forgets the old
// session ID and reloads the page, which starts a new, empty session. Anything typed and not
// yet sent is lost.
function handleSessionExpired() {
  if (sessionExpiredShown) return;
  sessionExpiredShown = true;
  alert(SESSION_EXPIRED_MESSAGE);
  try { sessionStorage.removeItem(SESSION_KEY); } catch { /* storage unavailable */ }
  window.location.reload();
}

// True when the server says the session sent with a request has ended (HTTP 410).
// Input: a fetch response. Output: true or false.
function isSessionExpired(response) {
  return response.status === 410;
}

// The page finds out that its session has run out of idle time on its own, without waiting
// for the user to do something. One long timer is not reliable for that (browsers slow or
// freeze timers in hidden tabs, and a sleeping computer does not count its sleep), so the page
// keeps a deadline in wall-clock time and compares it with the clock often. When the deadline
// has passed, the server decides whether the session really has ended.
//
// sessionTiming: the idle limit and the check interval in milliseconds, once the server has
// told the page (null until then, in which case the page only learns on the next request).
// sessionDeadline: when the session is expected to end, as a wall-clock time in milliseconds.
// requestsInFlight: how many session requests are waiting for an answer.
// sessionExpiredWhileHidden: the session ended while the tab was hidden, so the message waits
// until the tab is visible (browsers can hold back an alert from a hidden tab).
let sessionTiming = null;
let sessionDeadline = null;
let sessionCheckRunning = false;
let requestsInFlight = 0;
let sessionExpiredWhileHidden = false;

// Moves the deadline to one idle limit after a moment of session use (the server counts a
// request from when it arrives). Input: the time of the use in milliseconds.
function noteSessionUse(at) {
  if (sessionTiming) sessionDeadline = at + sessionTiming.idleMs;
}

// Like fetch, for a request that carries the session ID: the answer counts as use of the
// session, so it moves the idle deadline. Inputs and output are the same as fetch's.
async function sessionFetch(url, options) {
  const startedAt = Date.now();
  requestsInFlight += 1;
  try {
    const response = await fetch(url, options);
    if (!isSessionExpired(response)) noteSessionUse(startedAt);
    return response;
  } finally {
    requestsInFlight -= 1;
  }
}

// Shows the session-expired message now, or when the tab is next visible if it is hidden.
function announceSessionExpired() {
  if (document.visibilityState === 'visible') {
    handleSessionExpired();
  } else {
    sessionExpiredWhileHidden = true;
  }
}

// If the idle deadline has passed, asks the server whether the session has really ended (a
// question that does not count as use of the session). If it has, the user is told. If it has
// not, the deadline is set again from the time the server says is left, which also corrects any
// difference between the page's clock and the server's. A page that has its settings and a
// session but no deadline yet is treated the same way (the deadline is worked out from the
// server's answer), so a missing deadline never stops the idle message. Does nothing before the
// deadline, while a request is running, or while another check is running. A failed check is
// tried again at the next check time.
async function checkSessionDeadline() {
  if (!sessionTiming || sessionExpiredShown) return;
  if ((sessionDeadline !== null && Date.now() < sessionDeadline) || sessionCheckRunning || requestsInFlight > 0) return;

  const id = readSessionId();
  if (!id) return;

  sessionCheckRunning = true;
  try {
    const response = await fetch(`${API_URL}/api/session/status?session_id=${encodeURIComponent(id)}`);
    if (isSessionExpired(response)) {
      announceSessionExpired();
      return;
    }
    const data = await readJson(response);
    if (Number.isFinite(data.seconds_left)) sessionDeadline = Date.now() + data.seconds_left * 1000 + 1000;
  } catch {
    /* the server could not be reached: the check is tried again at the next check time */
  } finally {
    sessionCheckRunning = false;
  }
}

// Runs when the tab becomes visible again: shows a message that was held back, or checks the
// deadline at once (a tab that was frozen or asleep ran no timers).
function handleVisibilityChange() {
  if (document.visibilityState !== 'visible') return;
  if (sessionExpiredWhileHidden) {
    handleSessionExpired();
  } else {
    checkSessionDeadline();
  }
}

// How often the page asks the server whether the submission is finished, in milliseconds
const PACKAGE_POLL_MS = 3000;

// How often the page asks the server whether its reply is ready, in milliseconds, and how many
// failed checks in a row are put up with before the wait is given up
const CHAT_POLL_MS = 2000;
const CHAT_POLL_MAX_FAILURES = 5;

// Waits the given time. Input: milliseconds. Output: a promise that resolves when it is over.
function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// Reads a server reply as JSON. A reply that is not JSON (for example an error page from a
// proxy) does not throw: it gives an object whose "detail" says what the status was.
// Input: a fetch response. Output: the parsed object.
async function readJson(response) {
  const text = await response.text();
  try {
    return JSON.parse(text);
  } catch {
    return { detail: `The server returned an unexpected reply (status ${response.status}).` };
  }
}

// Waits for the server to finish processing a message. The models can take longer than a web
// proxy waits for one reply, so the wait is a series of short requests, and no proxy time limit
// applies to it. A check that fails is tried again, up to CHAT_POLL_MAX_FAILURES times in a row.
// Inputs: the session ID, and a function that says whether to stop waiting.
// Output: the server's answer once it is no longer "pending" (state "done", "failed" or "none"),
// or null when the session has ended (the user has been told) or the wait was stopped.
// Throws an error when the server cannot be asked.
async function waitForChatResult(id, isCancelled) {
  let failures = 0;
  while (!isCancelled()) {
    await sleep(CHAT_POLL_MS);
    if (isCancelled()) return null;
    try {
      const response = await sessionFetch(`${API_URL}/api/chat/status?session_id=${encodeURIComponent(id)}`);
      if (isSessionExpired(response)) {
        handleSessionExpired();
        return null;
      }
      const data = await readJson(response);
      if (!response.ok) throw new Error(data.detail || 'The reply could not be checked.');
      failures = 0;
      if (data.state !== 'pending') return data;
    } catch (err) {
      failures += 1;
      console.error('Could not check whether the reply is ready, trying again:', err);
      if (failures >= CHAT_POLL_MAX_FAILURES) throw err;
    }
  }
  return null;
}

// Size of one line of text in the message box, and the space around the text, in pixels
const INPUT_LINE_HEIGHT = 28;
const INPUT_PADDING = 10;
const INPUT_BORDER = 1;

// Height of the conversation and stored information panels: the window's height less the menu
// bar, the page's padding and the panels' own padding, so both panels fill the screen, but
// never shorter than 580px
const PANEL_HEIGHT = 'max(580px, calc(100vh - 170px))';

export default function UnifiedChatIntake() {
  // The conversation, starting with the opening message: it asks the requester to confirm the
  // request is not already part of their budget before describing it
  const [messages, setMessages] = useState([
    { role: 'assistant', content: 'Hello! Before you start, please confirm that what you are requesting is not already part of your budget. Then tell me about your grant request in full sentences, and I will capture the details and ask about anything that is missing.' }
  ]);
  const [chatInput, setChatInput] = useState('');
  const [maxPromptLength, setMaxPromptLength] = useState(null);
  const [idleTimingLoaded, setIdleTimingLoaded] = useState(false);
  const inputRef = useRef(null);
  const logRef = useRef(null);
  const [loadingChat, setLoadingChat] = useState(false);
  const [questions, setQuestions] = useState([]);
  const [score, setScore] = useState(0);
  const [rangeLabel, setRangeLabel] = useState('');
  const [missingRequired, setMissingRequired] = useState([]);
  const [scoreAvailable, setScoreAvailable] = useState(true);
  const [dossier, setDossier] = useState({ intake: {} });
  const [dossierAvailable, setDossierAvailable] = useState(true);
  // Each field's status and checklist from the backend (field_status), or null before it arrives
  const [fieldStatus, setFieldStatus] = useState(null);
  const [sessionId, setSessionId] = useState(readSessionId);
  const [submitWarning, setSubmitWarning] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submissionPending, setSubmissionPending] = useState(false);

  // Every backend reply carries the session ID, the grant state and the score (0 to 1)
  const applySessionState = (data) => {
    if (data.session_id) {
      setSessionId(data.session_id);
      storeSessionId(data.session_id);
    }

    // A session reply counts as use of the session. When the page loads, the settings and the
    // session are requested together and either can be handled first: if the settings came first
    // and no session was stored yet, this is what sets the idle deadline. An existing deadline
    // is left as it is, because it was set from when the request started.
    if (sessionDeadline === null) noteSessionUse(Date.now());
    if (data.updated_dossier) {
      setDossier(data.updated_dossier);
      setDossierAvailable(true);
    }
    if (data.field_status) setFieldStatus(data.field_status);
    setQuestions(data.questions || []);
    setScore(Math.round((data.readiness_score || 0) * 100));
    setRangeLabel((data.readiness && data.readiness.label) || '');
    setMissingRequired((data.readiness && data.readiness.missing_required) || []);
    setScoreAvailable(true);
    setSubmitWarning(Boolean(data.readiness && data.readiness.submit_warning));
  };

  // Shows what the server answered for a message: the reply, or the fixed text when it could
  // not be processed. Inputs: the server's answer (state "done", "failed" or "none"), and the
  // text that was sent, which is given back to the message box when the message was not read
  // (null when it is not known, for example after the page was reloaded).
  const showChatResult = (data, sentText) => {
    if (data.state === 'failed') {
      setMessages(prev => [...prev, { role: 'assistant', content: data.message }]);
      if (sentText) setChatInput(sentText);
      return;
    }
    if (data.state !== 'done') return;

    setMessages(prev => [...prev, { role: 'assistant', content: data.reply }]);
    applySessionState(data);

    // The server answered but could not read the message: give the text back for a retry
    if (data.failed && sentText) setChatInput(sentText);
  };

  // Asks the backend for the longest message it accepts, so the limit has one source. Until
  // the answer arrives the box has no limit of its own, and the backend still enforces it.
  useEffect(() => {
    fetch(`${API_URL}/api/config`)
      .then(readJson)
      .then((data) => {
        if (Number.isInteger(data.max_prompt_length)) setMaxPromptLength(data.max_prompt_length);

        // The idle limit and check interval, so the page can tell the user when the session ends
        if (Number.isInteger(data.session_idle_seconds) && Number.isInteger(data.session_check_seconds)) {
          sessionTiming = { idleMs: data.session_idle_seconds * 1000, checkMs: data.session_check_seconds * 1000 };
          if (readSessionId()) noteSessionUse(Date.now());
          setIdleTimingLoaded(true);
        } else {
          console.warn('The page settings did not include the idle times, so the session-expired message is off until the page is reloaded.', data);
        }
      })
      .catch((err) => {
        // The backend still enforces the prompt limit, but without the idle times the page cannot
        // tell the user when their session ends
        console.warn('The page settings could not be loaded, so the prompt counter and the session-expired message are off until the page is reloaded.', err);
      });
  }, []);

  // Checks the idle deadline every check interval, when the tab becomes visible, when the window
  // gets focus, and when the network comes back
  useEffect(() => {
    if (!idleTimingLoaded) return undefined;

    const timer = setInterval(checkSessionDeadline, sessionTiming.checkMs);
    document.addEventListener('visibilitychange', handleVisibilityChange);
    window.addEventListener('focus', checkSessionDeadline);
    window.addEventListener('online', checkSessionDeadline);

    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      window.removeEventListener('focus', checkSessionDeadline);
      window.removeEventListener('online', checkSessionDeadline);
    };
  }, [idleTimingLoaded]);

  useEffect(() => {
    sessionFetch(`${API_URL}/api/dossier/current?session_id=${encodeURIComponent(readSessionId())}`)
      .then((res) => {
        if (isSessionExpired(res)) {
          handleSessionExpired();
          throw new Error("The session has expired.");
        }
        if (!res.ok) throw new Error("Could not pull initial dossier state.");
        return res.json();
      })
      .then((data) => applySessionState(data))
      .catch((err) => {
        console.error("Error connecting package dictionary map:", err);
        setScoreAvailable(false);
        setDossierAvailable(false);
      });
  }, []);

  // A page reload while a submission is running picks the wait up again
  useEffect(() => {
    const id = readSessionId();
    if (!id) return;
    sessionFetch(`${API_URL}/api/submit/status?session_id=${encodeURIComponent(id)}`)
      .then((res) => {
        if (isSessionExpired(res)) {
          handleSessionExpired();
          return {};
        }
        return readJson(res);
      })
      .then((data) => { if (data.state === 'pending') setSubmissionPending(true); })
      .catch(() => { /* no status yet: nothing to resume */ });
  }, []);

  // A page reload while a message is being processed picks the wait up again and shows the reply
  // when it is ready
  useEffect(() => {
    const id = readSessionId();
    if (!id) return undefined;
    let cancelled = false;
    let waiting = false;

    (async () => {
      try {
        const response = await sessionFetch(`${API_URL}/api/chat/status?session_id=${encodeURIComponent(id)}`);
        if (isSessionExpired(response)) {
          handleSessionExpired();
          return;
        }
        const data = await readJson(response);
        if (cancelled || data.state !== 'pending') return;

        waiting = true;
        setLoadingChat(true);
        const result = await waitForChatResult(id, () => cancelled);
        if (result && !cancelled) showChatResult(result, null);
      } catch (err) {
        console.error('Could not pick up the reply that was being written:', err);
      } finally {
        if (waiting && !cancelled) setLoadingChat(false);
      }
    })();

    return () => { cancelled = true; };
    // Runs once when the page loads, so it does not depend on the functions it calls
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // While a submission is running (its package is written, then the request is saved), asks the
  // server every few seconds and tells the user the result when it is finished. The wait is a
  // series of short requests, so no proxy time limit applies to it.
  useEffect(() => {
    if (!submissionPending) return undefined;
    let cancelled = false;

    const check = async () => {
      try {
        const response = await sessionFetch(`${API_URL}/api/submit/status?session_id=${encodeURIComponent(sessionId)}`);
        if (isSessionExpired(response)) {
          handleSessionExpired();
          return;
        }
        const data = await readJson(response);
        if (cancelled) return;

        if (!response.ok || data.state === 'none') {
          setSubmissionPending(false);
          alert('The server no longer has this submission. Check the Admin Database tab to see whether it was saved, or submit again.');
        } else if (data.state !== 'pending') {
          setSubmissionPending(false);
          alert(data.message);
        }
      } catch (err) {
        console.error('Could not check the package status, trying again:', err);
      }
    };

    const timer = setInterval(check, PACKAGE_POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [submissionPending, sessionId]);

  // Keeps the chat log scrolled to its newest entry: runs when a message is added and when
  // the "Reading your message..." indicator appears or disappears
  useEffect(() => {
    const log = logRef.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [messages, loadingChat]);

  // Fits the message box to its text: one line when empty, growing up to MAX_INPUT_LINES
  // lines, after which the box scrolls
  useEffect(() => {
    const box = inputRef.current;
    if (!box) return;
    const extra = 2 * (INPUT_PADDING + INPUT_BORDER);
    box.style.height = 'auto';
    box.style.height = `${Math.min(box.scrollHeight + 2 * INPUT_BORDER, MAX_INPUT_LINES * INPUT_LINE_HEIGHT + extra)}px`;
  }, [chatInput]);

  // Enter sends the message; Shift+Enter starts a new line (the box's normal behavior)
  const handleInputKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      handleSendMessage(e);
    }
  };

  // True while a submission is being sent or is running on the server
  const busy = submitting || submissionPending;

  const handleSendMessage = async (e) => {
    e.preventDefault();
    // Nothing is sent while a submission is running
    if (!chatInput.trim() || loadingChat || busy) return;

    setMessages(prev => [...prev, { role: 'user', content: chatInput }]);
    const currentInput = chatInput;
    setChatInput('');
    setLoadingChat(true);
    // The Send button is disabled while the prompt is processed, and a disabled button loses
    // the focus, which would send keyboard users back to the top of the page. The message box
    // stays usable, so the focus moves there.
    inputRef.current?.focus();

    try {
      const response = await sessionFetch(`${API_URL}/api/chat-and-extract`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: currentInput, session_id: sessionId })
      });

      if (isSessionExpired(response)) {
        handleSessionExpired();
        return;
      }
      const data = await readJson(response);
      if (!response.ok) throw new Error(data.detail || "Server error");

      // A message that never reaches a model is answered at once. Any other message was only
      // accepted: the page asks until its reply is ready (see waitForChatResult).
      let result = data;
      if (data.state === 'pending') {
        setSessionId(data.session_id);
        storeSessionId(data.session_id);
        result = await waitForChatResult(data.session_id, () => false);
        if (result === null) return;
      }
      showChatResult(result, currentInput);
    } catch (err) {
      console.error("Error sending message:", err);
      setMessages(prev => [...prev, { role: 'assistant', content: 'System error: The server could not be reached. Your message is still in the box below, so you can send it again.' }]);
      // Nothing typed is lost when a call fails
      setChatInput(currentInput);
    } finally {
      setLoadingChat(false);
    }
  };

  const finalizeSessionPackage = async () => {
    // A submission cannot start while a prompt is being processed or another submission runs
    if (busy || loadingChat) return;

    // Submitting a request with a low readiness score is allowed, but the user is warned first
    if (submitWarning && !window.confirm(`Your readiness score is ${score}%, so the grant writer may need to contact you for more information. Submit anyway?`)) {
      return;
    }

    setSubmitting(true);
    try {
      const response = await sessionFetch(`${API_URL}/api/submit`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId })
      });
      if (isSessionExpired(response)) {
        handleSessionExpired();
        return;
      }
      const data = await readJson(response);
      if (!response.ok) throw new Error(data.detail || "Submit failed");
      // The server only accepted the submission: it is saved once its package is written, and
      // the page keeps asking until then (see the effect above). Nothing is confirmed yet.
      setSubmissionPending(true);
    } catch (err) {
      alert(`Your request was not submitted. ${err.message}`);
    } finally {
      setSubmitting(false);
    }
  };

  const sendDisabled = loadingChat || busy;
  const submitDisabled = busy || loadingChat;

  return (
    <div style={{ display: 'grid', gridTemplateColumns: '1.1fr 0.9fr', gap: '24px', fontFamily: 'Segoe UI, sans-serif', textAlign: 'left', color: COLORS.text }}>

      {/* LEFT VIEW: Conversation */}
      <div style={{ background: COLORS.surface, border: `1px solid ${COLORS.border}`, borderRadius: '8px', padding: '20px 20px 8px', display: 'flex', flexDirection: 'column', height: PANEL_HEIGHT }}>
        {/* The conversation scrolls; tabIndex lets keyboard users reach it and scroll with the arrow keys */}
        <div ref={logRef} tabIndex={0} role="region" aria-label="Conversation" style={{ flex: 1, overflowY: 'auto', marginBottom: '15px' }} aria-live="polite">
          {messages.map((m, idx) => (
            <div key={idx} style={{ display: 'flex', justifyContent: m.role === 'user' ? 'flex-end' : 'flex-start', marginBottom: '12px' }}>
              <div style={{ maxWidth: '80%', padding: '10px 14px', borderRadius: '8px', fontSize: '18px', lineHeight: 1.5, whiteSpace: 'pre-wrap', backgroundColor: m.role === 'user' ? COLORS.userBubble : COLORS.panel, color: m.role === 'user' ? COLORS.userBubbleText : COLORS.text, border: `1px solid ${m.role === 'user' ? COLORS.userBubbleBorder : COLORS.rule}` }}>
                {m.content}
              </div>
            </div>
          ))}
          {loadingChat && (
            <div style={{ display: 'flex', justifyContent: 'flex-start', marginBottom: '12px' }}>
              <div style={{ padding: '10px 14px', borderRadius: '8px', fontSize: '18px', fontStyle: 'italic', backgroundColor: COLORS.panel, color: COLORS.muted, border: `1px solid ${COLORS.rule}` }}>
                Reading your message... this can take a minute.
              </div>
            </div>
          )}
        </div>

        {questions.length > 0 && (
          <div tabIndex={0} role="region" aria-label="Questions to answer next" style={{ background: COLORS.panel, padding: '10px 12px', borderRadius: '4px', marginBottom: '10px', maxHeight: '120px', overflowY: 'auto', border: `1px solid ${COLORS.rule}`, borderLeft: `4px solid ${COLORS.accent}`, fontSize: '16px' }}>
            <strong>Questions to answer next</strong>
            {questions.map((q, idx) => <div key={idx} style={{ marginTop: '4px' }}>{q}</div>)}
          </div>
        )}

        <form onSubmit={handleSendMessage} style={{ display: 'flex', gap: '10px', alignItems: 'flex-end' }}>
          <div style={{ flex: 1 }}>
            <textarea
              ref={inputRef}
              rows={1}
              value={chatInput}
              maxLength={maxPromptLength ?? undefined}
              disabled={busy}
              onChange={e => setChatInput(e.target.value)}
              onKeyDown={handleInputKeyDown}
              placeholder="Describe your grant request here (Shift+Enter for a new line)"
              aria-label="Message"
              aria-describedby="message-length"
              style={{ display: 'block', width: '100%', boxSizing: 'border-box', resize: 'none', overflowY: 'auto', fontFamily: 'inherit', fontSize: '18px', lineHeight: `${INPUT_LINE_HEIGHT}px`, padding: `${INPUT_PADDING}px`, borderRadius: '4px', border: `${INPUT_BORDER}px solid ${COLORS.controlBorder}`, color: COLORS.inputText, background: busy ? COLORS.inputDisabledBackground : COLORS.inputBackground, cursor: busy ? 'not-allowed' : 'text' }}
            />
            <div id="message-length" style={{ textAlign: 'right', fontSize: '14px', color: COLORS.muted, marginTop: '3px' }}>
              {chatInput.length}{maxPromptLength ? ` / ${maxPromptLength}` : ''}
            </div>
          </div>
          <button type="submit" disabled={sendDisabled} style={{ background: COLORS.button, color: COLORS.buttonText, border: 'none', padding: '10px 22px', marginBottom: '20px', borderRadius: '4px', fontWeight: 600, fontSize: '18px', cursor: sendDisabled ? 'not-allowed' : 'pointer', opacity: sendDisabled ? 0.5 : 1 }}>Send</button>
        </form>
      </div>

      {/* RIGHT VIEW: Readiness and stored information */}
      <div style={{ background: COLORS.panel, border: `1px solid ${COLORS.border}`, borderRadius: '8px', padding: '20px', display: 'flex', flexDirection: 'column', height: PANEL_HEIGHT, justifyContent: 'space-between' }}>
        {/* The score and stored information scroll; tabIndex lets keyboard users reach and scroll them */}
        <div tabIndex={0} role="region" aria-label="Readiness score and stored information" style={{ overflowY: 'auto', flex: 1 }}>

          <div style={{ marginBottom: '16px', background: COLORS.surface, padding: '15px', borderRadius: '6px', border: `1px solid ${COLORS.rule}` }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '6px', fontSize: '17px', fontWeight: 600 }}>
              <span id="readiness-score-title">Readiness score</span>
              <span>{scoreAvailable ? `${score}%` : 'Score unavailable'}</span>
            </div>
            {scoreAvailable && (
              <>
                <div
                  role="progressbar"
                  aria-labelledby={rangeLabel ? 'readiness-score-title readiness-range' : 'readiness-score-title'}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={score}
                  aria-valuetext={`${score}%${rangeLabel ? `, ${rangeLabel}` : ''}`}
                  style={{ background: COLORS.rule, height: '8px', borderRadius: '4px', overflow: 'hidden' }}
                >
                  <div style={{ width: `${score}%`, background: COLORS.accent, height: '100%', transition: 'width 0.4s ease' }} />
                </div>
                {/* The range is shown as text, not by color alone. Screen readers hear it as part
                    of the score bar's name (some, such as Narrator, do not read aria-valuetext), so
                    this copy is hidden from them to avoid reading it twice. */}
                <div id="readiness-range" aria-hidden="true" style={{ marginTop: '8px', fontSize: '17px', color: COLORS.text }}>{rangeLabel}</div>
                {/* Shown only while a required field is empty; hidden once all are filled in */}
                {missingRequired.length > 0 && (
                  <div role="alert" style={{ marginTop: '8px', fontSize: '16px', color: COLORS.danger, background: COLORS.dangerBackground, border: `1px solid ${COLORS.dangerBorder}`, borderRadius: '4px', padding: '6px 10px' }}>
                    <strong>Required information missing:</strong> {missingRequired.map(requiredLabel).join(', ')}
                  </div>
                )}
              </>
            )}
          </div>

          <h4 style={{ margin: '0 0 4px', fontSize: '18px', color: COLORS.heading }}>Stored Information</h4>
          {!dossierAvailable ? (
            <div style={{ marginTop: '8px', fontSize: '16px', color: COLORS.muted }}>Stored information unavailable</div>
          ) : (
            <>
              {/* What the status marks mean, shown once above the fields */}
              {fieldStatus && (
                <p style={{ fontSize: '14px', color: COLORS.muted, margin: '0 0 6px' }}>
                  ✓ Filled · ! Needs more detail · … Not checked yet · ○ Empty. Required fields must be filled before the request is Ready.
                </p>
              )}

              <StoredHeading>{keyLabel('intake')}</StoredHeading>
              {Object.entries(dossier?.intake || {}).map(([key, val]) => (
                <IntakeField key={key} fieldKey={key} value={val} info={fieldStatus?.intake?.[key]} />
              ))}

              {LIST_GROUPS.map(([group, itemHeading]) => {
                const items = dossier?.[group] || [];
                const groupStatus = fieldStatus?.[group];
                return (
                  <div key={group}>
                    <StoredHeading>{keyLabel(group)}</StoredHeading>
                    {items.length === 0 ? (
                      groupStatus ? (
                        // No items yet: whether one is required, and what makes one filled
                        <StatusBox status="empty">
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px' }}>
                            <span><span style={{ fontWeight: 600 }}>No {keyLabel(group).toLowerCase()} yet</span><RequiredTag required={groupStatus.required} text="At least 1 required" /></span>
                            <StatusText status="empty" />
                          </div>
                          <div style={{ fontSize: '14px', color: COLORS.muted, marginTop: '4px' }}>
                            A {groupStatus.item.toLowerCase()} is filled when it has: {groupStatus.requires.join(', ').toLowerCase()}.
                          </div>
                        </StatusBox>
                      ) : (
                        <StoredRow fieldKey={group} value={null} />
                      )
                    ) : (
                      items.map((item, index) => (
                        <div key={index} style={{ marginBottom: '8px' }}>
                          {groupStatus?.items?.[index] ? (
                            <ItemStatus heading={`${itemHeading} ${index + 1}`} required={groupStatus.required} info={groupStatus.items[index]} />
                          ) : (
                            <div style={{ fontSize: '16px', fontWeight: 600, color: COLORS.heading, margin: '6px 0 4px' }}>{itemHeading} {index + 1}</div>
                          )}
                          {Object.entries(item).map(([key, val]) => (
                            <StoredRow key={key} fieldKey={key} value={val} />
                          ))}
                        </div>
                      ))
                    )}
                  </div>
                );
              })}
            </>
          )}
        </div>

        <button onClick={finalizeSessionPackage} disabled={submitDisabled} style={{ background: COLORS.button, color: COLORS.buttonText, border: 'none', padding: '12px', borderRadius: '4px', cursor: submitDisabled ? 'not-allowed' : 'pointer', opacity: submitDisabled ? 0.5 : 1, fontWeight: 600, width: '100%', fontSize: '18px', marginTop: '12px' }}>
          {submitting ? 'Submitting...' : submissionPending ? 'Creating readiness package...' : 'Submit Request and Create Readiness Package'}
        </button>
      </div>

    </div>
  );
}
