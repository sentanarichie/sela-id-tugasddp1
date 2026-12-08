import os
import json
import re
import base64
import urllib.request
import urllib.parse
import urllib.error
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(BASE_DIR, ".env")
load_dotenv(ENV_PATH)

DAYS = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
HOURS = list(range(7, 22))  # 07:00 - 21:00
DAY_START_MINS = 7 * 60     # 07:00
DAY_END_MINS = 22 * 60      # 22:00
GEMINI_MODELS = ["gemini-3.8-flash", "gemini-2.5-flash", "gemini-flash-latest"]

DAY_MAP = {
    "senin": "Senin", "sen": "Senin", "monday": "Senin", "mon": "Senin",
    "selasa": "Selasa", "sel": "Selasa", "tuesday": "Selasa", "tue": "Selasa",
    "rabu": "Rabu", "rab": "Rabu", "wednesday": "Rabu", "wed": "Rabu",
    "kamis": "Kamis", "kam": "Kamis", "thursday": "Kamis", "thu": "Kamis",
    "jumat": "Jumat", "jum'at": "Jumat", "jum": "Jumat", "friday": "Jumat", "fri": "Jumat",
    "sabtu": "Sabtu", "sab": "Sabtu", "saturday": "Sabtu", "sat": "Sabtu",
    "minggu": "Minggu", "min": "Minggu", "ahad": "Minggu", "sunday": "Minggu", "sun": "Minggu",
}


def _get_api_key():
    load_dotenv(ENV_PATH, override=True)
    raw_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    cleaned = raw_key.strip().strip('"').strip("'").strip()
    if cleaned:
        return cleaned

    if os.path.exists(ENV_PATH):
        try:
            with open(ENV_PATH, "r", encoding="utf-8") as f:
                content = f.read()
            match = re.search(r"((?:AQ\.|AIza)[A-Za-z0-9._-]+)", content)
            if match:
                return match.group(1).strip()
        except Exception:
            pass
    return ""


def normalize_day(day_str):
    cleaned = re.sub(r"[^a-zA-Z']", "", str(day_str)).lower()
    return DAY_MAP.get(cleaned, "")


def normalize_time(t_str):
    """Menormalisasi format waktu seperti '8.00', '08:00 WIB', atau '11:50' menjadi 'HH:MM'."""
    match = re.search(r"(\d{1,2})\s*[:.]\s*(\d{2})", str(t_str).strip())
    if not match:
        return ""
    h, m = int(match.group(1)), int(match.group(2))
    if 0 <= h <= 23 and 0 <= m <= 59:
        return f"{h:02d}:{m:02d}"
    return ""


def detect_image_mime(image_bytes, fallback="image/png"):
    """Mendeteksi MIME type asli dari magic bytes agar unggahan JPEG/WhatsApp tidak ditolak."""
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return "image/webp"
    if fallback == "image/jpg":
        return "image/jpeg"
    if fallback and fallback.startswith("image/"):
        return fallback
    return "image/jpeg"


def time_to_minutes(t_str):
    norm = normalize_time(t_str)
    if not norm:
        return 0
    h, m = norm.split(":")
    return int(h) * 60 + int(m)


def minutes_to_time(mins):
    mins = max(0, int(mins))
    return f"{mins // 60:02d}:{mins % 60:02d}"


def format_duration(mins):
    h = mins // 60
    m = mins % 60
    if h and m:
        return f"{h}j {m}m"
    if h:
        return f"{h} jam"
    return f"{m} menit"


def _extract_schedule_list(raw_text):
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw_text or "").strip(), flags=re.MULTILINE)
    if not cleaned:
        return []
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\[[\s\S]*\]", cleaned)
        if not match:
            return []
        data = json.loads(match.group(0))

    if isinstance(data, dict):
        for val in data.values():
            if isinstance(val, list):
                data = val
                break

    valid_items = []
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            raw_day = item.get("day") or item.get("hari") or ""
            raw_start = item.get("start_time") or item.get("start") or item.get("mulai") or ""
            raw_end = item.get("end_time") or item.get("end") or item.get("selesai") or ""
            if (not raw_start or not raw_end) and item.get("time"):
                t_parts = re.split(r"\s*[-–—]\s*", str(item.get("time")))
                if len(t_parts) == 2:
                    raw_start, raw_end = t_parts[0], t_parts[1]

            day = normalize_day(raw_day)
            s_time = normalize_time(raw_start)
            e_time = normalize_time(raw_end)
            act = str(
                item.get("activity")
                or item.get("title")
                or item.get("mata_kuliah")
                or item.get("kegiatan")
                or "Jadwal"
            ).strip() or "Jadwal"

            if day in DAYS and s_time and e_time and time_to_minutes(s_time) < time_to_minutes(e_time):
                valid_items.append({
                    "day": day,
                    "start_time": s_time,
                    "end_time": e_time,
                    "activity": act,
                })
    return valid_items


def _discover_flash_models(encoded_key):
    """Mencari model Gemini Flash yang aktif secara otomatis jika daftar bawaan berubah."""
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={encoded_key}"
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        found = []
        for m in data.get("models") or []:
            methods = m.get("supportedGenerationMethods") or []
            name = str(m.get("name", "")).replace("models/", "")
            if "generateContent" in methods and "flash" in name.lower():
                found.append(name)
        return sorted(found, reverse=True)
    except Exception:
        return []


def _send_generate_request(model_name, encoded_key, payload):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={encoded_key}"
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    candidates = body.get("candidates") or []
    if candidates:
        c_parts = candidates[0].get("content", {}).get("parts") or []
        return "".join(p.get("text", "") for p in c_parts).strip()
    return ""


def _call_gemini_json(api_key, prompt, image_bytes=None, mime_type="image/jpeg"):
    parts = []
    if image_bytes:
        parts.append({
            "inlineData": {
                "mimeType": mime_type,
                "data": base64.b64encode(image_bytes).decode("ascii"),
            }
        })
    parts.append({"text": prompt})

    payload = json.dumps({
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.1,
        },
    }).encode("utf-8")

    encoded_key = urllib.parse.quote(api_key, safe="")
    tried = set()
    last_error = None

    for model_name in GEMINI_MODELS:
        tried.add(model_name)
        try:
            text_out = _send_generate_request(model_name, encoded_key, payload)
            if text_out:
                return text_out
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")
            try:
                err_msg = json.loads(err_body).get("error", {}).get("message", err_body)
            except Exception:
                err_msg = err_body or str(e)
            last_error = RuntimeError(f"HTTP {e.code}: {err_msg}")
        except Exception as e:
            last_error = e

    # Jika semua model bawaan tidak tersedia, cari model Flash aktif secara otomatis
    for model_name in _discover_flash_models(encoded_key):
        if model_name in tried:
            continue
        try:
            text_out = _send_generate_request(model_name, encoded_key, payload)
            if text_out:
                return text_out
        except Exception as e:
            last_error = e

    if last_error:
        raise last_error
    return "[]"


def parse_schedule_text_ai(raw_text):
    api_key = _get_api_key()
    if not api_key:
        return []

    try:
        prompt = f"""
        Ekstrak semua jadwal atau agenda dari teks berikut.
        Kembalikan HANYA array JSON valid tanpa teks tambahan, dengan format:
        [
          {{"day": "Senin", "start_time": "09:00", "end_time": "10:30", "activity": "Rapat Tim"}}
        ]
        Aturan:
        - "day" wajib salah satu dari: Senin, Selasa, Rabu, Kamis, Jumat, Sabtu, Minggu.
        - "start_time" dan "end_time" wajib format 24 jam HH:MM (contoh: 08:00, 14:30).
        - Jika tidak ada jadwal valid, kembalikan [].

        Teks:
        {raw_text}
        """
        raw_json = _call_gemini_json(api_key, prompt)
        return _extract_schedule_list(raw_json)
    except Exception as e:
        print(f"[ERROR Ekstrak Teks AI]: {e}")
        return []


def parse_schedule_text(raw_text):
    results = []
    day_pattern = re.compile(
        r"\b(senin|selasa|rabu|kamis|jum'?at|sabtu|minggu|ahad|monday|tuesday|wednesday|thursday|friday|saturday|sunday|sen|sel|rab|kam|jum|sab|min|mon|tue|wed|thu|fri|sat|sun)\b",
        re.IGNORECASE,
    )
    time_pattern = re.compile(
        r"(\d{1,2}[:.]\d{2})\s*(?:-|–|—|s/d|sd|sampai|to)\s*(\d{1,2}[:.]\d{2})",
        re.IGNORECASE,
    )

    current_day = None
    current_item = None

    def flush_item():
        nonlocal current_item
        if current_item and current_item["day"]:
            if not current_item["activity"].strip():
                current_item["activity"] = "Kegiatan"
            results.append(current_item)
        current_item = None

    for line in raw_text.splitlines():
        line = line.strip()
        if not line:
            continue

        time_match = time_pattern.search(line)
        day_match = day_pattern.search(line)

        cleaned_day_only = re.sub(r"[^a-zA-Z']", "", line).lower()
        if cleaned_day_only in DAY_MAP and not time_match:
            flush_item()
            current_day = DAY_MAP[cleaned_day_only]
            continue

        if time_match:
            flush_item()
            if day_match:
                current_day = DAY_MAP.get(day_match.group(1).lower(), current_day)

            s_fmt = normalize_time(time_match.group(1))
            e_fmt = normalize_time(time_match.group(2))

            if current_day and s_fmt and e_fmt and time_to_minutes(s_fmt) < time_to_minutes(e_fmt):
                rem = line[:time_match.start()] + " " + line[time_match.end():]
                if day_match:
                    rem = day_pattern.sub("", rem, count=1)
                rem = re.sub(r"^[\s\-:,|•]+|[\s\-:,|•]+$", "", rem).strip()

                current_item = {
                    "day": current_day,
                    "start_time": s_fmt,
                    "end_time": e_fmt,
                    "activity": rem,
                }
            continue

        if current_item:
            if not current_item["activity"]:
                current_item["activity"] = line
            else:
                current_item["activity"] += f" ({line})"

    flush_item()

    if not results:
        return parse_schedule_text_ai(raw_text)

    return results


def parse_schedule_image_ai(image_bytes, mime_type="image/png"):
    api_key = _get_api_key()
    if not api_key:
        raise RuntimeError("API Key tidak ditemukan. Pastikan GEMINI_API_KEY sudah diisi di file .env server.")

    actual_mime = detect_image_mime(image_bytes, mime_type)
    prompt = """
    Ekstrak SELURUH kotak jadwal kuliah atau agenda yang terlihat pada gambar tabel/kalender ini (termasuk blok yang berukuran pendek).
    Kembalikan HANYA array JSON valid tanpa teks tambahan, dengan format persis seperti ini:
    [
      {"day": "Senin", "start_time": "08:00", "end_time": "09:40", "activity": "MPK Agama (A6.01)"}
    ]
    Aturan wajib:
    - "day" wajib salah satu dari: Senin, Selasa, Rabu, Kamis, Jumat, Sabtu, Minggu (cocokkan dengan kolom harinya).
    - "start_time" dan "end_time" wajib format 24 jam HH:MM dengan titik dua (contoh: 08:00, 11:50, 14:50).
    - Untuk "activity", tulis nama mata kuliah/kegiatan diikuti kode ruangan dalam tanda kurung jika ada (contoh: "MPK Agama (A6.01)" atau "Kalkulus 1 D (A2.54)").
    - Baca setiap kolom hari dari kiri ke kanan (Senin sampai Minggu) dan pastikan tidak ada kotak jadwal yang terlewat.
    - Jika gambar sama sekali tidak berisi jadwal, kembalikan [].
    """

    raw_json = _call_gemini_json(api_key, prompt, image_bytes=image_bytes, mime_type=actual_mime)
    return _extract_schedule_list(raw_json)


def get_merged_busy_intervals(schedules, day, start_bound=DAY_START_MINS, end_bound=DAY_END_MINS):
    """Menggabungkan seluruh rentang sibuk pada hari tertentu dengan presisi menit."""
    intervals = []
    for s in schedules:
        if s["day"] == day:
            st = max(start_bound, time_to_minutes(s["start_time"]))
            en = min(end_bound, time_to_minutes(s["end_time"]))
            if st < en:
                intervals.append((st, en))

    merged = []
    for st, en in sorted(intervals):
        if not merged or st > merged[-1][1]:
            merged.append([st, en])
        else:
            merged[-1][1] = max(merged[-1][1], en)
    return merged


def get_exact_free_windows(schedules, day, start_bound=DAY_START_MINS, end_bound=DAY_END_MINS, min_duration=30):
    """Menghitung selisih waktu kosong presisi hingga ke menit (misal: 10:40-13:00)."""
    merged = get_merged_busy_intervals(schedules, day, start_bound, end_bound)
    windows = []
    cursor = start_bound

    for st, en in merged:
        if st - cursor >= min_duration:
            windows.append((cursor, st))
        cursor = max(cursor, en)

    if end_bound - cursor >= min_duration:
        windows.append((cursor, end_bound))

    return windows


def analyze_team_availability(schedules, members):
    heatmap = {d: {h: 0 for h in HOURS} for d in DAYS}
    best_slots = []

    for d in DAYS:
        for h in HOURS:
            slot_start = h * 60
            slot_end = (h + 1) * 60
            busy_users = set()

            for s in schedules:
                if s["day"] == d:
                    s_start = time_to_minutes(s["start_time"])
                    s_end = time_to_minutes(s["end_time"])
                    if s_start < slot_end and s_end > slot_start:
                        busy_users.add(s["username"])

            heatmap[d][h] = len(busy_users)

        if members:
            free_windows = get_exact_free_windows(schedules, d, min_duration=30)
            for w_start, w_end in free_windows:
                dur = w_end - w_start
                s_str = minutes_to_time(w_start)
                e_str = minutes_to_time(w_end)
                best_slots.append({
                    "day": d,
                    "start_time": s_str,
                    "end_time": e_str,
                    "duration_mins": dur,
                    "duration_label": format_duration(dur),
                    "label": f"{d} {s_str}–{e_str}",
                })

    return heatmap, best_slots


def get_weekly_stats(schedules):
    """Statistik mingguan presisi menit untuk ringkasan Mode Individu maupun Tim."""
    daily_busy = {}
    for d in DAYS:
        merged = get_merged_busy_intervals(schedules, d)
        daily_busy[d] = sum(en - st for st, en in merged)

    total_busy_mins = sum(daily_busy.values())
    total_window_mins = len(DAYS) * (DAY_END_MINS - DAY_START_MINS)
    total_free_mins = max(0, total_window_mins - total_busy_mins)

    busiest_day = max(DAYS, key=lambda d: daily_busy[d]) if total_busy_mins > 0 else "-"
    lightest_day = min(DAYS, key=lambda d: daily_busy[d])

    return {
        "busy_label": format_duration(total_busy_mins) if total_busy_mins > 0 else "0 menit",
        "free_label": format_duration(total_free_mins),
        "busiest_day": busiest_day,
        "lightest_day": lightest_day,
    }


def recommend_assignee(tasks, schedules, members):
    if not members:
        return None

    scores = {}
    for m in members:
        active_task_count = sum(
            1 for t in tasks if t["assignee_name"] == m and t["status"] != "Done"
        )
        busy_minutes = sum(
            max(0, time_to_minutes(s["end_time"]) - time_to_minutes(s["start_time"]))
            for s in schedules
            if s["username"] == m
        )
        scores[m] = (active_task_count * 120) + busy_minutes

    return min(members, key=lambda m: scores[m])