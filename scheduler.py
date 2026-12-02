import os
import json
import re
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

DAYS = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
HOURS = list(range(7, 22))  # 07:00 - 21:00
DAY_START_MINS = 7 * 60     # 07:00
DAY_END_MINS = 22 * 60      # 22:00

DAY_MAP = {
    "senin": "Senin", "sen": "Senin", "monday": "Senin", "mon": "Senin",
    "selasa": "Selasa", "sel": "Selasa", "tuesday": "Selasa", "tue": "Selasa",
    "rabu": "Rabu", "rab": "Rabu", "wednesday": "Rabu", "wed": "Rabu",
    "kamis": "Kamis", "kam": "Kamis", "thursday": "Kamis", "thu": "Kamis",
    "jumat": "Jumat", "jum'at": "Jumat", "jum": "Jumat", "friday": "Jumat", "fri": "Jumat",
    "sabtu": "Sabtu", "sab": "Sabtu", "saturday": "Sabtu", "sat": "Sabtu",
    "minggu": "Minggu", "min": "Minggu", "ahad": "Minggu", "sunday": "Minggu", "sun": "Minggu",
}


def time_to_minutes(t_str):
    try:
        parts = str(t_str).strip().split(":")
        return int(parts[0]) * 60 + int(parts[1])
    except Exception:
        return 0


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


def parse_schedule_text_ai(raw_text):
    load_dotenv(override=True)
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return []

    try:
        client = genai.Client(api_key=api_key)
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
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        raw_json = re.sub(r"^```(?:json)?\s*|\s*```$", "", response.text.strip(), flags=re.MULTILINE)
        data = json.loads(raw_json)

        valid_items = []
        if isinstance(data, list):
            for item in data:
                day = str(item.get("day", "")).capitalize()
                s_time = str(item.get("start_time", "")).strip()
                e_time = str(item.get("end_time", "")).strip()
                act = str(item.get("activity", "Kegiatan")).strip() or "Kegiatan"
                if day in DAYS and time_to_minutes(s_time) < time_to_minutes(e_time):
                    valid_items.append({
                        "day": day,
                        "start_time": s_time,
                        "end_time": e_time,
                        "activity": act,
                    })
        return valid_items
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

            s_raw = time_match.group(1).replace(".", ":")
            e_raw = time_match.group(2).replace(".", ":")
            s_parts = s_raw.split(":")
            e_parts = e_raw.split(":")
            s_fmt = f"{int(s_parts[0]):02d}:{int(s_parts[1]):02d}"
            e_fmt = f"{int(e_parts[0]):02d}:{int(e_parts[1]):02d}"

            if current_day and time_to_minutes(s_fmt) < time_to_minutes(e_fmt):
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
    load_dotenv(override=True)
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("API Key tidak ditemukan. Pastikan GEMINI_API_KEY sudah diisi di file .env")

    client = genai.Client(api_key=api_key)
    prompt = """
    Ekstrak semua jadwal atau agenda dari gambar ini.
    Kembalikan HANYA array JSON valid tanpa teks tambahan, dengan format persis seperti ini:
    [
      {"day": "Senin", "start_time": "09:00", "end_time": "10:30", "activity": "Rapat Tim"}
    ]
    Aturan:
    - "day" wajib salah satu dari: Senin, Selasa, Rabu, Kamis, Jumat, Sabtu, Minggu.
    - "start_time" dan "end_time" wajib format 24 jam HH:MM (contoh: 08:00, 14:30).
    - Jika gambar tidak berisi jadwal, kembalikan [].
    """

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[
            types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
            prompt,
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json"
        ),
    )

    raw_text = response.text.strip()
    raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.MULTILINE)
    data = json.loads(raw_text)

    valid_items = []
    if isinstance(data, list):
        for item in data:
            day = str(item.get("day", "")).capitalize()
            s_time = str(item.get("start_time", "")).strip()
            e_time = str(item.get("end_time", "")).strip()
            act = str(item.get("activity", "Jadwal")).strip()
            if day in DAYS and time_to_minutes(s_time) < time_to_minutes(e_time):
                valid_items.append(
                    {
                        "day": day,
                        "start_time": s_time,
                        "end_time": e_time,
                        "activity": act,
                    }
                )
    return valid_items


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