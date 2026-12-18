import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# Database and input data paths
DATABASE_PATH = os.path.join(BASE_DIR, "flood_relief.db")
FLOOD_CSV_PATH = os.path.join(BASE_DIR, "data", "jhang_flood_cells.csv")
MOCK_CNIC_XLSX_PATH = os.path.join(BASE_DIR, "data", "mock_cnic_records.xlsx")

# Flood verification thresholds (adjust here to update both backend & map)
FLOOD_LIKELY_THRESHOLD = 0.2   # >= 0.2 => Likely affected (Orange/Red)
FLOOD_RED_THRESHOLD = 0.4      # >= 0.4 => Red zone (High severity)
MAX_MATCH_DISTANCE_M = 400     # Max distance (metres) from pin to nearest cell centre
CELL_SIZE_M = 500              # Grid cell width & height in metres

# Default map centre (Jhang, Pakistan) if flood table is empty
DEFAULT_MAP_LAT = 31.2681
DEFAULT_MAP_LON = 72.3181
DEFAULT_MAP_ZOOM = 11

# App security (prototype defaults; override with environment variables if needed)
SECRET_KEY = os.environ.get("FLASK_SECRET_KEY", "dev-prototype-secret-change-me")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
