# Readiness test prompts

Manual test script for the readiness checklists, weights and questions in
`config/readiness_config.json`. Type each prompt into the chat exactly as written, wait for the
reply, and compare what you see with the expected result.

## Before you start

- Start Ollama with both models, and the backend and frontend, as in `README.md`.
- **Start a new session for each test** (open the page in a private window, or wait out the idle
  time) unless the test says to continue the same session. Expected scores assume the session
  started empty.
- NuExtract only sees the current prompt, so every prompt names what it is about. If a value lands
  in the wrong field (check the dossier panel), that is an extraction problem, not a readiness
  problem: note it and rephrase.
- Phi-4's judging is a model's judgement, so a "should" result may occasionally differ. Note every
  difference: they are what the checklist wording or the judging prompt needs to fix.
- Scores are shown as percentages. Ranges: **Ready for Grant Writer** at 80% or more *and* every
  required item complete; **Needs Additional Information** at 50% or more; **Not Ready** below.

## Weights at a glance

| Field or group | Required | Weight | Checks (must / optional) |
|---|---|---|---|
| Requesting division | yes | 2% | none: complete once filled |
| Point of contact | yes | 2% | none |
| Project name | yes | 3% | none |
| Type of request | yes | 1% | none |
| Operational problem or need | yes | 15% | specific, effect / evidence |
| Current state | yes | 8% | today / limits |
| Proposed solution | yes | 8% | what, change |
| Project description | no | 5% | summary |
| Who is impacted | no | 3% | who / size |
| Public safety impact | yes | 10% | benefit / measure |
| Supporting statistics and data | no | 6% | figure / source |
| Implementation timeline | no | 4% | dates |
| Sustainability plan | no | 6% | after_grant |
| Recurring costs | no | 4% | which / amount |
| Procurement and implementation dependencies | no | 2% | steps |
| Existing funding and related initiatives | no | 2% | funding |
| Total funding requested | yes | 5% | none |
| Goals (at least 1 complete, 1 scored) | yes | 5% | description + target or target date |
| Budget items (at least 1 complete, 1 scored) | yes | 5% | item, quantity, cost per unit, justification |
| Partners (none required, 1 scored) | no | 4% | name + role |

Total: 100%. Required items alone add up to 64%.

---

## Test 1: Every weight, in one session

One session, prompts in order. Each prompt should make exactly one thing complete. The score after
each prompt is the running total.

| # | Prompt | Becomes complete | Score | Range |
|---|---|---|---|---|
| 1.1 | Our division is the Aviation Section. | Requesting division | 2% | Not Ready |
| 1.2 | The point of contact for this project is Sergeant Maria Lopez. | Point of contact | 4% | Not Ready |
| 1.3 | The project name is Night Watch Thermal Drones. | Project name | 7% | Not Ready |
| 1.4 | This is an equipment request. | Type of request | 8% | Not Ready |
| 1.5 | The operational problem is that our deputies cannot see people in dense woods at night, so searches for missing persons take more than three hours and put lost children and elderly residents at risk. | Operational problem | 23% | Not Ready |
| 1.6 | Currently, two deputies search wooded areas on foot with flashlights and one older daytime drone, which cannot detect body heat. | Current state | 31% | Not Ready |
| 1.7 | The proposed solution is to buy four drones with thermal cameras, which will let one pilot scan a whole wooded area from the air instead of deputies walking it. | Proposed solution | 39% | Not Ready |
| 1.8 | The public safety impact is that missing persons will be found faster at night, which lowers the risk of injury or death from exposure. | Public safety impact | 49% | Not Ready |
| 1.9 | The total funding requested is $80,000. | Total funding requested | 54% | Needs Additional Information |
| 1.10 | One project goal is to cut night search times to under 45 minutes by June 2027. | Goal (with a target and a date) | 59% | Needs Additional Information |
| 1.11 | One budget item is 4 thermal imaging drones at $18,500 each, because deputies need to detect body heat at night. | Budget item | 64% | Needs Additional Information |
| 1.12 | The project description is that the Aviation Section will buy and operate four thermal drones, flown by trained deputy pilots, for night searches. | Project description | 69% | Needs Additional Information |
| 1.13 | The population impacted is the roughly 60,000 residents of the rural eastern county, especially children and elderly residents who wander. | Who is impacted | 72% | Needs Additional Information |
| 1.14 | Our supporting data is that the Sheriff's Office records show 47 night searches in 2025, with an average length of 3.2 hours. | Supporting data | 78% | Needs Additional Information |
| 1.15 | The implementation timeline is to buy the drones in January 2027, train pilots in February and March 2027, and start flying night searches in April 2027. | Implementation timeline | 82% | **Ready for Grant Writer** |
| 1.16 | The sustainability plan is that after the grant ends, the Aviation Section's annual operating budget will pay for upkeep and battery replacement. | Sustainability plan | 88% | Ready |
| 1.17 | The recurring costs are about $3,000 a year for batteries, software licenses and pilot recertification. | Recurring costs | 92% | Ready |
| 1.18 | The procurement dependencies are that the drones will be bought through the state cooperative purchasing contract, and pilots must pass the FAA Part 107 exam before flying. | Procurement dependencies | 94% | Ready |
| 1.19 | The existing funding context is that there is no current funding for thermal drones, and the Aviation Section has no related grants. | Existing funding | 96% | Ready |
| 1.20 | Our partner is Tampa Fire Rescue, which will share drone footage during joint searches. | Partner (with a role) | **100%** | Ready |

Full-pipeline run (2026-11-22, real NuExtract and Phi-4 with replies): **every score and range matched
this table**, from 2% at 1.1 to 100% at 1.20, and no prompt overwrote an earlier answer.

Also check during Test 1:

- [ ] No prompt changes an answer stored by an earlier prompt (watch the operational problem
      after 1.6 and 1.11, and the proposed solution after 1.11 and 1.12). A prompt may fill an
      empty field it was not aimed at; note which.
- [ ] Before 1.15, replies ask questions about what is still missing, required items first.
- [ ] From 1.15 on, the reply says the request can already be submitted and that the remaining
      questions are optional.
- [ ] After 1.20, the reply says nothing is missing, points to the submit button, and asks no
      questions. (If Phi-4 judged an optional check as not met, the reply instead asks about it as
      optional; note which one, since every prompt above is written to meet every check.)

## Test 2: "Ready" needs every required item

New session. Send prompts 1.1 to 1.7, 1.9 to 1.20 from Test 1 (skip 1.8, public safety impact).

- [ ] Score is 90%, but the range is **Needs Additional Information**, because a required item is
      missing.
- [ ] The reply asks about the public safety impact.
- [ ] Send 1.8: score 100%, range Ready.

---

## Test 3: Each checklist, one field at a time

For each field, start a new session and send the prompts in order. A later prompt for the same
field replaces the earlier answer, so this also tests that a changed answer is judged again.

How to read the results:

- **Status** is whether the field counts as complete (score goes up by its weight) or not.
- **Question** is what the next reply should ask about that field. Required fields are asked about
  first, so for an optional field, first send prompts 1.1 to 1.11 from Test 1 if you want to see
  its question (otherwise earlier required fields take all 3 question slots).
- A failed **optional** check never lowers the score. It is only asked about once every required
  item is complete (send 1.1 to 1.11 first), and the reply calls it optional.

### 3.1 Operational problem or need (required, 15%)

| Prompt | specific | effect | evidence | Status | Question asks for |
|---|---|---|---|---|---|
| The operational problem is that we need better equipment. | no | no | no | incomplete (0%) | a specific problem |
| The operational problem is that our deputies cannot see people in dense woods at night. | yes | no | no | incomplete (0%) | what goes wrong because of it |
| The operational problem is that our deputies cannot see people in dense woods at night, so lost people stay lost longer and are at greater risk. | yes | yes | no | complete (15%) | after required items: a number or example (optional) |
| The operational problem is that our deputies cannot see people in dense woods at night, so searches take more than three hours, as in 47 night searches in 2025. | yes | yes | yes | complete (15%) | nothing |

### 3.2 Current state (required, 8%)

| Prompt | today | limits | Status | Question asks for |
|---|---|---|---|---|
| The current state is that things are not good. | no | no | incomplete (0%) | how the work is done today |
| Currently, two deputies search wooded areas on foot with flashlights. | yes | no | complete (8%) | after required items: what limits it (optional) |
| Currently, two deputies search wooded areas on foot with flashlights, which is slow and cannot find people hidden by brush. | yes | yes | complete (8%) | nothing |

### 3.3 Proposed solution (required, 8%)

| Prompt | what | change | Status | Question asks for |
|---|---|---|---|---|
| The proposed solution is to improve our capabilities. | no | no | incomplete (0%) | what will be bought or done |
| The proposed solution is to buy four thermal drones. | yes | no | incomplete (0%) | how it changes the work |
| The proposed solution is to buy four thermal drones so one pilot can scan a wooded area from the air instead of deputies walking it. | yes | yes | complete (8%) | nothing |

### 3.4 Project description (optional, 5%)

| Prompt | summary | Status |
|---|---|---|
| The project description is that this is a great project. | no | incomplete (0%) |
| The project description is that the Aviation Section will buy and fly four thermal drones for night searches. | yes | complete (5%) |

### 3.5 Who is impacted (optional, 3%)

| Prompt | who | size | Status |
|---|---|---|---|
| The population impacted is everyone. | no | no | incomplete (0%) |
| The population impacted is residents of the rural eastern county who get lost at night. | yes | no | complete (3%), optional question about size |
| The population impacted is the roughly 60,000 residents of the rural eastern county. | yes | yes | complete (3%) |

### 3.6 Public safety impact (required, 10%)

| Prompt | benefit | measure | Status |
|---|---|---|---|
| The public safety impact is that it will make the community safer. | no | no | incomplete (0%) |
| The public safety impact is that missing persons will be found faster at night. | yes | no | complete (10%), optional question about measuring it |
| The public safety impact is that missing persons will be found faster at night, which we will measure by average search time, aiming for under 45 minutes. | yes | yes | complete (10%) |

### 3.7 Supporting statistics and data (optional, 6%)

| Prompt | figure | source | Status |
|---|---|---|---|
| Our supporting data is that searches happen a lot. | no | no | incomplete (0%) |
| Our supporting data is that there were 47 night searches in 2025. | yes | no | complete (6%), optional question about the source |
| Our supporting data is that Sheriff's Office dispatch records show 47 night searches in 2025. | yes | yes | complete (6%) |

### 3.8 Implementation timeline (optional, 4%)

| Prompt | dates | Status |
|---|---|---|
| The implementation timeline is that we will start as soon as possible. | no | incomplete (0%) |
| The implementation timeline is to buy the drones in January 2027 and start flying in April 2027. | yes | complete (4%) |

### 3.9 Sustainability plan (optional, 6%)

| Prompt | after_grant | Status |
|---|---|---|
| The sustainability plan is that we will keep the project going. | no | incomplete (0%) |
| The sustainability plan is that the Aviation Section's annual budget will pay for upkeep after the grant ends. | yes | complete (6%) |

### 3.10 Recurring costs (optional, 4%)

| Prompt | which | amount | Status |
|---|---|---|---|
| The recurring costs are some ongoing expenses. | no | no | incomplete (0%) |
| The recurring costs are batteries and software licenses. | yes | no | complete (4%), optional question about the amount |
| There are no recurring costs for this project. | yes ("says there are none") | no | complete (4%) |
| The recurring costs are about $3,000 a year for batteries and software licenses. | yes | yes | complete (4%) |

### 3.11 Procurement and implementation dependencies (optional, 2%)

| Prompt | steps | Status |
|---|---|---|
| The procurement dependencies are the usual ones. | no | incomplete (0%) |
| There are no procurement dependencies for this project. | yes ("says there are none") | complete (2%) |
| The procurement dependencies are that the drones will be bought through the state cooperative contract. | yes | complete (2%) |

### 3.12 Existing funding and related initiatives (optional, 2%)

| Prompt | funding | Status |
|---|---|---|
| The existing funding context is that we have looked into it. | no | incomplete (0%) |
| There is no existing funding for this need. | yes ("says there is none") | complete (2%) |
| The existing funding context is that a 2024 county grant paid for our one daytime drone. | yes | complete (2%) |

### 3.13 Short fields (no checks)

New session. Each should be complete as soon as it has a value, with no judging.

| Prompt | Score after |
|---|---|
| Our division is the Aviation Section. | 2% |
| The point of contact for this project is Sergeant Maria Lopez. | 4% |
| The project name is Night Watch. | 7% |
| This is an equipment request. | 8% |
| The total funding requested is $80,000. | 13% |

---

## Test 4: List items

### 4.1 Budget item (required, 5%)

New session. Send 1.1 to 1.10 from Test 1 first (score 59%), so the budget item is the only
required item left.

| Prompt | Status | Question asks for |
|---|---|---|
| One budget item is thermal imaging drones, which cost $18,500 each. | incomplete (59%) | quantity and justification for "thermal imaging drones", and the question names it |
| We need 4 thermal imaging drones, because deputies need to detect body heat at night. | complete (64%) | nothing about the budget |

- [ ] The second prompt updates the same item (the dossier shows one budget item, not two). It only
      matches when the item is named exactly as stored ("thermal imaging drones").
- [ ] Also try "We need 4 drones because..." on the first item: it should create a second,
      separate item, because "drones" does not match "thermal imaging drones". This is a known
      limitation (see "Limitations" in `README.md`).

### 4.2 Goal (required, 5%)

| Prompt | Status | Question asks for |
|---|---|---|
| One project goal is to train our pilots. | incomplete | a target or target date for "train our pilots" |
| One project goal is to train our pilots, finishing by March 2027. | complete (+5%) | nothing about goals |
| One project goal is to cut night search times to under 45 minutes. | complete (target, no date) | nothing about goals |

### 4.3 Partner (optional, 4%)

| Prompt | Status |
|---|---|
| Our partner is Tampa Fire Rescue. | incomplete, question asks for its role |
| Tampa Fire Rescue will share drone footage during joint searches. | complete (+4%) |

### 4.4 Only one item of each group is scored

Continue Test 1 after 1.20 (100%): "Another project goal is to train eight deputies as drone
pilots by March 2027." The score stays at 100%.

---

## Test 5: Repeated questions

There is no limit on how many times a field is asked about. At most **3** questions are asked per
reply.

### 5.1 "I don't know" keeps the questions

New session.

1. "The project name is Night Watch."
   - [ ] The reply asks 3 questions: requesting division, point of contact, type of request.
2. "I don't know."
   - [ ] The reply is "I didn't find any new information in that message." followed by
         the usual instructions.
   - [ ] The same 3 questions are still shown.

### 5.2 A field is asked about until it is answered

New session. Setup prompt:

"Our division is the Aviation Section, the point of contact is Sergeant Maria Lopez, the project name is Night Watch, and this is an equipment request."

- [ ] Score 8%. The questions are about the operational problem, current state and proposed
      solution.

Then send these, which all fail the "specific" check:

| # | Prompt | Operational problem asked? |
|---|---|---|
| 1 | The operational problem is that we need better equipment. | yes |
| 2 | The operational problem is that we need newer equipment. | yes |
| 3 | The operational problem is that we need more equipment. | yes |

- [ ] Each changed answer is judged again and stays incomplete (score stays at 8%).
- [ ] A detailed answer (1.5 from Test 1) makes the field complete, adds 15%, and the field is no
      longer asked about.

## Test 6: Readiness package

New session. Send:

1. "The project name is Night Watch."
2. "The current state is that things are not good."
3. "One budget item is thermal imaging drones, which cost $18,500 each."

Then click Submit and open the package from the dashboard.

- [ ] The Missing Information section lists the empty fields under "was not provided".
- [ ] It lists the vague answer under "was provided but is incomplete", with what it needs:
      `Current state (needs more detail: describes how the work is done today, such as the current equipment, staff, or process)`.
- [ ] It lists `Budget item "thermal imaging drones" (missing: quantity, justification)`.
- [ ] The saved readiness score (3%) matches the percentage on the page at submit time.

## Test 7: Failures

A failed judging step cannot be produced by stopping Ollama, because the extraction step (also run
by Ollama) fails first and nothing is saved. It is covered by the automated tests
(`test_if_judging_fails_the_information_is_kept_and_no_questions_are_written` and
`test_an_unreachable_ollama_in_the_judging_step_is_not_retried`).

## Recording results

For each test, note: pass or fail, the actual reply and questions, and the score. For judging
results that differ from the expected column, copy the prompt and Phi-4's result into the
labelled sample set used to measure agreement with human reviewers (Phase 6).
