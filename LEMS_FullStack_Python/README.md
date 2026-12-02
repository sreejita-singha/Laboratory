# Laboratory Equipment Management System (LEMS v1.0)
**Prepared by:** Sreejita Singha Roy | Techno Main Salt Lake  
**Tech Stack:** Python 3 (Flask), SQLite Relational Database (`lems.db`), HTML5/CSS3/Vanilla JS

## How to Run Locally
1. Extract this ZIP archive and open a terminal inside `LEMS_FullStack_Python/`.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Start the Python Flask server (automatically initializes `lems.db` with the 4 Data Dictionary tables `users`, `equipment`, `transactions`, `purchases`, plus `audit_logs`):
   ```bash
   python app.py
   ```
4. Open your browser at: `http://127.0.0.1:5000`
