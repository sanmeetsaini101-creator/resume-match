"""Fictional resumes and job postings for demos and evaluation. All people, employers and
registration numbers are invented. Run `python samples/generate_samples.py` to build the PDFs."""

RESUMES = {
    "nurse_rpn": """Priya Nair
Registered Practical Nurse | Toronto, ON | priya.nair@example.com
SUMMARY
Registered Practical Nurse with 4 years in long-term care, focused on medication safety and wound care.
EXPERIENCE
Registered Practical Nurse, Maple Grove Long-Term Care (fictional), Toronto - 2021 to present
- Administer medications to 30 residents per shift and document all care in PointClickCare.
- Lead weekly wound-care rounds with the nurse practitioner; completed 40+ wound assessments.
- Trained 4 new staff on infection prevention and control procedures.
Personal Support Worker, Lakeside Home Care (fictional), Mississauga - 2018 to 2021
- Supported 8 clients a day with personal care, mobility and meal preparation.
EDUCATION
Practical Nursing Diploma, Humber Polytechnic, 2021
CERTIFICATIONS
Registered Practical Nurse (RPN), College of Nurses of Ontario
BLS for Healthcare Providers, Heart and Stroke Foundation, 2025
LANGUAGES
English (fluent), Malayalam (fluent)""",

    "psw_no_licence": """Daniel Okafor
Personal Support Worker | Brampton, ON | daniel.okafor@example.com
SUMMARY
Personal Support Worker with 5 years of experience in long-term care and home care.
EXPERIENCE
Personal Support Worker, Cedar Ridge Long-Term Care (fictional), Brampton - 2020 to present
- Provide personal care, feeding and mobility support for 12 residents per shift.
- Record daily care notes and vitals in PointClickCare.
- Recognized as Employee of the Quarter, Q2 2024.
Home Support Worker, CarePath Home Services (fictional), Toronto - 2019 to 2020
- Assisted seniors with daily living activities in their homes.
EDUCATION
Personal Support Worker Certificate, Sheridan College, 2019
CERTIFICATIONS
CPR Level C and Standard First Aid, 2024
Currently enrolled: Practical Nursing Diploma (expected 2027)""",

    "accountant": """Mei Lin Zhou
Staff Accountant | Toronto, ON | meilin.zhou@example.com
SUMMARY
Staff accountant with 3 years of full-cycle accounting experience in mid-sized companies.
EXPERIENCE
Staff Accountant, Northbridge Logistics (fictional) - 2022 to present
- Prepare month-end close entries, accruals and balance sheet reconciliations.
- Manage accounts payable for 200+ vendors using NetSuite.
- Built Excel models (pivot tables, XLOOKUP) to track freight cost variances.
Accounting Clerk, Bluewater Retail (fictional) - 2021 to 2022
- Processed invoices and supported the annual audit.
EDUCATION
Bachelor of Commerce, Accounting, Toronto Metropolitan University, 2021
CERTIFICATIONS
CPA PEP Core 2 completed (CPA candidate)""",

    "teacher_to_trainer": """Sofia Martinez
Grade 7 Teacher | Ottawa, ON | sofia.martinez@example.com
SUMMARY
Middle-school teacher with 6 years of experience designing engaging lessons for diverse learners.
EXPERIENCE
Grade 7 Teacher, Riverside Public School (fictional), Ottawa - 2019 to present
- Plan and deliver lessons for 28 students across math and science.
- Designed a project-based learning unit later adopted by 5 other teachers.
- Run monthly professional development sessions for staff on Google Classroom.
- Track student progress with assessment data and adjust instruction.
EDUCATION
Bachelor of Education, University of Ottawa, 2019
Bachelor of Science, Biology, Carleton University, 2017
SKILLS
Google Workspace, Google Classroom, Canva, public speaking, curriculum design""",

    "retail_supervisor": """Jordan Blake
Store Supervisor | Calgary, AB | jordan.blake@example.com
SUMMARY
Retail supervisor with 7 years of experience running high-volume store operations.
EXPERIENCE
Store Supervisor, Summit Outdoor Supply (fictional), Calgary - 2020 to present
- Supervise a team of 15 associates and build weekly schedules.
- Manage inventory counts and reduced shrink by 18% in 2023.
- Handle opening and closing, cash reconciliation and customer escalations.
Sales Associate, Summit Outdoor Supply (fictional) - 2017 to 2020
EDUCATION
Business Administration Diploma, SAIT, 2017
SKILLS
Microsoft Excel, Lightspeed POS, staff training, conflict resolution""",

    "cloud_engineer": """Sanjay Sample
Cloud Engineer | Toronto, ON | sanjay.sample@example.com
SUMMARY
Cloud engineer building serverless data pipelines on AWS.
EXPERIENCE
Cloud Engineer, Ironwood Analytics (fictional) - 2022 to present
- Built SAS data pipelines orchestrated with AWS Step Functions and AWS Lambda in Python.
- Implemented webhook integrations with HMAC signature verification for partner systems.
- Secured access to LLM endpoints with IAM roles and API authentication.
- Wrote infrastructure as code with AWS SAM and deployed through GitHub Actions.
Junior Developer, Brightline Software (fictional) - 2020 to 2022
- Maintained REST APIs in Python and PostgreSQL.
EDUCATION
Bachelor of Computer Science, York University, 2020
SKILLS
Python, AWS Lambda, Step Functions, DynamoDB, S3, IAM, SAM, Git, SQL""",
}

JOBS = {
    "rpn_ltc": """Registered Practical Nurse - Long-Term Care (fictional posting)
Willow Park Seniors Residence, Toronto

About the role
Provide resident-centred nursing care on a 32-bed unit.

Requirements
- Current registration with the College of Nurses of Ontario as an RPN is mandatory.
- Minimum 2 years of experience in long-term care.
- Experience documenting care in PointClickCare.
- Valid BLS/CPR certification.
- Strong knowledge of medication administration and infection prevention and control.

Assets
- Wound care training or certification is an asset.
- Ability to communicate in French is an asset.""",

    "senior_accountant": """Senior Accountant (fictional posting)
Harbourfront Manufacturing, Toronto

What you'll do
Own the month-end close, reconciliations and audit preparation for two entities.

Qualifications
- 4+ years of progressive accounting experience.
- Experience with month-end close, accruals and balance sheet reconciliations.
- Advanced Excel skills (pivot tables, lookups).
- Experience with NetSuite or a similar ERP.
- Experience preparing audit schedules and working with external auditors.

Nice to have
- CPA designation (or in progress) is preferred.
- Experience with intercompany accounting.""",

    "corporate_trainer": """Learning & Development Specialist (fictional posting)
Northstar Insurance, Ottawa

The role
Design and deliver training programs for 400 employees across three offices.

Requirements
- 3+ years of experience designing and delivering training or instruction.
- Experience creating learning materials and assessments.
- Excellent presentation and facilitation skills.
- Experience with a learning management system (LMS).

Preferred
- Experience with e-learning authoring tools such as Articulate 360.
- Experience training adult learners in a corporate setting.
- CPTD or similar training certification.""",

    "operations_manager": """Operations Manager (fictional posting)
Prairie Home Goods, Calgary

Responsibilities
Lead daily operations for a 40-person distribution and retail location.

Requirements
- 5+ years of retail or operations experience, including 2+ years supervising teams.
- Experience with inventory management and loss prevention.
- Scheduling and labour budgeting experience.
- Proficiency in Microsoft Excel.
- Valid Class 5 driver's licence is required for travel between sites.

Assets
- Experience with WMS software.
- Post-secondary education in business.""",

    "ai_engineer": """AI Engineer (fictional posting)
Lumen Health Tech, Toronto (hybrid)

You will build LLM-powered features on AWS.

Requirements
- 3+ years of software engineering experience with Python.
- Experience with AWS serverless services (Lambda, Step Functions, API Gateway).
- Experience building applications with large language models (prompting, structured outputs).
- Experience building retrieval-augmented generation (RAG) systems.
- Familiarity with LLM evaluation and testing practices.

Nice to have
- Experience with Amazon Bedrock.
- Experience with infrastructure as code (AWS SAM, CDK or Terraform).
- Experience with vector databases.""",
}
