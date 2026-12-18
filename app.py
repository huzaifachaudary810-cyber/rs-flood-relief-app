import hmac
from functools import wraps
from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
import config
from db import get_db, init_db
from utils import (
    classify_flood,
    find_nearest_flood_cell,
    is_valid_cnic,
    mask_cnic,
    normalize_name,
)

app = Flask(__name__)
app.secret_key = config.SECRET_KEY

# Ensure database tables exist and test data is loaded on first run
init_db()


def admin_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login"))
        return view_func(*args, **kwargs)
    return wrapped


def get_map_center(conn):
    row = conn.execute("SELECT AVG(lat) AS avg_lat, AVG(lon) AS avg_lon FROM flood_cells").fetchone()
    if row and row["avg_lat"] is not None and row["avg_lon"] is not None:
        return round(row["avg_lat"], 5), round(row["avg_lon"], 5)
    return config.DEFAULT_MAP_LAT, config.DEFAULT_MAP_LON


@app.context_processor
def inject_globals():
    return {
        "thresholds": {
            "likely": config.FLOOD_LIKELY_THRESHOLD,
            "red": config.FLOOD_RED_THRESHOLD,
            "max_distance_m": config.MAX_MATCH_DISTANCE_M,
            "cell_size_m": config.CELL_SIZE_M,
        },
        "mask_cnic": mask_cnic,
    }


# ---------- PUBLIC / VICTIM ROUTES ----------

@app.route("/", methods=["GET", "POST"])
def index():
    conn = get_db()
    center_lat, center_lon = get_map_center(conn)

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        cnic = request.form.get("cnic", "").strip()
        village = request.form.get("village", "").strip()
        consent = request.form.get("consent") == "on"
        lat_raw = request.form.get("lat", "").strip()
        lon_raw = request.form.get("lon", "").strip()

        form_data = {
            "full_name": full_name,
            "cnic": cnic,
            "village": village,
            "lat": lat_raw,
            "lon": lon_raw,
        }

        if not full_name or not cnic or not village:
            flash("Please fill in your full name, CNIC, and village.", "error")
            conn.close()
            return render_template("index.html", center_lat=center_lat, center_lon=center_lon, form_data=form_data)

        if not consent:
            flash("You must tick the consent checkbox before submitting.", "error")
            conn.close()
            return render_template("index.html", center_lat=center_lat, center_lon=center_lon, form_data=form_data)

        if not is_valid_cnic(cnic):
            flash("Invalid CNIC format. Use XXXXX-XXXXXXX-X (e.g. 92247-6802095-9).", "error")
            conn.close()
            return render_template("index.html", center_lat=center_lat, center_lon=center_lon, form_data=form_data)

        try:
            pin_lat = float(lat_raw)
            pin_lon = float(lon_raw)
        except ValueError:
            flash("Please place your GPS pin on the map or tap 'Use My Location'.", "error")
            conn.close()
            return render_template("index.html", center_lat=center_lat, center_lon=center_lon, form_data=form_data)

        # Mock NADRA check
        record = conn.execute(
            "SELECT cnic, full_name FROM mock_cnic_records WHERE cnic = ?",
            (cnic,),
        ).fetchone()

        if record is None:
            flash("CNIC not found in mock verification records. Please check the number and try again.", "error")
            conn.close()
            return render_template("index.html", center_lat=center_lat, center_lon=center_lon, form_data=form_data)

        if normalize_name(record["full_name"]) != normalize_name(full_name):
            flash("Name does not match the CNIC record. Please enter the exact full name on the mock CNIC.", "error")
            conn.close()
            return render_template("index.html", center_lat=center_lat, center_lon=center_lon, form_data=form_data)

        # Duplicate claim check
        existing = conn.execute("SELECT id FROM claims WHERE cnic = ?", (cnic,)).fetchone()
        if existing is not None:
            flash("A claim for this CNIC has already been submitted. Showing your existing status below.", "warning")
            conn.close()
            return redirect(url_for("claim_status", claim_id=existing["id"]))

        # Flood match against nearest cell (indexed bounding-box + Haversine)
        flooded_fraction, distance_m = find_nearest_flood_cell(pin_lat, pin_lon, conn)
        zone, triage_result = classify_flood(flooded_fraction)

        cur = conn.execute(
            """
            INSERT INTO claims
            (cnic, full_name, village, consent, lat, lon, flooded_fraction, distance_m, zone, triage_result, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending')
            """,
            (
                cnic,
                record["full_name"],
                village,
                1,
                pin_lat,
                pin_lon,
                flooded_fraction,
                distance_m,
                zone,
                triage_result,
            ),
        )
        conn.commit()
        claim_id = cur.lastrowid
        conn.close()

        flash("Your claim has been submitted for review.", "success")
        return redirect(url_for("claim_status", claim_id=claim_id))

    conn.close()
    return render_template("index.html", center_lat=center_lat, center_lon=center_lon, form_data={})


@app.route("/status/lookup", methods=["POST"])
def status_lookup():
    cnic = request.form.get("lookup_cnic", "").strip()
    if not is_valid_cnic(cnic):
        flash("Please enter a valid CNIC (XXXXX-XXXXXXX-X) to check status.", "error")
        return redirect(url_for("index"))

    conn = get_db()
    claim = conn.execute("SELECT id FROM claims WHERE cnic = ?", (cnic,)).fetchone()
    conn.close()

    if claim is None:
        flash("No claim found for that CNIC.", "error")
        return redirect(url_for("index"))

    return redirect(url_for("claim_status", claim_id=claim["id"]))


@app.route("/status/<int:claim_id>")
def claim_status(claim_id):
    conn = get_db()
    claim = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
    conn.close()

    if claim is None:
        flash("Claim not found.", "error")
        return redirect(url_for("index"))

    return render_template("status.html", claim=claim)


@app.route("/api/flood-cells")
def api_flood_cells():
    """Return compact [lat, lon, flooded_fraction] triples for fast canvas rendering."""
    conn = get_db()
    rows = conn.execute("SELECT lat, lon, flooded_fraction FROM flood_cells").fetchall()
    conn.close()
    return jsonify([[round(r["lat"], 5), round(r["lon"], 5), round(r["flooded_fraction"], 3)] for r in rows])


# ---------- ADMIN ROUTES ----------

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        password = request.form.get("password", "")
        if hmac.compare_digest(password, config.ADMIN_PASSWORD):
            session["is_admin"] = True
            return redirect(url_for("admin_dashboard"))
        flash("Incorrect admin password.", "error")
    return render_template("admin_login.html")


@app.route("/admin/logout")
def admin_logout():
    session.pop("is_admin", None)
    flash("Logged out of admin panel.", "success")
    return redirect(url_for("admin_login"))


@app.route("/admin")
@admin_required
def admin_dashboard():
    status_filter = request.args.get("status", "all")
    zone_filter = request.args.get("zone", "all")

    conn = get_db()

    counts = conn.execute(
        """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN triage_result = 'Likely affected' THEN 1 ELSE 0 END) AS likely_affected,
            SUM(CASE WHEN triage_result = 'Manual review' THEN 1 ELSE 0 END) AS manual_review,
            SUM(CASE WHEN status = 'Approved' THEN 1 ELSE 0 END) AS approved
        FROM claims
        """
    ).fetchone()

    query = "SELECT * FROM claims WHERE 1=1"
    params = []

    if status_filter in ("Pending", "Approved", "Rejected"):
        query += " AND status = ?"
        params.append(status_filter)

    if zone_filter in ("red", "orange", "yellow", "none"):
        query += " AND zone = ?"
        params.append(zone_filter)

    query += """
        ORDER BY
            CASE zone
                WHEN 'red' THEN 1
                WHEN 'orange' THEN 2
                WHEN 'yellow' THEN 3
                ELSE 4
            END ASC,
            COALESCE(flooded_fraction, -1) DESC,
            created_at DESC
    """

    claims = conn.execute(query, params).fetchall()
    center_lat, center_lon = get_map_center(conn)
    conn.close()

    return render_template(
        "admin.html",
        claims=claims,
        counts=counts,
        status_filter=status_filter,
        zone_filter=zone_filter,
        center_lat=center_lat,
        center_lon=center_lon,
    )


@app.route("/admin/claims/<int:claim_id>/decision", methods=["POST"])
@admin_required
def admin_decision(claim_id):
    decision = request.form.get("decision", "").strip()
    admin_note = request.form.get("admin_note", "").strip()

    if decision not in ("Approved", "Rejected"):
        flash("Invalid decision.", "error")
        return redirect(url_for("admin_dashboard"))

    conn = get_db()
    conn.execute(
        """
        UPDATE claims
        SET status = ?, admin_note = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (decision, admin_note, claim_id),
    )
    conn.commit()
    conn.close()

    flash(f"Claim #{claim_id} marked as {decision}.", "success")
    return redirect(
        url_for(
            "admin_dashboard",
            status=request.form.get("current_status_filter", "all"),
            zone=request.form.get("current_zone_filter", "all"),
        )
    )


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5050))
    is_cloud = "PORT" in os.environ
    if not is_cloud:
        import threading
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open("http" + "://127.0.0.1:5050")).start()
    app.run(debug=False, host="0.0.0.0" if is_cloud else "127.0.0.1", port=port)
