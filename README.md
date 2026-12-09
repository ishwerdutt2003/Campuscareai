# CampusCare AI — Smart University Grievance & Document Clearance Platform

**CampusCare AI** is an AI-assisted campus grievance management, predictive technician dispatch, and two-stage academic document clearance platform built with **Python (Flask)**, **SQLite3**, **Scikit-Learn NLP**, and the **Web Speech API**.

## Key Features

- **Multilingual Voice Copilot (`hi-IN` & `en-US`):** Session-protected voice-to-text grievance filing via the browser Web Speech API supporting Hindi, English, and Hinglish dictation.
- **AI Category & Urgency Prediction:** Classifies complaints into campus trades (Electrical, Plumbing, IT Support, Hostel, Carpentry, Academic, Library, Transport, Examination) with urgency scoring, sentiment detection, and SLA assignment.
- **Automated Technician Assignment & 6 Daily Time Slots:** Maps tickets to specialized campus technicians (`Ramesh Kumar`, `Suresh Pal`, `Vikas Sharma`, `Anita Devi`, `Mohan Singh`) across six 1-hour daily slots (`09:00 AM` to `06:00 PM`) with automatic next-day rollover.
- **Campus Building Route Optimization:** Clusters active tickets by campus building/block to minimize technician cross-campus transit.
- **OTP-Verified Closure & Photo Proof:** Generates a 4-digit `closure_otp` per ticket and supports resolution photo proof to prevent premature ticket closures.
- **Two-Stage Academic Document Clearance:** Paperless HOD -> Dean approval pipeline for Bonafide certificates, NOCs, and clearances with institutional reference numbers and QR verification.
- **Escalation & Accountability Matrix:** Automated 12h (HOD) and 24h (Dean) escalation tracking, Transparency Wall, Facility Pulse ratings, Lost & Found, Campus Broadcasts, and NAAC-ready reports.

## Tech Stack

- **Backend:** Python, Flask
- **Database:** SQLite3 (`data/complaints.db`, initialized automatically via `init_db()`)
- **AI / ML:** Scikit-Learn, Pandas, Joblib
- **Frontend:** Jinja2 templates, HTML5, CSS3, Bootstrap 5, Vanilla JS, Web Speech API
- **Documentation & Diagrams:** `python-docx`, Pillow (`generate_diagrams.py`, `Project_Synopsis.docx`, `Project_Report.docx`)

## Project Structure

```text
University_Complaint_AI/
├── app.py                                # Main Flask application & routes
├── fix_database.py                       # Database repair/migration helper
├── requirements.txt                      # Python dependencies
├── generate_diagrams.py                  # Architecture & workflow diagram generator
├── Project_Synopsis.docx                 # Complete Project Synopsis
├── Project_Report.docx                   # Complete Academic Project Report
├── CampusCare_AI_SIH2026_Presentation.pptx
├── templates/                            # Jinja2 HTML templates
├── static/                               # CSS, JS, diagrams, manifest.json
└── data/                                 # SQLite database directory (auto-created)
```

## Setup & Local Execution

1. **Clone the repository**
   ```bash
   git clone https://github.com/ishwerdutt2003/Campuscareai.git
   cd Campuscareai
   ```

2. **Create and activate a virtual environment**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Run the application**
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:5000/` in your browser. On first run, `init_db()` initializes the SQLite database tables and creates a default admin account (`admin@svsu.ac.in` / `admin123`).
