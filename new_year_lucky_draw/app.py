#!/usr/bin/env python3
"""
New Year Lucky Draw System (ระบบสุ่มจับรางวัลปีใหม่)
Full-stack Web Application: Backend + SQLite Database + Image Processing + Excel/CSV/Google Sheets Import
"""

import csv
import datetime
import io
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
from email.parser import BytesParser
from email.policy import default as email_default
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from PIL import Image, ImageOps

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = BASE_DIR / "uploads"
AVATAR_DIR = UPLOAD_DIR / "avatars"
PRIZE_IMG_DIR = UPLOAD_DIR / "prizes"
BRAND_DIR = UPLOAD_DIR / "branding"
STATIC_DIR = BASE_DIR / "static"
DB_PATH = DATA_DIR / "lucky_draw.db"

for d in (DATA_DIR, AVATAR_DIR, PRIZE_IMG_DIR, BRAND_DIR, STATIC_DIR):
    d.mkdir(parents=True, exist_ok=True)

DRAW_LOCK = threading.Lock()
ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

DEFAULT_SETTINGS = {
    "event_name": "งานเลี้ยงสังสรรค์ปีใหม่ ประจำปี 2569",
    "org_name": "องค์กรของคุณ (Your Organization)",
    "org_logo": "",
    "bg_image": "",
    "theme_color": "gold-black",
    "sound_enabled": True,
    "display_duration": 4,
    "animation_speed": "normal",
    "fireworks_enabled": True,
    "confetti_enabled": True,
    "show_photos": True,
}


def now_iso() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_db_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db() -> None:
    conn = get_db_connection()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS participants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                employee_id TEXT DEFAULT '',
                full_name TEXT NOT NULL,
                position TEXT DEFAULT '',
                department TEXT DEFAULT '',
                photo_path TEXT DEFAULT '',
                extra_data TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_participants_emp_id
            ON participants(employee_id)
            WHERE employee_id IS NOT NULL AND TRIM(employee_id) != '';

            CREATE TABLE IF NOT EXISTS prizes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                prize_type TEXT NOT NULL CHECK(prize_type IN ('normal', 'grand')),
                quantity INTEGER NOT NULL DEFAULT 1 CHECK(quantity >= 1),
                image_path TEXT DEFAULT '',
                sort_order INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS winners (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prize_id INTEGER NOT NULL,
                participant_id INTEGER NOT NULL,
                prize_name TEXT NOT NULL,
                prize_type TEXT NOT NULL,
                employee_id TEXT DEFAULT '',
                full_name TEXT NOT NULL,
                position TEXT DEFAULT '',
                department TEXT DEFAULT '',
                photo_path TEXT DEFAULT '',
                extra_data TEXT DEFAULT '{}',
                won_at TEXT NOT NULL,
                FOREIGN KEY (prize_id) REFERENCES prizes(id) ON DELETE CASCADE,
                FOREIGN KEY (participant_id) REFERENCES participants(id) ON DELETE CASCADE,
                UNIQUE(prize_id, participant_id),
                UNIQUE(participant_id)
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                (k, json.dumps(v, ensure_ascii=False)),
            )
    finally:
        conn.close()


def get_all_settings(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    result = dict(DEFAULT_SETTINGS)
    for r in rows:
        try:
            result[r["key"]] = json.loads(r["value"])
        except Exception:
            result[r["key"]] = r["value"]
    return result


def save_resized_image(raw_bytes: bytes, category: str = "avatars", max_size: tuple = (600, 600)) -> str:
    """Validate, auto-resize, and store image locally so it persists across refreshes."""
    if category == "prizes":
        target_dir = PRIZE_IMG_DIR
        max_size = (800, 800)
    elif category == "branding":
        target_dir = BRAND_DIR
        max_size = (1280, 1280)
    else:
        target_dir = AVATAR_DIR
        max_size = (600, 600)

    img = Image.open(io.BytesIO(raw_bytes))
    img = ImageOps.exif_transpose(img)
    fmt = (img.format or "PNG").upper()
    if fmt not in ("JPEG", "JPG", "PNG", "WEBP"):
        fmt = "PNG"

    img.thumbnail(max_size, Image.Resampling.LANCZOS)

    ext = ".jpg" if fmt in ("JPEG", "JPG") else (".webp" if fmt == "WEBP" else ".png")
    filename = f"{uuid.uuid4().hex}{ext}"
    out_path = target_dir / filename

    if ext == ".jpg":
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            bg.paste(img, mask=img.split()[-1] if "A" in img.mode else None)
            img = bg
        elif img.mode != "RGB":
            img = img.convert("RGB")
        img.save(out_path, format="JPEG", quality=88, optimize=True)
    elif ext == ".webp":
        img.save(out_path, format="WEBP", quality=88)
    else:
        img.save(out_path, format="PNG", optimize=True)

    return f"/uploads/{category}/{filename}"


def download_and_save_image(url: str, category: str = "avatars") -> str:
    """Download image from URL and store locally."""
    url = (url or "").strip()
    if not url:
        return ""
    if url.startswith("/uploads/"):
        return url
    drive_match = re.search(r"drive\.google\.com/file/d/([a-zA-Z0-9_-]+)", url)
    if drive_match:
        file_id = drive_match.group(1)
        url = f"https://drive.google.com/uc?export=download&id={file_id}"

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; LuckyDrawBot/1.0)",
            "Accept": "image/*,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = resp.read(10 * 1024 * 1024)
    return save_resized_image(data, category=category)


def parse_google_sheets_url(url: str) -> str:
    """Convert any Google Sheets URL into a CSV export URL."""
    url = url.strip()
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", url)
    if not m:
        raise ValueError("ลิงก์ Google Sheets ไม่ถูกต้อง กรุณาตรวจสอบ URL")
    sheet_id = m.group(1)
    gid_match = re.search(r"[#&?]gid=([0-9]+)", url)
    gid = gid_match.group(1) if gid_match else "0"
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"


def parse_tabular_bytes(raw_bytes: bytes, filename: str = "") -> tuple[list[str], list[dict]]:
    """Parse .xlsx or .csv bytes into (headers, list_of_row_dicts)."""
    ext = Path(filename).suffix.lower()
    if ext == ".xlsx":
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        try:
            raw_headers = next(rows_iter)
        except StopIteration:
            return [], []
        headers = [
            str(h).strip() if h is not None and str(h).strip() else f"Column_{idx + 1}"
            for idx, h in enumerate(raw_headers)
        ]
        seen = {}
        unique_headers = []
        for h in headers:
            if h in seen:
                seen[h] += 1
                unique_headers.append(f"{h}_{seen[h]}")
            else:
                seen[h] = 0
                unique_headers.append(h)
        headers = unique_headers

        records = []
        for row in rows_iter:
            if row is None or all(cell is None or str(cell).strip() == "" for cell in row):
                continue
            rec = {}
            for idx, h in enumerate(headers):
                val = row[idx] if idx < len(row) else ""
                rec[h] = "" if val is None else str(val).strip()
            records.append(rec)
        return headers, records
    else:
        text = None
        for enc in ("utf-8-sig", "utf-8", "cp874", "tis-620", "latin-1"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError("ไม่สามารถอ่านไฟล์ CSV ได้ กรุณาบันทึกเป็น UTF-8")
        reader = csv.reader(io.StringIO(text))
        all_rows = [r for r in reader if any(c.strip() for c in r)]
        if not all_rows:
            return [], []
        headers = [h.strip() if h.strip() else f"Column_{idx + 1}" for idx, h in enumerate(all_rows[0])]
        records = []
        for r in all_rows[1:]:
            rec = {}
            for idx, h in enumerate(headers):
                rec[h] = r[idx].strip() if idx < len(r) else ""
            records.append(rec)
        return headers, records


def auto_guess_mapping(headers: list[str]) -> dict:
    """Guess standard fields from column headers (Thai & English)."""
    mapping = {
        "full_name": "",
        "position": "",
        "department": "",
        "employee_id": "",
        "photo_url": "",
    }
    patterns = {
        "employee_id": [r"รหัส", r"emp", r"employee.?id", r"staff.?id", r"code", r"^id$"],
        "full_name": [r"ชื่อ", r"name", r"full.?name", r"พนักงาน"],
        "position": [r"ตำแหน่ง", r"position", r"title", r"role", r"job"],
        "department": [r"แผนก", r"ฝ่าย", r"สังกัด", r"dept", r"department", r"division", r"team"],
        "photo_url": [r"รูป", r"ภาพ", r"photo", r"image", r"avatar", r"img", r"url", r"pic"],
    }
    used = set()
    for field, pats in patterns.items():
        for h in headers:
            if h in used:
                continue
            hl = h.lower()
            if any(re.search(p, hl) for p in pats):
                mapping[field] = h
                used.add(h)
                break
    return mapping


def parse_multipart(content_type: str, body: bytes) -> tuple[dict, dict]:
    """Parse multipart/form-data using Python stdlib email.parser."""
    header_bytes = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = BytesParser(policy=email_default).parsebytes(header_bytes + body)
    fields = {}
    files = {}
    if msg.is_multipart():
        for part in msg.iter_parts():
            disp = part.get("Content-Disposition", "")
            if not disp:
                continue
            name = part.get_param("name", header="Content-Disposition")
            filename = part.get_param("filename", header="Content-Disposition")
            payload = part.get_payload(decode=True) or b""
            if filename is not None:
                files[name] = {"filename": filename, "data": payload}
            elif name is not None:
                fields[name] = payload.decode("utf-8", errors="replace")
    return fields, files


def row_to_participant(r: sqlite3.Row) -> dict:
    try:
        extra = json.loads(r["extra_data"] or "{}")
    except Exception:
        extra = {}
    return {
        "id": r["id"],
        "employee_id": r["employee_id"] or "",
        "full_name": r["full_name"],
        "position": r["position"] or "",
        "department": r["department"] or "",
        "photo_path": r["photo_path"] or "",
        "extra_data": extra,
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    }


def get_eligible_participants(conn: sqlite3.Connection, prize_id: int, prize_type: str) -> list[dict]:
    """
    Core eligibility rule:
    - Any participant who has already won ANY prize cannot win another prize until draw history is cleared.
    """
    rows = conn.execute(
        """
        SELECT p.* FROM participants p
        WHERE NOT EXISTS (
            SELECT 1 FROM winners w WHERE w.participant_id = p.id
        )
        ORDER BY p.id ASC
        """
    ).fetchall()
    return [row_to_participant(r) for r in rows]


class LuckyDrawHandler(BaseHTTPRequestHandler):
    server_version = "NewYearLuckyDraw/1.0"

    def log_message(self, format, *args):
        pass

    def _send_json(self, data: dict | list, status: int = 200) -> None:
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _send_bytes(self, data: bytes, content_type: str, filename: str = "") -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if filename:
            encoded_name = urllib.parse.quote(filename)
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{encoded_name}")
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _read_raw_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(length) if length > 0 else b""

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if path == "/" or path == "/index.html":
                file_path = STATIC_DIR / "index.html"
                return self._send_bytes(file_path.read_bytes(), "text/html; charset=utf-8")
            if path.startswith("/static/"):
                rel = path[len("/static/"):].lstrip("/")
                file_path = (STATIC_DIR / rel).resolve()
                if not str(file_path).startswith(str(STATIC_DIR.resolve())) or not file_path.is_file():
                    return self.send_error(HTTPStatus.NOT_FOUND)
                ctype, _ = mimetypes.guess_type(str(file_path))
                return self._send_bytes(file_path.read_bytes(), ctype or "application/octet-stream")
            if path.startswith("/uploads/"):
                rel = path[len("/uploads/"):].lstrip("/")
                file_path = (UPLOAD_DIR / rel).resolve()
                if not str(file_path).startswith(str(UPLOAD_DIR.resolve())) or not file_path.is_file():
                    return self.send_error(HTTPStatus.NOT_FOUND)
                ctype, _ = mimetypes.guess_type(str(file_path))
                return self._send_bytes(file_path.read_bytes(), ctype or "application/octet-stream")

            if path == "/api/health":
                return self._send_json({"ok": True, "time": now_iso()})

            if path == "/api/settings":
                conn = get_db_connection()
                try:
                    return self._send_json({"settings": get_all_settings(conn)})
                finally:
                    conn.close()

            if path == "/api/participants":
                q = (qs.get("q", [""])[0] or "").strip().lower()
                conn = get_db_connection()
                try:
                    rows = conn.execute("SELECT * FROM participants ORDER BY id DESC").fetchall()
                    items = [row_to_participant(r) for r in rows]
                    if q:
                        filtered = []
                        for it in items:
                            hay = " ".join(
                                [
                                    it["employee_id"],
                                    it["full_name"],
                                    it["position"],
                                    it["department"],
                                    " ".join(str(v) for v in it["extra_data"].values()),
                                ]
                            ).lower()
                            if q in hay:
                                filtered.append(it)
                        items = filtered
                    return self._send_json({"participants": items, "total": len(items)})
                finally:
                    conn.close()

            if path == "/api/prizes":
                conn = get_db_connection()
                try:
                    rows = conn.execute(
                        """
                        SELECT pr.*,
                               (SELECT COUNT(*) FROM winners w WHERE w.prize_id = pr.id) AS won_count
                        FROM prizes pr
                        ORDER BY CASE WHEN pr.prize_type = 'grand' THEN 1 ELSE 0 END ASC, pr.sort_order ASC, pr.id ASC
                        """
                    ).fetchall()
                    prizes = []
                    for r in rows:
                        qty = r["quantity"]
                        won = r["won_count"]
                        elig = len(get_eligible_participants(conn, r["id"], r["prize_type"]))
                        prizes.append(
                            {
                                "id": r["id"],
                                "name": r["name"],
                                "prize_type": r["prize_type"],
                                "quantity": qty,
                                "won_count": won,
                                "remaining_count": max(0, qty - won),
                                "eligible_count": elig,
                                "image_path": r["image_path"] or "",
                                "sort_order": r["sort_order"],
                                "created_at": r["created_at"],
                            }
                        )
                    return self._send_json({"prizes": prizes})
                finally:
                    conn.close()

            if path.startswith("/api/draw/eligible/"):
                prize_id = int(path.split("/")[-1])
                conn = get_db_connection()
                try:
                    pr = conn.execute("SELECT * FROM prizes WHERE id = ?", (prize_id,)).fetchone()
                    if not pr:
                        return self._send_json({"error": "ไม่พบรายการรางวัล"}, status=404)
                    won_cnt = conn.execute("SELECT COUNT(*) FROM winners WHERE prize_id = ?", (prize_id,)).fetchone()[0]
                    remaining = max(0, pr["quantity"] - won_cnt)
                    eligible = get_eligible_participants(conn, prize_id, pr["prize_type"])
                    return self._send_json(
                        {
                            "prize": {
                                "id": pr["id"],
                                "name": pr["name"],
                                "prize_type": pr["prize_type"],
                                "quantity": pr["quantity"],
                                "won_count": won_cnt,
                                "remaining_count": remaining,
                                "image_path": pr["image_path"] or "",
                            },
                            "eligible": eligible,
                            "eligible_count": len(eligible),
                        }
                    )
                finally:
                    conn.close()

            if path == "/api/winners":
                q = (qs.get("q", [""])[0] or "").strip().lower()
                prize_type = (qs.get("prize_type", [""])[0] or "").strip()
                prize_id = (qs.get("prize_id", [""])[0] or "").strip()
                conn = get_db_connection()
                try:
                    rows = conn.execute("SELECT * FROM winners ORDER BY id DESC").fetchall()
                    winners = []
                    for r in rows:
                        if prize_type and r["prize_type"] != prize_type:
                            continue
                        if prize_id and str(r["prize_id"]) != prize_id:
                            continue
                        try:
                            extra = json.loads(r["extra_data"] or "{}")
                        except Exception:
                            extra = {}
                        item = {
                            "id": r["id"],
                            "prize_id": r["prize_id"],
                            "participant_id": r["participant_id"],
                            "prize_name": r["prize_name"],
                            "prize_type": r["prize_type"],
                            "employee_id": r["employee_id"] or "",
                            "full_name": r["full_name"],
                            "position": r["position"] or "",
                            "department": r["department"] or "",
                            "photo_path": r["photo_path"] or "",
                            "extra_data": extra,
                            "won_at": r["won_at"],
                        }
                        if q:
                            hay = f"{item['prize_name']} {item['employee_id']} {item['full_name']} {item['position']} {item['department']}".lower()
                            if q not in hay:
                                continue
                        winners.append(item)
                    return self._send_json({"winners": winners, "total": len(winners)})
                finally:
                    conn.close()

            if path == "/api/winners/export":
                conn = get_db_connection()
                try:
                    rows = conn.execute("SELECT * FROM winners ORDER BY id ASC").fetchall()
                    wb = openpyxl.Workbook()
                    ws = wb.active
                    ws.title = "ประวัติผู้ได้รับรางวัล"
                    headers = [
                        "ลำดับ",
                        "ชื่อรางวัล",
                        "ประเภทรางวัล",
                        "รหัสพนักงาน",
                        "ชื่อ-นามสกุล",
                        "ตำแหน่ง",
                        "แผนก",
                        "วันที่และเวลาที่ได้รับรางวัล",
                    ]
                    ws.append(headers)
                    header_fill = PatternFill(start_color="1F1F2E", end_color="1F1F2E", fill_type="solid")
                    header_font = Font(color="FFD700", bold=True, size=12)
                    for col_idx in range(1, len(headers) + 1):
                        cell = ws.cell(row=1, column=col_idx)
                        cell.fill = header_fill
                        cell.font = header_font
                        cell.alignment = Alignment(horizontal="center", vertical="center")

                    for idx, r in enumerate(rows, start=1):
                        ptype_th = "รางวัลใหญ่ (Grand Prize)" if r["prize_type"] == "grand" else "รางวัลธรรมดา"
                        ws.append(
                            [
                                idx,
                                r["prize_name"],
                                ptype_th,
                                r["employee_id"] or "-",
                                r["full_name"],
                                r["position"] or "-",
                                r["department"] or "-",
                                r["won_at"],
                            ]
                        )

                    for col in ws.columns:
                        max_len = max(len(str(c.value or "")) for c in col)
                        ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 6, 14), 45)

                    out = io.BytesIO()
                    wb.save(out)
                    return self._send_bytes(
                        out.getvalue(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        filename=f"lucky_draw_winners_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                    )
                finally:
                    conn.close()

            if path == "/api/backup/export":
                conn = get_db_connection()
                try:
                    data = {
                        "exported_at": now_iso(),
                        "settings": get_all_settings(conn),
                        "participants": [dict(r) for r in conn.execute("SELECT * FROM participants ORDER BY id ASC").fetchall()],
                        "prizes": [dict(r) for r in conn.execute("SELECT * FROM prizes ORDER BY id ASC").fetchall()],
                        "winners": [dict(r) for r in conn.execute("SELECT * FROM winners ORDER BY id ASC").fetchall()],
                    }
                    payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
                    return self._send_bytes(
                        payload,
                        "application/json; charset=utf-8",
                        filename=f"lucky_draw_backup_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                    )
                finally:
                    conn.close()

            return self.send_error(HTTPStatus.NOT_FOUND)
        except Exception as e:
            return self._send_json({"error": str(e)}, status=500)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/upload-image":
                ctype = self.headers.get("Content-Type", "")
                raw = self._read_raw_body()
                if "multipart/form-data" in ctype:
                    fields, files = parse_multipart(ctype, raw)
                    category = fields.get("category", "avatars")
                    f = files.get("file")
                    if not f:
                        return self._send_json({"error": "ไม่พบไฟล์รูปภาพ"}, status=400)
                    ext = Path(f["filename"]).suffix.lower()
                    if ext and ext not in ALLOWED_IMAGE_EXTS:
                        return self._send_json({"error": "รองรับเฉพาะไฟล์ JPG, JPEG, PNG และ WEBP"}, status=400)
                    saved_url = save_resized_image(f["data"], category=category)
                    return self._send_json({"url": saved_url, "status": "saved", "timestamp": now_iso()})
                else:
                    body = json.loads(raw.decode("utf-8"))
                    category = body.get("category", "avatars")
                    img_url = body.get("url", "")
                    if not img_url:
                        return self._send_json({"error": "กรุณาระบุ URL รูปภาพ"}, status=400)
                    saved_url = download_and_save_image(img_url, category=category)
                    return self._send_json({"url": saved_url, "status": "saved", "timestamp": now_iso()})

            if path == "/api/import/preview":
                ctype = self.headers.get("Content-Type", "")
                raw = self._read_raw_body()
                if "multipart/form-data" in ctype:
                    fields, files = parse_multipart(ctype, raw)
                    f = files.get("file")
                    if not f:
                        return self._send_json({"error": "กรุณาเลือกไฟล์ Excel (.xlsx) หรือ CSV"}, status=400)
                    headers, records = parse_tabular_bytes(f["data"], f["filename"])
                else:
                    body = json.loads(raw.decode("utf-8"))
                    gs_url = (body.get("google_sheets_url") or "").strip()
                    if not gs_url:
                        return self._send_json({"error": "กรุณาระบุลิงก์ Google Sheets"}, status=400)
                    csv_url = parse_google_sheets_url(gs_url)
                    req = urllib.request.Request(csv_url, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(req, timeout=15) as resp:
                        csv_bytes = resp.read()
                    headers, records = parse_tabular_bytes(csv_bytes, "sheet.csv")

                if not headers:
                    return self._send_json({"error": "ไม่พบข้อมูลในไฟล์หรือชีต"}, status=400)

                return self._send_json(
                    {
                        "headers": headers,
                        "preview_rows": records[:10],
                        "total_rows": len(records),
                        "suggested_mapping": auto_guess_mapping(headers),
                        "records": records,
                    }
                )

            if path == "/api/import/commit":
                body = self._read_json_body()
                records = body.get("records") or []
                mapping = body.get("mapping") or {}
                duplicate_mode = body.get("duplicate_mode", "skip")

                col_name = mapping.get("full_name", "")
                col_pos = mapping.get("position", "")
                col_dept = mapping.get("department", "")
                col_emp = mapping.get("employee_id", "")
                col_photo = mapping.get("photo_url", "")

                if not col_name:
                    return self._send_json({"error": "กรุณาเลือกคอลัมน์สำหรับ ชื่อ-นามสกุล"}, status=400)

                conn = get_db_connection()
                inserted = 0
                updated = 0
                skipped = 0
                image_errors = 0
                ts = now_iso()

                try:
                    conn.execute("BEGIN IMMEDIATE")
                    for rec in records:
                        full_name = str(rec.get(col_name, "")).strip()
                        if not full_name:
                            continue
                        emp_id = str(rec.get(col_emp, "")).strip() if col_emp else ""
                        pos = str(rec.get(col_pos, "")).strip() if col_pos else ""
                        dept = str(rec.get(col_dept, "")).strip() if col_dept else ""
                        photo_url = str(rec.get(col_photo, "")).strip() if col_photo else ""

                        local_photo = ""
                        if photo_url:
                            try:
                                local_photo = download_and_save_image(photo_url, category="avatars")
                            except Exception:
                                image_errors += 1
                                local_photo = ""

                        extra_json = json.dumps(rec, ensure_ascii=False)

                        existing = None
                        if emp_id:
                            existing = conn.execute(
                                "SELECT id, photo_path FROM participants WHERE employee_id = ?",
                                (emp_id,),
                            ).fetchone()

                        if existing:
                            if duplicate_mode == "update":
                                final_photo = local_photo or existing["photo_path"]
                                conn.execute(
                                    """
                                    UPDATE participants
                                    SET full_name = ?, position = ?, department = ?, photo_path = ?, extra_data = ?, updated_at = ?
                                    WHERE id = ?
                                    """,
                                    (full_name, pos, dept, final_photo, extra_json, ts, existing["id"]),
                                )
                                updated += 1
                            else:
                                skipped += 1
                        else:
                            conn.execute(
                                """
                                INSERT INTO participants (employee_id, full_name, position, department, photo_path, extra_data, created_at, updated_at)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (emp_id, full_name, pos, dept, local_photo, extra_json, ts, ts),
                            )
                            inserted += 1
                    conn.execute("COMMIT")
                except Exception as e:
                    conn.execute("ROLLBACK")
                    return self._send_json({"error": f"บันทึกข้อมูลไม่สำเร็จ: {e}"}, status=500)
                finally:
                    conn.close()

                return self._send_json(
                    {
                        "status": "saved",
                        "timestamp": ts,
                        "inserted": inserted,
                        "updated": updated,
                        "skipped_duplicates": skipped,
                        "image_errors": image_errors,
                    }
                )

            if path == "/api/participants":
                body = self._read_json_body()
                full_name = (body.get("full_name") or "").strip()
                if not full_name:
                    return self._send_json({"error": "กรุณาระบุชื่อ-นามสกุล"}, status=400)
                emp_id = (body.get("employee_id") or "").strip()
                pos = (body.get("position") or "").strip()
                dept = (body.get("department") or "").strip()
                photo_path = (body.get("photo_path") or "").strip()
                extra_data = body.get("extra_data") or {}

                if photo_path and photo_path.startswith(("http://", "https://")):
                    try:
                        photo_path = download_and_save_image(photo_path, category="avatars")
                    except Exception:
                        photo_path = ""

                conn = get_db_connection()
                ts = now_iso()
                try:
                    if emp_id:
                        dup = conn.execute(
                            "SELECT id FROM participants WHERE employee_id = ?", (emp_id,)
                        ).fetchone()
                        if dup:
                            return self._send_json(
                                {"error": f"รหัสพนักงาน '{emp_id}' มีอยู่ในระบบแล้ว (ห้ามซ้ำ)"}, status=409
                            )
                    cur = conn.execute(
                        """
                        INSERT INTO participants (employee_id, full_name, position, department, photo_path, extra_data, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (emp_id, full_name, pos, dept, photo_path, json.dumps(extra_data, ensure_ascii=False), ts, ts),
                    )
                    row = conn.execute("SELECT * FROM participants WHERE id = ?", (cur.lastrowid,)).fetchone()
                    return self._send_json({"participant": row_to_participant(row), "status": "saved", "timestamp": ts}, status=201)
                finally:
                    conn.close()

            if path == "/api/prizes":
                body = self._read_json_body()
                name = (body.get("name") or "").strip()
                prize_type = body.get("prize_type", "normal")
                if prize_type not in ("normal", "grand"):
                    prize_type = "normal"
                quantity = 1 if prize_type == "grand" else max(1, int(body.get("quantity", 1)))
                image_path = (body.get("image_path") or "").strip()
                if image_path and image_path.startswith(("http://", "https://")):
                    try:
                        image_path = download_and_save_image(image_path, category="prizes")
                    except Exception:
                        image_path = ""
                if not name:
                    return self._send_json({"error": "กรุณาระบุชื่อรางวัล"}, status=400)

                conn = get_db_connection()
                ts = now_iso()
                try:
                    cur = conn.execute(
                        """
                        INSERT INTO prizes (name, prize_type, quantity, image_path, created_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (name, prize_type, quantity, image_path, ts),
                    )
                    return self._send_json({"id": cur.lastrowid, "status": "saved", "timestamp": ts}, status=201)
                finally:
                    conn.close()

            if path.startswith("/api/draw/execute/"):
                prize_id = int(path.split("/")[-1])
                if not DRAW_LOCK.acquire(blocking=False):
                    return self._send_json(
                        {"error": "ระบบกำลังดำเนินการสุ่มรางวัลอยู่ กรุณารอสักครู่ (ป้องกันการกดสุ่มซ้ำ)"}, status=429
                    )
                resp_data, resp_status = {}, 500
                try:
                    conn = get_db_connection()
                    try:
                        conn.execute("BEGIN IMMEDIATE")
                        pr = conn.execute("SELECT * FROM prizes WHERE id = ?", (prize_id,)).fetchone()
                        if not pr:
                            conn.execute("ROLLBACK")
                            resp_data, resp_status = {"error": "ไม่พบรายการรางวัล"}, 404
                        else:
                            won_cnt = conn.execute(
                                "SELECT COUNT(*) FROM winners WHERE prize_id = ?", (prize_id,)
                            ).fetchone()[0]
                            max_qty = 1 if pr["prize_type"] == "grand" else pr["quantity"]
                            if won_cnt >= max_qty:
                                conn.execute("ROLLBACK")
                                resp_data, resp_status = {"error": f"รางวัล '{pr['name']}' สุ่มครบจำนวนที่กำหนดแล้ว"}, 400
                            else:
                                eligible = get_eligible_participants(conn, prize_id, pr["prize_type"])
                                if not eligible:
                                    conn.execute("ROLLBACK")
                                    msg = (
                                        "ไม่มีผู้มีสิทธิ์ลุ้นรางวัลใหญ่ (ผู้เข้าร่วมทุกคนได้รับรางวัลธรรมดาไปแล้ว หรือไม่มีรายชื่อในระบบ)"
                                        if pr["prize_type"] == "grand"
                                        else "ไม่มีผู้เข้าร่วมที่มีสิทธิ์สุ่มรางวัลนี้เหลืออยู่"
                                    )
                                    resp_data, resp_status = {"error": msg}, 400
                                else:
                                    req_body = {}
                                    try:
                                        req_body = self._read_json_body()
                                    except Exception:
                                        req_body = {}
                                    req_pid = req_body.get("participant_id")
                                    matched = [e for e in eligible if e["id"] == req_pid] if req_pid else []
                                    winner = matched[0] if matched else secrets.choice(eligible)
                                    ts = now_iso()
                                    conn.execute(
                                        """
                                        INSERT INTO winners (
                                            prize_id, participant_id, prize_name, prize_type,
                                            employee_id, full_name, position, department,
                                            photo_path, extra_data, won_at
                                        )
                                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                        """,
                                        (
                                            pr["id"],
                                            winner["id"],
                                            pr["name"],
                                            pr["prize_type"],
                                            winner["employee_id"],
                                            winner["full_name"],
                                            winner["position"],
                                            winner["department"],
                                            winner["photo_path"],
                                            json.dumps(winner["extra_data"], ensure_ascii=False),
                                            ts,
                                        ),
                                    )
                                    conn.execute("COMMIT")
                                    new_won_cnt = won_cnt + 1
                                    resp_data = {
                                        "status": "saved",
                                        "timestamp": ts,
                                        "winner": {
                                            **winner,
                                            "prize_id": pr["id"],
                                            "prize_name": pr["name"],
                                            "prize_type": pr["prize_type"],
                                            "prize_image": pr["image_path"] or "",
                                            "won_at": ts,
                                        },
                                        "prize_status": {
                                            "id": pr["id"],
                                            "quantity": max_qty,
                                            "won_count": new_won_cnt,
                                            "remaining_count": max(0, max_qty - new_won_cnt),
                                        },
                                    }
                                    resp_status = 200
                    except sqlite3.IntegrityError:
                        conn.execute("ROLLBACK")
                        resp_data, resp_status = {"error": "ตรวจพบการบันทึกผู้ชนะซ้ำ ระบบได้ป้องกันการบันทึกซ้ำแล้ว"}, 409
                    except Exception as e:
                        conn.execute("ROLLBACK")
                        resp_data, resp_status = {"error": str(e)}, 500
                    finally:
                        conn.close()
                finally:
                    DRAW_LOCK.release()
                return self._send_json(resp_data, status=resp_status)

            if path == "/api/history/clear":
                body = self._read_json_body()
                scope = body.get("scope", "all")
                conn = get_db_connection()
                ts = now_iso()
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    if scope == "normal":
                        cur = conn.execute("DELETE FROM winners WHERE prize_type = 'normal'")
                    elif scope == "grand":
                        cur = conn.execute("DELETE FROM winners WHERE prize_type = 'grand'")
                    else:
                        cur = conn.execute("DELETE FROM winners")
                    deleted_count = cur.rowcount
                    conn.execute("COMMIT")
                    return self._send_json(
                        {
                            "status": "saved",
                            "timestamp": ts,
                            "deleted_winners": deleted_count,
                            "scope": scope,
                        }
                    )
                except Exception as e:
                    conn.execute("ROLLBACK")
                    return self._send_json({"error": str(e)}, status=500)
                finally:
                    conn.close()

            if path == "/api/backup/restore":
                body = self._read_json_body()
                conn = get_db_connection()
                ts = now_iso()
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    conn.execute("DELETE FROM winners")
                    conn.execute("DELETE FROM prizes")
                    conn.execute("DELETE FROM participants")
                    for p in body.get("participants", []):
                        conn.execute(
                            """
                            INSERT INTO participants (id, employee_id, full_name, position, department, photo_path, extra_data, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                p["id"],
                                p.get("employee_id", ""),
                                p["full_name"],
                                p.get("position", ""),
                                p.get("department", ""),
                                p.get("photo_path", ""),
                                p.get("extra_data", "{}"),
                                p.get("created_at", ts),
                                p.get("updated_at", ts),
                            ),
                        )
                    for pr in body.get("prizes", []):
                        conn.execute(
                            """
                            INSERT INTO prizes (id, name, prize_type, quantity, image_path, sort_order, created_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                pr["id"],
                                pr["name"],
                                pr["prize_type"],
                                pr["quantity"],
                                pr.get("image_path", ""),
                                pr.get("sort_order", 0),
                                pr.get("created_at", ts),
                            ),
                        )
                    for w in body.get("winners", []):
                        conn.execute(
                            """
                            INSERT INTO winners (id, prize_id, participant_id, prize_name, prize_type, employee_id, full_name, position, department, photo_path, extra_data, won_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                w["id"],
                                w["prize_id"],
                                w["participant_id"],
                                w["prize_name"],
                                w["prize_type"],
                                w.get("employee_id", ""),
                                w["full_name"],
                                w.get("position", ""),
                                w.get("department", ""),
                                w.get("photo_path", ""),
                                w.get("extra_data", "{}"),
                                w.get("won_at", ts),
                            ),
                        )
                    for k, v in (body.get("settings") or {}).items():
                        conn.execute(
                            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                            (k, json.dumps(v, ensure_ascii=False)),
                        )
                    conn.execute("COMMIT")
                    return self._send_json({"status": "saved", "timestamp": ts})
                except Exception as e:
                    conn.execute("ROLLBACK")
                    return self._send_json({"error": str(e)}, status=500)
                finally:
                    conn.close()

            return self.send_error(HTTPStatus.NOT_FOUND)
        except Exception as e:
            return self._send_json({"error": str(e)}, status=500)

    def do_PUT(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json_body()
            ts = now_iso()

            if path == "/api/settings":
                conn = get_db_connection()
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    for k, v in body.items():
                        if k in DEFAULT_SETTINGS:
                            conn.execute(
                                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                                (k, json.dumps(v, ensure_ascii=False)),
                            )
                    conn.execute("COMMIT")
                    return self._send_json({"settings": get_all_settings(conn), "status": "saved", "timestamp": ts})
                except Exception as e:
                    conn.execute("ROLLBACK")
                    return self._send_json({"error": str(e)}, status=500)
                finally:
                    conn.close()

            if path.startswith("/api/participants/"):
                pid = int(path.split("/")[-1])
                full_name = (body.get("full_name") or "").strip()
                if not full_name:
                    return self._send_json({"error": "กรุณาระบุชื่อ-นามสกุล"}, status=400)
                emp_id = (body.get("employee_id") or "").strip()
                pos = (body.get("position") or "").strip()
                dept = (body.get("department") or "").strip()
                photo_path = (body.get("photo_path") or "").strip()
                if photo_path and photo_path.startswith(("http://", "https://")):
                    try:
                        photo_path = download_and_save_image(photo_path, category="avatars")
                    except Exception:
                        pass

                conn = get_db_connection()
                try:
                    if emp_id:
                        dup = conn.execute(
                            "SELECT id FROM participants WHERE employee_id = ? AND id != ?",
                            (emp_id, pid),
                        ).fetchone()
                        if dup:
                            return self._send_json(
                                {"error": f"รหัสพนักงาน '{emp_id}' ซ้ำกับผู้เข้าร่วมอื่น"}, status=409
                            )
                    conn.execute(
                        """
                        UPDATE participants
                        SET employee_id = ?, full_name = ?, position = ?, department = ?, photo_path = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (emp_id, full_name, pos, dept, photo_path, ts, pid),
                    )
                    row = conn.execute("SELECT * FROM participants WHERE id = ?", (pid,)).fetchone()
                    if not row:
                        return self._send_json({"error": "ไม่พบผู้เข้าร่วม"}, status=404)
                    return self._send_json({"participant": row_to_participant(row), "status": "saved", "timestamp": ts})
                finally:
                    conn.close()

            if path.startswith("/api/prizes/"):
                pr_id = int(path.split("/")[-1])
                name = (body.get("name") or "").strip()
                if not name:
                    return self._send_json({"error": "กรุณาระบุชื่อรางวัล"}, status=400)
                prize_type = body.get("prize_type", "normal")
                if prize_type not in ("normal", "grand"):
                    prize_type = "normal"
                quantity = 1 if prize_type == "grand" else max(1, int(body.get("quantity", 1)))
                image_path = (body.get("image_path") or "").strip()
                if image_path and image_path.startswith(("http://", "https://")):
                    try:
                        image_path = download_and_save_image(image_path, category="prizes")
                    except Exception:
                        pass

                conn = get_db_connection()
                try:
                    conn.execute(
                        "UPDATE prizes SET name = ?, prize_type = ?, quantity = ?, image_path = ? WHERE id = ?",
                        (name, prize_type, quantity, image_path, pr_id),
                    )
                    return self._send_json({"status": "saved", "timestamp": ts})
                finally:
                    conn.close()

            return self.send_error(HTTPStatus.NOT_FOUND)
        except Exception as e:
            return self._send_json({"error": str(e)}, status=500)

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            conn = get_db_connection()
            ts = now_iso()
            try:
                if path.startswith("/api/participants/"):
                    pid = int(path.split("/")[-1])
                    conn.execute("DELETE FROM participants WHERE id = ?", (pid,))
                    return self._send_json({"status": "saved", "timestamp": ts})
                if path.startswith("/api/prizes/"):
                    pr_id = int(path.split("/")[-1])
                    conn.execute("DELETE FROM prizes WHERE id = ?", (pr_id,))
                    return self._send_json({"status": "saved", "timestamp": ts})
                return self.send_error(HTTPStatus.NOT_FOUND)
            finally:
                conn.close()
        except Exception as e:
            return self._send_json({"error": str(e)}, status=500)


def run_server(host: str = "0.0.0.0", port: int = 8080) -> None:
    init_db()
    server = ThreadingHTTPServer((host, port), LuckyDrawHandler)
    print(f"New Year Lucky Draw Server running at http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    import argparse

    default_port = int(os.environ.get("PORT", 8080))
    default_host = os.environ.get("HOST", "0.0.0.0")
    parser = argparse.ArgumentParser(description="New Year Lucky Draw Web Application")
    parser.add_argument("--host", default=default_host)
    parser.add_argument("--port", type=int, default=default_port)
    args = parser.parse_args()
    run_server(args.host, args.port)
