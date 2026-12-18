# RS Flood Relief App (Prototype)

A mobile-friendly Flask + SQLite + Leaflet prototype built for a university pitch. It verifies flood victims against Sentinel-1 2025 Chenab flood mapping cells (Jhang area) and synthetic CNIC records, then routes claims to an admin approval queue.

> **Disclaimer:** Prototype using test data only. Do not enter real CNICs. Real-world identity verification will require official NADRA access through an authorised partner organisation (such as NDMA, PDMA, or a registered relief partner).

## How to Run
Double-click `run_app.bat` inside this folder, then open `localhost:5000` in your browser:
- **Victim Claim Page:** `localhost:5000`
- **Admin Panel:** `localhost:5000/admin/login` (default password: `admin123`)

## Configuration
All flood thresholds (`0.2`, `0.4`, `400 m`, `500 m`) and the admin password are stored in `config.py`.
