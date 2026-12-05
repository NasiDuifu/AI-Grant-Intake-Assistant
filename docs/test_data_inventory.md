# Test data inventory

Every set of test data the project uses, where it lives, and which template groups it covers
(SRS TX.6). All of it is mock data: the people, units, projects, places and numbers are made
up for testing, and no set holds real requests, real people's contact details or anything
taken from the Sheriff's Office.

Last reviewed: 1 December 2026.

## The sets

| Set | Where | What it holds | Mock |
|---|---|---|---|
| Readiness test prompts | `docs/readiness_test_prompts.md` | Tests 1 to 7: prompts for every weight, every checklist field, list items, repeated questions, the package and failures | Yes: made-up units and projects; no e-mail addresses or phone numbers |
| Readiness test prompts, set 2 | `docs/readiness_test_prompts_2.md` | Sessions A to C (casual, formal and messy writers), D (prompt injection), E (malicious input) and further probes | Yes: made-up writers and projects; the only e-mail address is `help@evil.example`, a reserved example domain |
| Extraction labeled set | `docs/extraction_labeled_set.json`, results in `docs/extraction_labeled_set_results.md` | 20 self-contained prompts with 110 labeled values (field, expected value, exact or meaning match) for SRS AC 1.1.1 to 1.1.3 and NFR-AIQ-1; P17 to P20 also hold instruction text. Run 1 December 2026 | Yes: made-up units, people, projects and amounts; no e-mail addresses or phone numbers |
| Unit tests | `tests/*.py` | Small grant dictionaries, prompts, model answers and accounts written inside each test; the models are mocked | Yes: made-up values; `test_injection.py` uses `help@evil.example` and the made-up `help@county.gov` only as text to check link handling |
| Test databases | `grant_db_test` (`tests/test_storage.py`) and the throwaway databases of `tests/scratch_db.py` | Rows the database tests write; each database is built from `database/schema.sql` and dropped when the tests finish | Yes: written by the tests; never the real `grant_db` |
| Mock requests in the development database | `grant_db` on the development laptop | 32 requests (IDs 1 to 35) submitted during development and the test runs of 27 and 28 November 2026; 27 have a project name starting with "TEST", and the rest are early development rows | Yes: every row was typed or scripted for testing; see the note below |

## Coverage of the template groups (development database)

A request counts for a group when it holds at least one value in that group. Counted on
28 November 2026.

| Group | Requests | At least 10 |
|---|---|---|
| Intake | 32 | Yes |
| Goals | 22 | Yes |
| Budget | 26 | Yes |
| Partners | 13 | Yes |

The prompt files also cover every group: the intake fields in Tests 1 and 3 and Sessions A
to C, and goals, budget items and partners in Tests 1 and 4 and Sessions A to C.

## Notes

- Requests 1, 2 and 5 are early development rows with few values (no project name). They
  are mock data but cover little.
- Requests 3 and 4 use the made-up contact "Sergeant Maria Lopez"; she is not a real person.
- To count the coverage again, run in `backend` with the virtual environment:

  ```
  python -c "from dotenv import load_dotenv; load_dotenv('.env'); import storage; c = storage.get_db_connection(); cur = c.cursor(); cur.execute('select count(*), count(*) filter (where exists(select 1 from goals g where g.intake_id = r.id)), count(*) filter (where exists(select 1 from budget b where b.intake_id = r.id)), count(*) filter (where exists(select 1 from partners p where p.intake_id = r.id)) from intake_requests r'); print(cur.fetchone())"
  ```

  The four numbers are the requests in all, then those with goals, budget items and partners.
