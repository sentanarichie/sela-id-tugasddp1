from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
import database as db
import scheduler

app = Flask(__name__)
app.secret_key = "sela_id_enterprise_2026_secret"
db.init_db()


def insert_schedule_if_unique(conn, ws_id, user_id, day, start_time, end_time, activity):
    """Mencegah duplikasi agenda identik untuk pengguna yang sama."""
    exists = conn.execute(
        """
        SELECT 1 FROM busy_schedules
        WHERE workspace_id = ? AND user_id = ? AND day = ?
          AND start_time = ? AND end_time = ? AND LOWER(activity) = LOWER(?)
        """,
        (ws_id, user_id, day, start_time, end_time, activity.strip()),
    ).fetchone()
    if exists:
        return False
    conn.execute(
        """
        INSERT INTO busy_schedules (workspace_id, user_id, day, start_time, end_time, activity)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (ws_id, user_id, day, start_time, end_time, activity.strip()),
    )
    return True


def build_heatmap_details(schedules, members):
    """Menyusun detail anggota sibuk & rentang kosong presisi menit per kotak jam."""
    details = {}
    for d in scheduler.DAYS:
        details[d] = {}
        for h in scheduler.HOURS:
            slot_start = h * 60
            slot_end = (h + 1) * 60
            busy_entries = []
            busy_names = set()
            for s in schedules:
                if s["day"] == d:
                    s_start = scheduler.time_to_minutes(s["start_time"])
                    s_end = scheduler.time_to_minutes(s["end_time"])
                    if s_start < slot_end and s_end > slot_start:
                        busy_entries.append(
                            {
                                "username": s["username"],
                                "activity": s["activity"],
                                "time": f"{s['start_time']}–{s['end_time']}",
                            }
                        )
                        busy_names.add(s["username"])

            free_names = [m for m in members if m not in busy_names]
            exact_free_in_hour = scheduler.get_exact_free_windows(
                schedules, d, start_bound=slot_start, end_bound=slot_end, min_duration=1
            )
            free_subslots = [
                f"{scheduler.minutes_to_time(st)}–{scheduler.minutes_to_time(en)}"
                for st, en in exact_free_in_hour
            ]
            is_partial_hour = len(busy_entries) > 0 and len(free_subslots) > 0

            details[d][h] = {
                "busy": busy_entries,
                "free": free_names,
                "free_subslots": free_subslots,
                "is_partial_hour": is_partial_hour,
            }
    return details


@app.route("/", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        action = request.form.get("action")
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        conn = db.get_connection()

        if action == "register":
            if len(username) < 3 or len(password) < 4:
                flash("Username minimal 3 karakter dan kata sandi minimal 4 karakter.", "warning")
            else:
                try:
                    cur = conn.cursor()
                    cur.execute(
                        "INSERT INTO users (username, password) VALUES (?, ?)",
                        (username, generate_password_hash(password)),
                    )
                    conn.commit()
                    session["user_id"] = cur.lastrowid
                    session["username"] = username
                    conn.close()
                    flash(f"Selamat datang di sela.id, {username}. Akun Anda siap digunakan.", "success")
                    return redirect(url_for("dashboard"))
                except Exception:
                    flash("Username tersebut sudah terdaftar. Silakan gunakan username lain.", "danger")

        elif action == "login":
            user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            if user and check_password_hash(user["password"], password):
                session["user_id"] = user["id"]
                session["username"] = user["username"]
                conn.close()
                return redirect(url_for("dashboard"))
            flash("Username atau kata sandi tidak sesuai. Silakan periksa kembali.", "danger")
        conn.close()

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Anda telah keluar dari sesi sela.id.", "info")
    return redirect(url_for("login"))


@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = db.get_connection()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "create":
            ws_name = request.form.get("workspace_name", "").strip()
            if ws_name:
                code = db.generate_invite_code()
                cur = conn.cursor()
                cur.execute("INSERT INTO workspaces (name, invite_code) VALUES (?, ?)", (ws_name, code))
                ws_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO workspace_members (workspace_id, user_id) VALUES (?, ?)",
                    (ws_id, session["user_id"]),
                )
                conn.commit()
                conn.close()
                flash(f"Ruang kerja '{ws_name}' berhasil dibuat. Kode undangan: {code}.", "success")
                return redirect(url_for("workspace", ws_id=ws_id))

        elif action == "join":
            code = request.form.get("invite_code", "").strip().upper()
            ws = conn.execute("SELECT * FROM workspaces WHERE invite_code = ?", (code,)).fetchone()
            if ws:
                conn.execute(
                    "INSERT OR IGNORE INTO workspace_members (workspace_id, user_id) VALUES (?, ?)",
                    (ws["id"], session["user_id"]),
                )
                conn.commit()
                ws_id = ws["id"]
                ws_name = ws["name"]
                conn.close()
                flash(f"Berhasil bergabung ke ruang kerja '{ws_name}'.", "success")
                return redirect(url_for("workspace", ws_id=ws_id))
            else:
                flash("Kode undangan tidak ditemukan. Pastikan 6 karakter kode sudah benar.", "danger")

    workspaces = conn.execute(
        """
        SELECT w.*,
               (SELECT COUNT(*) FROM workspace_members WHERE workspace_id = w.id) AS member_count,
               (SELECT COUNT(*) FROM tasks WHERE workspace_id = w.id AND status != 'Done') AS active_tasks
        FROM workspaces w
        JOIN workspace_members wm ON w.id = wm.workspace_id
        WHERE wm.user_id = ?
        ORDER BY w.id DESC
        """,
        (session["user_id"],),
    ).fetchall()
    conn.close()
    return render_template("dashboard.html", workspaces=workspaces)


@app.route("/workspace/<int:ws_id>", methods=["GET", "POST"])
def workspace(ws_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = db.get_connection()
    ws = conn.execute(
        """
        SELECT w.* FROM workspaces w
        JOIN workspace_members wm ON w.id = wm.workspace_id
        WHERE w.id = ? AND wm.user_id = ?
        """,
        (ws_id, session["user_id"]),
    ).fetchone()

    if not ws:
        conn.close()
        flash("Anda tidak memiliki akses ke ruang kerja tersebut.", "danger")
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        form_type = request.form.get("form_type")

        if form_type == "add_schedule_manual":
            s_time = request.form["start_time"]
            e_time = request.form["end_time"]
            if scheduler.time_to_minutes(s_time) < scheduler.time_to_minutes(e_time):
                inserted = insert_schedule_if_unique(
                    conn, ws_id, session["user_id"], request.form["day"], s_time, e_time, request.form["activity"]
                )
                conn.commit()
                if inserted:
                    flash("Jadwal sibuk berhasil ditambahkan.", "success")
                else:
                    flash("Jadwal yang sama sudah tercatat sebelumnya.", "info")
            else:
                flash("Jam selesai harus lebih akhir daripada jam mulai.", "warning")

        elif form_type == "add_schedule_text":
            items = scheduler.parse_schedule_text(request.form["raw_schedule"])
            added = 0
            for item in items:
                if insert_schedule_if_unique(
                    conn, ws_id, session["user_id"], item["day"], item["start_time"], item["end_time"], item["activity"]
                ):
                    added += 1
            conn.commit()
            if added:
                flash(f"{added} jadwal berhasil diekstrak dari teks.", "success")
            elif items:
                flash("Semua jadwal dari teks tersebut sudah tercatat sebelumnya.", "info")
            else:
                flash("Format teks belum terbaca. Pastikan menyertakan nama hari dan rentang jam.", "warning")

        elif form_type == "add_schedule_image":
            file = request.files.get("schedule_image")
            if file and file.filename != "":
                try:
                    items = scheduler.parse_schedule_image_ai(file.read(), file.mimetype)
                    added = 0
                    for item in items:
                        if insert_schedule_if_unique(
                            conn, ws_id, session["user_id"], item["day"], item["start_time"], item["end_time"], item["activity"]
                        ):
                            added += 1
                    conn.commit()
                    if added:
                        flash(f"Sela AI berhasil memindai {added} jadwal dari gambar.", "success")
                    elif items:
                        flash("Semua jadwal yang terpindai sudah tercatat sebelumnya.", "info")
                    else:
                        flash("AI tidak menemukan jadwal dengan format hari & jam yang valid pada gambar.", "warning")
                except Exception as e:
                    flash(f"Gagal memproses gambar AI: {e}", "danger")

        elif form_type == "delete_schedule":
            conn.execute(
                "DELETE FROM busy_schedules WHERE id = ? AND user_id = ?",
                (request.form["sched_id"], session["user_id"]),
            )
            conn.commit()
            flash("Jadwal dihapus.", "info")

        elif form_type == "clear_my_schedules":
            conn.execute(
                "DELETE FROM busy_schedules WHERE workspace_id = ? AND user_id = ?",
                (ws_id, session["user_id"]),
            )
            conn.commit()
            flash("Semua jadwal Anda di ruang kerja ini telah dihapus.", "info")

        elif form_type == "add_task":
            assignee = request.form.get("assignee") or session["username"]
            conn.execute(
                """
                INSERT INTO tasks (workspace_id, title, assignee_name, deadline, status)
                VALUES (?, ?, ?, ?, 'To-Do')
                """,
                (ws_id, request.form["title"].strip(), assignee, request.form["deadline"]),
            )
            conn.commit()
            flash("Tugas baru berhasil ditambahkan.", "success")

        elif form_type == "update_task":
            conn.execute("UPDATE tasks SET status = ? WHERE id = ?", (request.form["status"], request.form["task_id"]))
            conn.commit()

        elif form_type == "delete_task":
            conn.execute("DELETE FROM tasks WHERE id = ?", (request.form["task_id"],))
            conn.commit()
            flash("Tugas dihapus.", "info")

        return redirect(url_for("workspace", ws_id=ws_id))

    schedules = [
        dict(r)
        for r in conn.execute(
            """
            SELECT b.*, u.username FROM busy_schedules b
            JOIN users u ON b.user_id = u.id
            WHERE b.workspace_id = ?
            """,
            (ws_id,),
        ).fetchall()
    ]

    tasks = [dict(r) for r in conn.execute("SELECT * FROM tasks WHERE workspace_id = ? ORDER BY id DESC", (ws_id,)).fetchall()]
    members = [
        r["username"]
        for r in conn.execute(
            """
            SELECT u.username FROM users u
            JOIN workspace_members wm ON u.id = wm.user_id
            WHERE wm.workspace_id = ?
            """,
            (ws_id,),
        ).fetchall()
    ]

    is_solo = len(members) == 1
    heatmap, best_slots = scheduler.analyze_team_availability(schedules, members)
    heatmap_details = build_heatmap_details(schedules, members)
    weekly_stats = scheduler.get_weekly_stats(schedules)
    recommended_pj = scheduler.recommend_assignee(tasks, schedules, members)
    task_counts = {m: sum(1 for t in tasks if t["assignee_name"] == m and t["status"] != "Done") for m in members}
    conn.close()

    return render_template(
        "workspace.html",
        ws=ws,
        schedules=schedules,
        tasks=tasks,
        members=members,
        is_solo=is_solo,
        weekly_stats=weekly_stats,
        heatmap=heatmap,
        heatmap_details=heatmap_details,
        best_slots=best_slots,
        recommended_pj=recommended_pj,
        task_counts=task_counts,
        days=scheduler.DAYS,
        hours=scheduler.HOURS,
    )


if __name__ == "__main__":
    app.run(debug=True)