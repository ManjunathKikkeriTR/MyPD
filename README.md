# Program Delivery Dashboard — Local Server

## Setup (one time)

1. **Install Python 3** (if not already installed): https://python.org/downloads

2. **Install Flask:**
   ```
   pip install flask
   ```
   Or using requirements.txt:
   ```
   pip install -r requirements.txt
   ```

3. **Place your database** in the same folder as `server.py`:
   ```
   program_delivery_dashboard_2.db   ← your database
   server.py
   requirements.txt
   static/
     dashboard.html
     form.html
   ```

## Running

```
python server.py
```

Then open your browser to:
- **Dashboard:** http://localhost:5000/
- **Data Form:**  http://localhost:5000/form

## What it does

- The Flask server reads and writes directly to `program_delivery_dashboard_2.db`
- Every Save / Delete in the form hits the API and updates the database immediately
- Refresh the dashboard at any time to see the latest data
- The server runs locally — no data leaves your machine

## Stopping

Press `Ctrl+C` in the terminal to stop the server.
