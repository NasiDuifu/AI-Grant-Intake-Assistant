# What is needed to be filled by Intake Form

# 1. Core Intake Request Fields  
Maps to: `intake_requests`

### **Required**
- `requesting_division`
- `project_point_of_contact`
- `project_name`
- `request_type`  
  Allowed values:  
  - `equipment`  
  - `technology`  
  - `training`  
  - `program`  
  - `personnel`  
  - `other`

### **Narrative Sections (free text)**
These are long-form narrative fields intended for AI-assisted writing.

- `operational_problem`
- `current_state`
- `proposed_solution`
- `project_description`
- `population_impacted`
- `public_safety_impact`
- `supporting_data`
- `implementation_timeline`
- `sustainability_plan`
- `recurring_costs_description`
- `procurement_dependencies`
- `existing_funding_context`

### **Budget Summary**
- `total_funding_requested` (numeric)

### **System-generated (not user input)**
- `readiness_score`
- `status`
- `created_at`
- `updated_at`

---

# 2. Goals / Objectives / Tasks / Action Steps  
Maps to: `goals_objectives`

The intake form must support a **hierarchical list** of items.

### **Required for each item**
- `level`  
  Allowed values:  
  - `goal`  
  - `objective`  
  - `task`  
  - `action_step`
- `description`

### **Optional**
- `is_measurable` (boolean)
- `target_metric`
- `target_date` (YYYY-MM-DD)
- `responsible_party`

---

# 3. Budget Line Items  
Maps to: `budget_line_items`

The intake form must allow users to add **multiple budget items**.

### **Required**
- `category`  
  Allowed values:  
  - `personnel`  
  - `fringe_benefits`  
  - `travel`  
  - `equipment`  
  - `supplies`  
  - `construction`  
  - `consultants_contracts`  
  - `other`  
  - `indirect_costs`
- `item_description`
- `quantity`
- `unit_cost`
- `total_cost`
- `justification`

### **Optional**
- `calculation_method`
- `is_nonexpendable_equipment` (boolean)
- `useful_life_years`
- `procurement_method`
- `daily_rate`

---

# 4. Partners / Stakeholders  
Maps to: `partners_stakeholders`

### **Required**
- `name`

### **Optional**
- `role`

---

# 5. Generated Packages (system-generated)
Maps to: `generated_packages`

Not user input — created when the system exports a grant package.

### **Fields**
- `file_path`
- `format`  
  Allowed values: `docx`, `txt`, `pdf`

---

# 📌 Summary

The intake form must collect:

- Core requester info  
- Narrative sections  
- Goals/objectives hierarchy  
- Budget line items  
- Partners/stakeholders  

The AI or backend must generate:

- Exported package records  

All fields map directly to the SQL schema in `/database/grants_and_intake_schema.sql` and the JSON schema in `/schemas/intake_form.schema.json`.

