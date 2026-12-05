# Event Log

This document explains the backend's event log (Specification 24): where it is written, what one line holds, what is never written, and what every event, outcome and code means.

The code is in `backend/event_log.py` (writing lines) and `backend/app.py` (deciding what to log).

## Where the log is

| Setting | Value | Set in |
|---|---|---|
| Folder | `logs/` in the project folder | `log_directory` in `config/app_config.json` |
| File | `grant_portal.log` | `event_log.LOG_FILE_NAME` |
| New file | Every midnight. The day's file is renamed with its date, for example `grant_portal.log.2026-11-23`. | `event_log.setup()` |
| Kept for | 90 days. Older files are deleted. | `log_retention_days` in `config/app_config.json` |
| Also shown | In the terminal that runs the backend | `event_log.setup(console=True)` |

The `logs/` folder is listed in `.gitignore`, so log files are never committed.

If the server was off overnight, the old file is renamed when the first new line is written, so there is still one file per day.

The web server (Uvicorn) prints its own lines, such as `"POST /api/chat-and-extract HTTP/1.1" 200 OK`, to the terminal only. Those lines are not part of this log.

## What one line looks like

```
2026-11-24 15:43:54,751 WARNING session=30abd25f3cece42c4fc55671452154ea user=- event=failure outcome=error step=extraction attempt=1 error_type=ConnectionError
```

| Part | Meaning |
|---|---|
| `2026-11-24 15:43:54,751` | Date and time, to the millisecond, in the server's time zone |
| `WARNING` | The level (see below) |
| `session=` | The chat session the event belongs to: a random ID made for each browser tab. `-` when the event has no session (server start, sign-in, dashboard). |
| `user=` | The signed-in dashboard user, taken from their sign-in token. `-` for requesters, who do not sign in. |
| `event=` | What happened (see [Events and outcomes](#events-and-outcomes)) |
| `outcome=` | How it ended |
| other `name=value` pairs | Details for that event, such as `step=`, `attempt=` or `request_id=` |

Every line has the same first four pairs, in the same order, so the log can be searched or filtered with simple tools. For example:

```powershell
Select-String -Path logs\grant_portal.log -Pattern "event=failure"
```

### Levels

| Level | Used for |
|---|---|
| `INFO` | Normal events: the server started, a session started, a request was saved |
| `WARNING` | Something went wrong, but the program handled it: one failed attempt that will be retried, a refused request, text removed from a message |
| `ERROR` | A step gave up for good, or a submission failed and nothing was saved |

## What the log never holds

These are left out on purpose:
- what a requester typed;
- any stored answer;
- passwords or sign-in tokens;
- the text or traceback of an error.

An error's text can repeat what was typed, or show addresses and other details. The log names only the error's type, such as `ConnectionError`, and the step it happened in.

**Every value is made safe before it is written** (`event_log.clean`):
- Any character that is not a letter, a digit or one of `. _ : @ / -` becomes `_`. A value can never add a space, a line break or a fake `name=value` pair to the line.
- A value longer than 64 characters is cut.
- An empty value is written as `-`.

So a session ID sent by a page, for example, cannot be used to write a fake log line.

## Events and outcomes

### Server

| Event | Outcome | Level | Details | Meaning |
|---|---|---|---|---|
| `server` | `started` | INFO | | The backend started and the log was set up |
| `server` | `stopped` | INFO | | The backend shut down normally. A start with no stop before it means the server was killed or crashed. |

### Sessions

| Event | Outcome | Level | Details | Meaning |
|---|---|---|---|---|
| `session` | `started` | INFO | | A page sent its first message or submit, and a new session was made |
| `session` | `expired` | INFO | `idle_seconds` | A session was removed after being idle longer than `session_idle_seconds`. Its data is gone. |
| `session` | `not_found` | WARNING | | A page used a session the server does not have, because it expired or the server restarted. The page is told its session ended (HTTP 410). |

### Chat messages

| Event | Outcome | Level | Details | Meaning |
|---|---|---|---|---|
| `chat` | `refused_pending` | WARNING | | A message arrived while the session's last message was still being read. It was refused (HTTP 409). |
| `extraction` | `near_context_limit` | WARNING | `prompt_tokens`, `context_tokens` | NuExtract's prompt used 90% or more of its context size (`extraction_context_tokens`). Ollama drops the start of a prompt that does not fit, so this warns before that happens. |
| `extraction` | `copied_example_removed` | WARNING | `group`, `field` | NuExtract copied an example from its own instructions into this field instead of the message. The value was not stored. |
| `extraction` | `instruction_text_removed` | WARNING | `fields` | Part of the message was addressed to the program (a prompt-injection attempt). The fields made from it were not stored, and the reply told the user. `fields` lists them as `group.field`, comma-separated, or `-` when no field was affected. The text itself is never logged. |
| `extraction` | `unsupported_item_removed` | INFO | `group` | A goal or partner was made from an ordinary sentence, not one the message named as a goal or partner, so it was not stored. `group` is `goals` or `partners`. |
| `ai_step` | `program_questions` | INFO | `step=reply` | Phi-4's questions failed the checks too many times (`reply_tries`), so the program's own plain questions were used for the ones that failed |

### Failures

#### `event=failure outcome=error` (WARNING)

One line for each failed attempt at a step. A step that is retried and then works leaves only these lines, with no `gave_up` line.

| Detail | Meaning |
|---|---|
| `step` | Where it failed (see [Step names](#step-names)) |
| `attempt` | Which attempt failed: 1 for the first, 2 for the first retry, and so on. Steps that are not retried always show 1. |
| `error_type` | The kind of error (see [Error types](#error-types)) |
| `user` | Filled in only for the `dashboard` and `download` steps |

#### `event=ai_step outcome=gave_up` (ERROR)

An AI step failed for good: every retry in the window failed, or Ollama could not be used at all. The user is shown a fixed message.

| Detail | Meaning |
|---|---|
| `step` | `extraction`, `judging` or `reply` |
| `kind` | Why, in one word (see [Failure kinds](#failure-kinds)) |
| `attempts` | How many attempts were made |
| `retried` | `yes` if it was retried; `no` if it stopped at once, because Ollama was unreachable or the model was missing |

### Submitting a request

| Event | Outcome | Level | Details | Meaning |
|---|---|---|---|---|
| `submit` | `refused_no_session` | WARNING | | Submit was pressed with no session (nothing was ever sent). Refused (HTTP 400). |
| `submit` | `refused_pending` | WARNING | | Submit was pressed while the same request was still being submitted. Refused (HTTP 409). |
| `submit` | `started` | INFO | | The request passed its checks, and the package is being written in the background |
| `submit` | `ready` | INFO | `request_id` | Saved with a full package: Phi-4's text and the submitted information |
| `submit` | `text_failed` | WARNING | `request_id` | Saved, but Phi-4 could not write the package text, so the package holds only the submitted information. A `failure` line with `step=package` comes before it. |
| `submit` | `no_package` | WARNING | `request_id` | Saved without any package, because the document itself could not be built |
| `submit` | `failed` | ERROR | `request_id=-` | Nothing was saved. A `failure` line with `step=submit` or `step=database` comes before it. |

### Dashboard and sign-in

| Event | Outcome | Level | Details | Meaning |
|---|---|---|---|---|
| `sign_in` | `success` | INFO | `user`, `role` | A dashboard account signed in |
| `sign_in` | `failed` | WARNING | | Wrong user name or password. The name that was tried is not logged. |
| `sign_out` | `success` | INFO | `user` | A signed-in user signed out |
| `sign_out` | `no_active_token` | INFO | `user=-` | Sign-out was sent with a token that had already ended. Nothing to do. |
| `dashboard_access` | `not_signed_in` | WARNING | | The dashboard was asked for without a valid sign-in (HTTP 401). This includes an expired token. |
| `dashboard_access` | `forbidden` | WARNING | `user` | A signed-in account without the dashboard role tried to use it (HTTP 403) |
| `dashboard` | `viewed` | INFO | `user`, `requests` | The dashboard table was loaded; `requests` is how many rows it showed |
| `package_download` | `success` | INFO | `user`, `request_id` | A readiness package was downloaded |
| `package_download` | `not_found` | INFO | `user`, `request_id` | The request has no package, or does not exist (HTTP 404) |

## Step names

The `step=` value on `failure` and `gave_up` lines.

| Step | What was running | Retried? | What the user sees |
|---|---|---|---|
| `extraction` | NuExtract reading a message into fields | Yes, within the retry window | Nothing was changed, with a message for the kind of failure, such as "Ollama couldn't be accessed, so your message was not read and nothing was changed." (`messages.EXTRACTION_FAILED`) |
| `judging` | Phi-4 checking answers against their checklists | Yes | The information is saved, the changed answers count as incomplete, the earlier questions stay, and the reply says why (`messages.REPLY_FAILED`) |
| `reply` | Phi-4 writing the reply and questions | Yes. After `reply_tries` unusable replies, the program's plain questions are used. | "Your information was saved, but …", with the program's own questions, if Phi-4 gave up |
| `chat` | Anything else while handling a message (an unexpected error) | No | "Your message could not be processed. Please try again." |
| `package` | Phi-4 writing the package text, or building the document | No | The package holds only the submitted information, and the message says why (`messages.PACKAGE_TEXT_FAILED`) |
| `submit` | Saving the request (after the package step) | No | "It could not be saved, so nothing was stored. Please try again." |
| `database` | The check made when Submit is pressed that PostgreSQL can be reached | No | "The database could not be reached. Please try again later." (HTTP 500) |
| `dashboard` | Reading the requests from PostgreSQL for the dashboard | No | "The submitted requests could not be loaded. Please try again.", with a Try again button |
| `download` | Reading a package from PostgreSQL | No | "The readiness package could not be downloaded. Please try again." |

The retry window, the delay between attempts and the time limit for one attempt are in `ai_retry` in `config/app_config.json`. A retry is not started if less than `min_attempt_seconds` of the window is left.

## Error types

`error_type=` is the name of the Python error class. These are the ones you are likely to see:

| Error type | Usual step | What it means | What to do |
|---|---|---|---|
| `ConnectionError` | extraction, judging, reply, package | Ollama could not be reached, or it dropped the connection | Start the Ollama desktop app. Do not start Ollama with `ollama serve` from a terminal: that caused "connection forcibly closed" failures in testing. |
| `RemoteProtocolError` | any AI step | Ollama closed the connection in the middle of an answer, often while swapping models | Usually works on the retry. If it repeats, restart the Ollama desktop app. |
| `ReadTimeout`, `TimeoutError` | any AI step | A model call took longer than `ai_retry.call_timeout_seconds` | Usually the models swapping on a slow or busy GPU. Retried automatically. |
| `ResponseError` | any AI step | Ollama answered with an error. A 404 means the model is not installed (`kind=model_missing`). | Install the model named in `config/app_config.json` with `ollama pull` |
| `FollowupError` | reply | Phi-4's reply or questions failed a check (see [Reasons an answer is unusable](#reasons-an-answer-is-unusable)). | Nothing: it is retried, then the program's own questions are used |
| `UnusableOutput` | extraction, judging, package | A model's answer failed a check (see the same section) | Nothing if it is occasional; it is retried |
| `JSONDecodeError` | extraction, judging | A model's answer was not readable JSON at all | Nothing if it is occasional; it is retried |
| `ValueError` | package | Phi-4 returned no suggestions for the Missing Information section | The package is built without Phi-4's text |
| `OperationalError` | submit, database, dashboard, download | PostgreSQL could not be reached, or the connection failed | Start PostgreSQL and check the connection settings |
| `InsufficientPrivilege` | dashboard, submit, download | The database user lacks permission on a table | Grant the database user access to the tables |
| Any other name, such as `KeyError` or `TypeError` | usually chat or package | A bug in the program | Reproduce it with the same steps and check the terminal output |

### Failure kinds

`kind=` on a `gave_up` line sorts the error into one word (`ollama_status.classify`). The same word picks the message the user sees.

| Kind | Error types | Meaning |
|---|---|---|
| `unreachable` | `ConnectionError` | Ollama is not running or cannot be reached. Not retried. |
| `model_missing` | `ResponseError` with status 404 | Ollama is running but does not have the model. Not retried. |
| `timeout` | `ReadTimeout`, `TimeoutError` | Calls kept running past their time limit until the retry window ended |
| `unusable` | `UnusableOutput`, `FollowupError`, `JSONDecodeError`, `ValueError` | The model kept giving answers that failed the checks |
| `other` | anything else | Any other error |

## Reasons an answer is unusable

Before anything a model writes is used, the program checks it (`backend/output_checks.py`). A failed check raises `UnusableOutput` (or `FollowupError` for replies) with one of the reasons below.

**The log shows only the error type, not the reason.** These reasons appear in error messages while testing, for example in the test runner's output.

**Reply and questions** (step `reply`; shown after "Phi-4 returned a reply that cannot be used:")

| Reason | What it catches |
|---|---|
| the reply is empty | No reply text |
| the reply contains braces, which means raw JSON | JSON instead of a sentence |
| the reply states the readiness score or range | The reply mentions the score or Ready / Not Ready, which only the page may show |
| the reply says the request was submitted | A false claim that the request was submitted |
| no questions were returned although information is still needed | No questions |
| fewer questions were returned than were asked for | Too few questions |
| a question is empty | A blank question |
| a question contains braces, which means raw JSON | JSON in a question |
| a question is too long | Over the length limit |
| a question asks for personal contact details | A phone number, email or address |
| a question about an item does not name the item | A question about a goal, budget item or partner that does not repeat its name |

**Judging** (step `judging`)

| Reason |
|---|
| the judgement is not a JSON object with a results list |
| a judgement result is not an object |
| a judgement result names a field or check that was not sent |
| a check was judged twice |
| a judgement result's met is not true or false |
| a check that was sent was not judged |

**Extraction** (step `extraction`)

| Reason |
|---|
| the extraction is not a JSON object |
| the extraction has none of the template's groups |

**Package text** (step `package`)

| Reason |
|---|
| the section text is empty |
| the section text is JSON, not prose |
| the section text is only its title |
| the suggestions are JSON, not prose |

## Reading a failure in the log

A message whose reply failed once and then worked:

```
15:27:44 WARNING session=… event=failure outcome=error step=reply attempt=1 error_type=FollowupError
```

There is no `gave_up` line, so the second attempt worked.

A message sent while Ollama was closed:

```
15:43:54 WARNING session=… event=failure outcome=error step=extraction attempt=1 error_type=ConnectionError
15:43:54 ERROR   session=… event=ai_step outcome=gave_up step=extraction kind=unreachable attempts=1 retried=no
```

It was not retried, because Ollama could not be reached, and the user was told to start Ollama.

A submission whose package text failed:

```
WARNING session=… event=failure outcome=error step=package attempt=1 error_type=ReadTimeout
WARNING session=… event=submit outcome=text_failed request_id=12
```

Request 12 was saved with a package that holds only the submitted information.

To follow one requester's whole visit, search for their session ID. Every line from that browser tab has the same `session=` value.
