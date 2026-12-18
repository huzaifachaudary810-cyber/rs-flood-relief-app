import csv
import os
import sqlite3
from openpyxl import load_workbook
import config


def get_db():
    conn = sqlite3.connect(config.DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create tables and load CSV/XLSX test data on first run."""
    conn = get_db()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS flood_cells (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            flooded_fraction REAL NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_flood_cells_lat_lon ON flood_cells(lat, lon);

        CREATE TABLE IF NOT EXISTS mock_cnic_records (
            record_id TEXT,
            cnic TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            gender TEXT,
            village TEXT,
            district TEXT
        );

        CREATE TABLE IF NOT EXISTS claims (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cnic TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            village TEXT NOT NULL,
            consent INTEGER NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            flooded_fraction REAL,
            distance_m REAL,
            zone TEXT NOT NULL,
            triage_result TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            admin_note TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_claims_cnic ON claims(cnic);
        CREATE INDEX IF NOT EXISTS idx_claims_status ON claims(status);
        CREATE INDEX IF NOT EXISTS idx_claims_zone ON claims(zone);
        """
    )
    conn.commit()

    cell_count = cur.execute("SELECT COUNT(*) FROM flood_cells").fetchone()[0]
    if cell_count == 0:
        _load_flood_csv(conn)

    cnic_count = cur.execute("SELECT COUNT(*) FROM mock_cnic_records").fetchone()[0]
    if cnic_count == 0:
        _load_mock_cnic_xlsx(conn)

    conn.close()


def _load_flood_csv(conn):
    if not os.path.exists(config.FLOOD_CSV_PATH):
        print(f"[WARN] Flood CSV not found at {config.FLOOD_CSV_PATH}")
        return

    rows_to_insert = []
    with open(config.FLOOD_CSV_PATH, mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            cleaned = {k.strip().lower(): (v.strip() if v else "") for k, v in row.items() if k}
            try:
                lat = float(cleaned["lat"])
                lon = float(cleaned["lon"])
                frac = float(cleaned["flooded_fraction"])
                rows_to_insert.append((lat, lon, frac))
            except (KeyError, ValueError):
                continue

    if rows_to_insert:
        conn.executemany(
            "INSERT INTO flood_cells (lat, lon, flooded_fraction) VALUES (?, ?, ?)",
            rows_to_insert,
        )
        conn.commit()
        print(f"[INFO] Loaded {len(rows_to_insert)} flood cells into SQLite.")


def _cell_to_text(value) -> str:
    """Convert an Excel cell value to clean text without losing leading digits."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _load_mock_cnic_xlsx(conn):
    if not os.path.exists(config.MOCK_CNIC_XLSX_PATH):
        print(f"[WARN] Mock CNIC Excel file not found at {config.MOCK_CNIC_XLSX_PATH}")
        return

    wb = load_workbook(config.MOCK_CNIC_XLSX_PATH, data_only=True, read_only=True)
    ws = wb.active

    rows = ws.iter_rows(values_only=True)
    try:
        raw_headers = next(rows)
    except StopIteration:
        wb.close()
        return

    headers = [(_cell_to_text(h).lower()) for h in raw_headers]

    def find_col(*candidates):
        for cand in candidates:
            if cand in headers:
                return headers.index(cand)
        return None

    idx_id = find_col("record id", "record_id", "id")
    idx_cnic = find_col("cnic (synthetic)", "cnic")
    idx_name = find_col("full name", "full_name", "name")
    idx_gender = find_col("gender")
    idx_village = find_col("village")
    idx_district = find_col("district")

    if idx_cnic is None or idx_name is None:
        print("[ERROR] Could not find required CNIC / Full Name columns in Excel file.")
        wb.close()
        return

    records = []
    for row in rows:
        cnic = _cell_to_text(row[idx_cnic]) if idx_cnic < len(row) else ""
        full_name = _cell_to_text(row[idx_name]) if idx_name < len(row) else ""
        if not cnic or not full_name:
            continue

        record_id = _cell_to_text(row[idx_id]) if idx_id is not None and idx_id < len(row) else ""
        gender = _cell_to_text(row[idx_gender]) if idx_gender is not None and idx_gender < len(row) else ""
        village = _cell_to_text(row[idx_village]) if idx_village is not None and idx_village < len(row) else ""
        district = _cell_to_text(row[idx_district]) if idx_district is not None and idx_district < len(row) else ""

        records.append((record_id, cnic, full_name, gender, village, district))

    wb.close()

    if records:
        conn.executemany(
            """
            INSERT OR IGNORE INTO mock_cnic_records
            (record_id, cnic, full_name, gender, village, district)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            records,
        )
        conn.commit()
        print(f"[INFO] Loaded {len(records)} mock CNIC records into SQLite.")
