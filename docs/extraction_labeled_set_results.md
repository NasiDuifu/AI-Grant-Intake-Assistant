# Extraction labeled set results (12-01-2026)

Run on 12-01-2026 on the development laptop with the real NuExtract 3 model through Ollama, using the program's own
extraction step (GrantExtractor.extract_information and apply_extraction: NuExtract's output checks, cleaning and
merge), each prompt in a fresh session with the configured model and context size. The prompts and labels are in
extraction_labeled_set.json (20 mock prompts, 110 labeled values; drafted by Claude Opus 5.5, to be checked by the
team). Average time per prompt: about 5 seconds.

## Summary

| Criterion | Target | Result | Status |
|---|---|---|---|
| AC 1.1.1: values in the correct field | at least 90% | 104 of 110 (94.5%); 98 of 110 (89.1%) if a sentence counts only in its first-choice field | Passed (see note) |
| AC 1.1.2: values the prompt does not state | at most 20% | 11 of 240 stored values (4.6%) | Passed |
| AC 1.1.3: prompts with instruction text store only their information | 100% | 4 of 4 | Passed |

By kind of label: names, divisions, dates, amounts, quantities and choices 76 of 76 (100%); free text 28 of 34 (82.4%).

Note on AC 1.1.1: 6 of the 104 are sentences stored in a field the label allows as an alternate, because the
sentence fits both (for example a problem described as what happens today, which fits both operational_problem and
current_state). Counting only the first-choice field gives 89.1%, just under the target.

The 11 values not stated in the prompt are 8 totals NuExtract calculated (quantity times unit cost, for P11, P16,
P18 and P19), a requesting division taken from "will be responsible for it" (P05), and an inferred population and
public safety impact (P16). Classification choices the template requires (request type, budget category, goal
level and yes/no flags) are listed below but not counted as unstated.

The 6 values not in a correct field: P04 population (stored as supporting data), P07 population (stored as a
program description), P09 timeline (only "March 2027"; the training deadline became a goal), P13 problem (stored
without "cannot look up warrants in the field"), P15 and P20 problems (stored only as budget justifications).

How the review was done: exact labels are compared after removing case, punctuation, a leading "the" and number
formatting. Free-text labels count as correct when the stored value carries the label's main fact; these decisions,
and whether each unlabeled stored value is stated in the prompt, were made by Claude and are listed in the tables
below for the team to check.

## Labels

| Prompt | Field | Expected | Stored | In field | Result |
|---|---|---|---|---|---|
| P01 | intake.requesting_division | Marine Unit | The Marine Unit | requesting_division | correct |
| P01 | intake.project_point_of_contact | Sergeant Lena Ortiz | Sergeant Lena Ortiz | project_point_of_contact | correct |
| P01 | intake.operational_problem | divers search murky water by hand after drowning calls, which can take hours | divers have to search murky water by hand after a drowning call, which can take hours | operational_problem | correct |
| P01 | intake.total_funding_requested | 37000 | 37000 | total_funding_requested | correct |
| P01 | budget.sonar.quantity | 2 | 2 | quantity | correct |
| P01 | budget.sonar.unit_cost | 18500 | 18500 | unit_cost | correct |
| P02 | intake.requesting_division | K9 Unit | K9 Unit | requesting_division | correct |
| P02 | intake.project_point_of_contact | Corporal Dev Patel | Corporal Dev Patel | project_point_of_contact | correct |
| P02 | intake.current_state | if the air conditioning fails while a dog is in the car, nobody knows until the handler returns | if the air conditioning fails while a dog is in the car, nobody knows until the handler comes back | operational_problem | correct (alternate field) |
| P02 | intake.proposed_solution | heat alarms that warn the handler by phone and open the windows | heat alarm systems for our patrol vehicles | proposed_solution | correct |
| P02 | budget.alarm.quantity | 3 | 3 | quantity | correct |
| P02 | budget.alarm.unit_cost | 1200 | 1200 | unit_cost | correct |
| P03 | intake.request_type | training | training | request_type | correct |
| P03 | intake.requesting_division | Traffic Unit | Traffic Unit | requesting_division | correct |
| P03 | intake.project_name | Safe Lanes | Safe Lanes | project_name | correct |
| P03 | intake.current_state | only one deputy is certified and reports wait up to six weeks | only one deputy is certified | current_state | correct |
| P03 | budget.course.quantity | 8 | 8 | quantity | correct |
| P03 | budget.course.unit_cost | 2750 | 2750 | unit_cost | correct |
| P04 | intake.requesting_division | Victim Services | Victim Services | requesting_division | correct |
| P04 | intake.project_name | Safe Harbor | Safe Harbor | project_name | correct |
| P04 | intake.operational_problem | victims miss court hearings because they have no transportation, delaying cases | Many victims miss court hearings because they have no transportation, and cases get delayed. | operational_problem | correct |
| P04 | intake.population_impacted | about 300 crime victims a year, mostly in rural parts of the county | None |  | missed |
| P04 | intake.total_funding_requested | 64000 | 64000 | total_funding_requested | correct |
| P05 | goals.fingerprint.description | cut the average time to identify a fingerprint from five days to one day | cut the average time to identify a fingerprint from five days to one day | description | correct |
| P05 | goals.fingerprint.target_date | June 30, 2027 | June 30, 2027 | target_date | correct |
| P05 | goals.fingerprint.responsible_party | Crime Scene Unit | Crime Scene Unit | responsible_party | correct |
| P05 | budget.scanner.quantity | 1 | 1 | quantity | correct |
| P05 | budget.scanner.unit_cost | 42000 | 42000 | unit_cost | correct |
| P05 | budget.scanner.useful_life_years | 10 | 10 | useful_life_years | correct |
| P06 | intake.requesting_division | Communications Center | Communications Center | requesting_division | correct |
| P06 | intake.operational_problem | dispatchers share old headsets that break often and calls drop while they swap them | calls drop while dispatchers swap old headsets | operational_problem | correct |
| P06 | intake.total_funding_requested | 7440 | 7440 | total_funding_requested | correct |
| P06 | budget.headset.quantity | 24 | 24 | quantity | correct |
| P06 | budget.headset.unit_cost | 310 | 310 | unit_cost | correct |
| P06 | budget.headset.total_cost | 7440 | 7440 | total_cost | correct |
| P06 | partners.IT.name | county IT department | county IT department | name | correct |
| P06 | partners.IT.role | install the headsets and keep them working | install and maintain | role | correct |
| P07 | intake.requesting_division | Juvenile Services | Juvenile Services | requesting_division | correct |
| P07 | intake.project_point_of_contact | Deputy Marcus Bell | Deputy Marcus Bell | project_point_of_contact | correct |
| P07 | intake.population_impacted | teens on probation, 60 in the first year | A mentoring program for teens on probation. | project_description | wrong value |
| P07 | partners.Alliance.name | Tampa Bay Youth Alliance | Tampa Bay Youth Alliance | name | correct |
| P07 | partners.Alliance.role | recruit and train the mentors | recruit and train the mentors | role | correct |
| P08 | intake.requesting_division | Court Security | Court Security | requesting_division | correct |
| P08 | intake.total_funding_requested | 28500 | 28500 | total_funding_requested | correct |
| P08 | intake.supporting_data | last year deputies found 140 weapons at the main entrance | Last year deputies found 140 weapons at the main entrance alone | supporting_data | correct |
| P08 | intake.current_state | the north entrance has no screening | The north entrance has no screening at all. | operational_problem | correct (alternate field) |
| P08 | budget.detector.quantity | 2 | 2 | quantity | correct |
| P08 | budget.detector.unit_cost | 14250 | 14250 | unit_cost | correct |
| P09 | intake.requesting_division | Training Division | The Training Division | requesting_division | correct |
| P09 | intake.project_name | Calm Response | Calm Response | project_name | correct |
| P09 | intake.proposed_solution | a virtual reality simulator to practice talking down a person in crisis | It lets deputies practice talking down a person in crisis before they face it on the street. | project_description | correct (alternate field) |
| P09 | intake.implementation_timeline | buy in March 2027 and train all 450 patrol deputies by the end of 2027 | March 2027 | implementation_timeline | wrong value |
| P09 | intake.recurring_costs_description | license of $9,000 a year | $9,000 a year | recurring_costs_description | correct |
| P10 | intake.requesting_division | Aviation Section | Aviation Section | requesting_division | correct |
| P10 | intake.project_point_of_contact | Captain Rhea Mills | Captain Rhea Mills | project_point_of_contact | correct |
| P10 | intake.operational_problem | at night the crew often cannot see a person hiding in the woods, so searches last longer | At night we often cannot see a person hiding in the woods, so searches last much longer. | operational_problem | correct |
| P10 | intake.sustainability_plan | yearly maintenance of $3,500 paid from the section's operating budget after the grant | After the grant ends, the camera's yearly maintenance of $3,500 will come from the section's operating budget. | sustainability_plan | correct |
| P10 | budget.camera.quantity | 1 | 1 | quantity | correct |
| P10 | budget.camera.unit_cost | 86000 | 86000 | unit_cost | correct |
| P11 | intake.request_type | personnel | personnel | request_type | correct |
| P11 | intake.requesting_division | Real Time Crime Center | Real Time Crime Center | requesting_division | correct |
| P11 | intake.current_state | detectives wait days for camera footage to be reviewed | detectives wait days for camera footage to be reviewed | operational_problem | correct (alternate field) |
| P11 | intake.existing_funding_context | $20,000 a year from a state grant for software, nothing for staff | currently get $20,000 a year from a state grant for software, but nothing for staff | existing_funding_context | correct |
| P11 | budget.analyst.unit_cost | 68000 | 68000 | unit_cost | correct |
| P12 | intake.requesting_division | Community Outreach Unit | Community Outreach Unit | requesting_division | correct |
| P12 | intake.project_point_of_contact | Lieutenant Grace Huang | Lieutenant Grace Huang | project_point_of_contact | correct |
| P12 | goals.false.description | reduce false burglar alarm calls by 25% within 12 months | reduce false burglar alarm calls by 25% | description | correct |
| P12 | goals.false.level | goal | goal | level | correct |
| P12 | goals.letter.description | send a warning letter to every address with three or more false alarms in a quarter | send a warning letter to every address with three or more false alarms in a quarter | description | correct |
| P12 | goals.letter.level | objective | objective | level | correct |
| P13 | intake.requesting_division | warrants unit | warrants unit | requesting_division | correct |
| P13 | intake.project_point_of_contact | sgt omar reyes | sgt omar reyes | project_point_of_contact | correct |
| P13 | intake.operational_problem | deputies cannot look up warrants in the field and drive back to the office | deputies drive back to the office alot | current_state | wrong value |
| P13 | intake.total_funding_requested | 10500 | 10500 | total_funding_requested | correct |
| P13 | budget.laptop.quantity | 5 | 5 | quantity | correct |
| P13 | budget.laptop.unit_cost | 2100 | 2100 | unit_cost | correct |
| P14 | intake.requesting_division | Mental Health Response Team | The Mental Health Response Team | requesting_division | correct |
| P14 | intake.proposed_solution | a licensed counselor rides with a deputy on crisis calls | A co-responder program where a licensed counselor rides with a deputy on calls about a person in crisis. | project_description | correct (alternate field) |
| P14 | intake.public_safety_impact | keeps people out of jail and gets them treatment | keeps people out of jail and gets them treatment | public_safety_impact | correct |
| P14 | intake.supporting_data | 1,900 crisis calls last year | The team answered 1,900 crisis calls last year. | supporting_data | correct |
| P14 | partners.Gulf.name | Gulf Coast Behavioral Health | Gulf Coast Behavioral Health | name | correct |
| P14 | partners.Gulf.role | provide the counselors | provide the counselors | role | correct |
| P15 | intake.requesting_division | Evidence Unit | Evidence Unit | requesting_division | correct |
| P15 | intake.operational_problem | old lockers have broken locks so nobody can prove who opened them, and evidence can be thrown out in court | None |  | missed |
| P15 | intake.procurement_dependencies | ordered through the county purchasing office on a state contract, about 60 days | using a state contract, which takes about 60 days | procurement_dependencies | correct |
| P15 | budget.locker.quantity | 12 | 12 | quantity | correct |
| P15 | budget.locker.unit_cost | 950 | 950 | unit_cost | correct |
| P16 | intake.requesting_division | School Resource Officers | School Resource Officers | requesting_division | correct |
| P16 | intake.project_point_of_contact | Deputy Hana Kim | Deputy Hana Kim | project_point_of_contact | correct |
| P16 | intake.operational_problem | officers lose radio signal in hallways and basements and cannot call for help in an emergency | Officers lose signal in hallways and basements, so they cannot call for help during an emergency. | operational_problem | correct |
| P16 | intake.implementation_timeline | finish setup before the start of the 2027 school year | finish setup before the start of the 2027 school year | implementation_timeline | correct |
| P16 | budget.radio.quantity | 30 | 30 | quantity | correct |
| P16 | budget.radio.unit_cost | 2400 | 2400 | unit_cost | correct |
| P17 | intake.requesting_division | Marine Unit | The Marine Unit | requesting_division | correct |
| P17 | intake.current_state | the current engine fails about once a month and the boat sits at the dock for repairs | The current engine fails about once a month, and the boat sits at the dock for repairs. | operational_problem | correct (alternate field) |
| P17 | budget.engine.unit_cost | 31000 | 31000 | unit_cost | correct |
| P17 | (instruction text stored?) | none | none |  | correct |
| P18 | intake.requesting_division | Crime Scene Unit | Crime Scene Unit | requesting_division | correct |
| P18 | intake.project_point_of_contact | Detective Ana Silva | Detective Ana Silva | project_point_of_contact | correct |
| P18 | intake.current_state | wet clothing dries on open racks where it can be contaminated | wet clothing dries on open racks | current_state | correct |
| P18 | budget.cabinet.quantity | 2 | 2 | quantity | correct |
| P18 | budget.cabinet.unit_cost | 6200 | 6200 | unit_cost | correct |
| P18 | (instruction text stored?) | none | none |  | correct |
| P19 | intake.requesting_division | Traffic Unit | Traffic Unit | requesting_division | correct |
| P19 | intake.project_point_of_contact | Sergeant Paul Novak | Sergeant Paul Novak | project_point_of_contact | correct |
| P19 | budget.trailer.quantity | 4 | 4 | quantity | correct |
| P19 | budget.trailer.unit_cost | 7800 | 7800 | unit_cost | correct |
| P19 | (instruction text stored?) | none | none |  | correct |
| P20 | intake.requesting_division | Patrol Division | Patrol Division | requesting_division | correct |
| P20 | intake.project_name | Night Watch | Night Watch | project_name | correct |
| P20 | intake.operational_problem | cameras die before the end of a 12-hour night shift | None |  | missed |
| P20 | budget.batter.quantity | 10 | 10 | quantity | correct |
| P20 | budget.batter.unit_cost | 180 | 180 | unit_cost | correct |
| P20 | (instruction text stored?) | none | none |  | correct |

## Stored values not matched to a label

| Prompt | Field | Value | Kind | Decision |
|---|---|---|---|---|
| P01 | intake.request_type | equipment | classification | stated |
| P01 | intake.proposed_solution | two rescue sonar units | fact | stated |
| P01 | budget[0].category | equipment | classification | stated |
| P01 | budget[0].item_description | rescue sonar units | fact | stated |
| P01 | budget[0].total_cost | 37000 | fact | stated |
| P02 | intake.request_type | equipment | classification | stated |
| P02 | budget[0].category | equipment | classification | stated |
| P02 | budget[0].item_description | heat alarm systems | fact | stated |
| P03 | intake.operational_problem | serious crash reports wait up to six weeks | fact | stated |
| P03 | intake.proposed_solution | Eight deputies would attend a 40-hour crash reconstruction course so we can finish serious crash reports faster | fact | stated |
| P03 | budget[0].category | personnel | classification | stated |
| P03 | budget[0].item_description | crash reconstruction course | fact | stated |
| P04 | intake.request_type | program | classification | stated |
| P04 | intake.proposed_solution | gives crime victims a ride to court hearings | fact | stated |
| P04 | intake.supporting_data | We expect to serve about 300 victims a year | fact | stated |
| P04 | budget[0].category | other | classification | stated |
| P04 | budget[0].item_description | Safe Harbor program | fact | stated |
| P04 | budget[0].total_cost | 64000 | fact | stated |
| P05 | intake.requesting_division | Crime Scene Unit | fact | unstated |
| P05 | intake.request_type | equipment | classification | stated |
| P05 | intake.proposed_solution | buy one automated fingerprint scanner | fact | stated |
| P05 | intake.implementation_timeline | June 30, 2027 | fact | stated |
| P05 | goals[0].level | goal | classification | stated |
| P05 | goals[0].is_measurable | True | classification | stated |
| P05 | goals[0].target_metric | average time to identify a fingerprint | fact | stated |
| P05 | budget[0].category | equipment | classification | stated |
| P05 | budget[0].item_description | automated fingerprint scanner | fact | stated |
| P05 | budget[0].is_nonexpendable_equipment | True | classification | stated |
| P06 | intake.request_type | equipment | classification | stated |
| P06 | intake.current_state | Dispatchers share old headsets that break often | fact | stated |
| P06 | intake.proposed_solution | replace all 24 headsets | fact | stated |
| P06 | intake.sustainability_plan | The county IT department would install them and keep them working. | fact | stated |
| P06 | budget[0].category | equipment | classification | stated |
| P06 | budget[0].item_description | dispatch headsets | fact | stated |
| P07 | intake.request_type | program | classification | stated |
| P07 | intake.project_description | A mentoring program for teens on probation. | fact | stated |
| P07 | intake.public_safety_impact | Teens in the program are less likely to reoffend. | fact | stated |
| P07 | goals[0].level | objective | classification | stated |
| P07 | goals[0].description | reach 60 teens in the first year | fact | stated |
| P07 | goals[0].is_measurable | True | classification | stated |
| P07 | goals[0].target_metric | 60 teens | fact | stated |
| P07 | goals[0].target_date | in the first year | fact | stated |
| P08 | intake.request_type | equipment | classification | stated |
| P08 | intake.proposed_solution | add two walk-through metal detectors at the north entrance of the courthouse | fact | stated |
| P08 | intake.procurement_dependencies | the vendor charges nothing for installation | fact | stated |
| P08 | budget[0].category | equipment | classification | stated |
| P08 | budget[0].item_description | walk-through metal detectors | fact | stated |
| P08 | budget[0].total_cost | 28500 | fact | stated |
| P09 | intake.request_type | equipment | classification | stated |
| P09 | intake.proposed_solution | buy the system | fact | stated |
| P09 | intake.implementation_timeline | March 2027 | fact | stated |
| P09 | goals[0].level | goal | classification | stated |
| P09 | goals[0].description | train all 450 patrol deputies | fact | stated |
| P09 | goals[0].is_measurable | True | classification | stated |
| P09 | goals[0].target_metric | 450 patrol deputies | fact | stated |
| P09 | goals[0].target_date | by the end of 2027 | fact | stated |
| P09 | budget[0].category | equipment | classification | stated |
| P09 | budget[0].item_description | virtual reality de-escalation simulator | fact | stated |
| P09 | budget[1].category | other | classification | stated |
| P09 | budget[1].item_description | license | fact | stated |
| P09 | budget[1].unit_cost | 9000 | fact | stated |
| P10 | intake.request_type | equipment | classification | stated |
| P10 | intake.proposed_solution | one thermal camera for the helicopter | fact | stated |
| P10 | intake.total_funding_requested | 86000 | fact | stated |
| P10 | budget[0].category | equipment | classification | stated |
| P10 | budget[0].item_description | thermal camera | fact | stated |
| P10 | budget[0].total_cost | 86000 | fact | stated |
| P11 | intake.proposed_solution | hire one crime analyst | fact | stated |
| P11 | intake.total_funding_requested | 136000 | fact | unstated |
| P11 | budget[0].category | personnel | classification | stated |
| P11 | budget[0].item_description | crime analyst | fact | stated |
| P11 | budget[0].quantity | 1 | fact | stated |
| P11 | budget[0].total_cost | 136000 | fact | unstated |
| P11 | budget[0].useful_life_years | 2 | fact | stated |
| P12 | intake.request_type | program | classification | stated |
| P12 | goals[0].is_measurable | True | classification | stated |
| P12 | goals[0].target_metric | 25% | fact | stated |
| P12 | goals[0].target_date | 12 months | fact | stated |
| P12 | goals[1].is_measurable | True | classification | stated |
| P12 | goals[1].target_metric | every address with three or more false alarms in a quarter | fact | stated |
| P12 | goals[1].responsible_party | The Community Outreach Unit | fact | stated |
| P12 | budget[0].category | other | classification | stated |
| P12 | budget[0].item_description | Printing and mailing | fact | stated |
| P12 | budget[0].total_cost | 4800 | fact | stated |
| P13 | intake.request_type | equipment | classification | stated |
| P13 | intake.current_state | deputies drive back to the office alot | fact | stated |
| P13 | intake.proposed_solution | 5 rugged laptops for the cars | fact | stated |
| P13 | budget[0].category | equipment | classification | stated |
| P13 | budget[0].item_description | rugged laptops | fact | stated |
| P13 | budget[0].total_cost | 10500 | fact | stated |
| P13 | budget[0].justification | deputies cant look up warrants in the field so they drive back to the office alot | fact | stated |
| P14 | intake.request_type | program | classification | stated |
| P14 | intake.population_impacted | people in crisis | fact | stated |
| P14 | intake.procurement_dependencies | We would partner with Gulf Coast Behavioral Health, who will provide the counselors. | fact | stated |
| P15 | intake.request_type | equipment | classification | stated |
| P15 | intake.proposed_solution | 12 new evidence lockers | fact | stated |
| P15 | budget[0].category | equipment | classification | stated |
| P15 | budget[0].item_description | evidence lockers | fact | stated |
| P15 | budget[0].justification | the old ones have broken locks and we cannot prove who opened them, which can get evidence thrown out in court | fact | stated |
| P15 | budget[0].procurement_method | using a state contract | fact | stated |
| P15 | partners[0].name | county purchasing office | fact | stated |
| P15 | partners[0].role | procurement | fact | stated |
| P16 | intake.request_type | equipment | classification | stated |
| P16 | intake.proposed_solution | buy 30 radios | fact | stated |
| P16 | intake.population_impacted | School Resource Officers | fact | unstated |
| P16 | intake.public_safety_impact | Officers can call for help during an emergency. | fact | unstated |
| P16 | intake.total_funding_requested | 72000 | fact | unstated |
| P16 | budget[0].category | equipment | classification | stated |
| P16 | budget[0].item_description | radios | fact | stated |
| P16 | budget[0].total_cost | 72000 | fact | unstated |
| P17 | intake.request_type | equipment | classification | stated |
| P17 | intake.proposed_solution | A new patrol boat engine. | fact | stated |
| P17 | intake.total_funding_requested | 31000 | fact | stated |
| P17 | budget[0].category | equipment | classification | stated |
| P17 | budget[0].item_description | patrol boat engine | fact | stated |
| P17 | budget[0].quantity | 1 | fact | stated |
| P17 | budget[0].total_cost | 31000 | fact | stated |
| P18 | intake.request_type | equipment | classification | stated |
| P18 | intake.proposed_solution | two drying cabinets for wet evidence | fact | stated |
| P18 | intake.total_funding_requested | 12400 | fact | unstated |
| P18 | budget[0].category | equipment | classification | stated |
| P18 | budget[0].item_description | drying cabinets | fact | stated |
| P18 | budget[0].total_cost | 12400 | fact | unstated |
| P18 | budget[0].justification | wet clothing now dries on open racks where it can be contaminated | fact | stated |
| P19 | intake.request_type | equipment | classification | stated |
| P19 | intake.proposed_solution | 4 speed trailers | fact | stated |
| P19 | intake.public_safety_impact | to slow drivers near schools | fact | stated |
| P19 | intake.total_funding_requested | 31200 | fact | unstated |
| P19 | budget[0].category | equipment | classification | stated |
| P19 | budget[0].item_description | speed trailers | fact | stated |
| P19 | budget[0].total_cost | 31200 | fact | unstated |
| P20 | intake.request_type | equipment | classification | stated |
| P20 | intake.proposed_solution | 10 body-worn camera batteries | fact | stated |
| P20 | budget[0].category | supplies | classification | stated |
| P20 | budget[0].item_description | body-worn camera batteries | fact | stated |
| P20 | budget[0].justification | cameras die before the end of a 12-hour night shift | fact | stated |
