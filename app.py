import json
import os
import sqlite3
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib import error, request

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "calories.db"

SYSTEM_PROMPT = """You are a nutrition assistant. Given a user's food log text, estimate calories and macros.
Return ONLY valid JSON in this exact schema:
{
  "items": [{"name": "string", "quantity": "string", "calories": number, "protein_g": number, "carbs_g": number, "fat_g": number}],
  "totals": {"calories": number, "protein_g": number, "carbs_g": number, "fat_g": number}
}
"""


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_date TEXT NOT NULL,
                input_text TEXT NOT NULL,
                result_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )


def estimate_nutrition(text: str) -> dict:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set.")

    payload = {
        "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        "input": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        "temperature": 0.2,
    }

    req = request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"OpenAI request failed: {exc.code} {details}") from exc

    output_text = body.get("output_text", "").strip()
    if not output_text:
        raise RuntimeError("OpenAI returned an empty response.")

    parsed = json.loads(output_text)
    if "items" not in parsed or "totals" not in parsed:
        raise RuntimeError("Model response missing required fields.")
    return parsed


def render_page(selected_date: str) -> bytes:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT input_text, result_json FROM entries WHERE entry_date = ? ORDER BY created_at ASC",
            (selected_date,),
        ).fetchall()

    entries_html = ""
    totals = {"calories": 0.0, "protein_g": 0.0, "carbs_g": 0.0, "fat_g": 0.0}

    for row in rows:
        result = json.loads(row["result_json"])
        t = result.get("totals", {})
        totals["calories"] += float(t.get("calories", 0))
        totals["protein_g"] += float(t.get("protein_g", 0))
        totals["carbs_g"] += float(t.get("carbs_g", 0))
        totals["fat_g"] += float(t.get("fat_g", 0))
        entries_html += (
            f"<article class='entry'><p><strong>Input:</strong> {row['input_text']}</p>"
            f"<p><strong>Totals:</strong> {t.get('calories',0):.0f} kcal, "
            f"P {t.get('protein_g',0):.1f}g, C {t.get('carbs_g',0):.1f}g, F {t.get('fat_g',0):.1f}g</p></article>"
        )

    if not entries_html:
        entries_html = "<p>No entries for this date yet.</p>"

    html = f"""<!doctype html>
<html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Local Calorie Tracker</title>
<style>
body{{font-family:system-ui;margin:0;background:#f5f7fb;color:#111827}} .container{{max-width:800px;margin:2rem auto;padding:0 1rem}}
.card{{background:#fff;border-radius:12px;padding:1rem;margin:1rem 0;box-shadow:0 1px 4px rgba(0,0,0,.08)}}
textarea,input,button{{font:inherit}} textarea,input{{width:100%;padding:.6rem;border:1px solid #cbd5e1;border-radius:8px;box-sizing:border-box}}
button{{background:#2563eb;color:#fff;border:0;border-radius:8px;padding:.55rem .9rem;cursor:pointer}} button.secondary{{background:#64748b}}
.row{{display:flex;gap:.7rem;margin-top:.8rem}} .entry{{border-top:1px solid #e2e8f0;padding:.7rem 0}} .entry:first-child{{border-top:0}}
</style></head>
<body><main class='container'>
<h1>Local Calorie Tracker</h1><p>Type what you ate. ChatGPT estimates calories + macros and stores it locally.</p>
<section class='card'>
<label>Date</label><input id='entry-date' type='date' value='{selected_date}' />
<label>What did you eat?</label><textarea id='food-input' rows='4'></textarea>
<div class='row'><button id='submit-btn'>Analyze + Save</button><button class='secondary' id='reset-btn'>Reset Day</button></div>
<p id='status'></p></section>
<section class='card'><h2>Daily totals</h2>
<ul><li><strong>Calories:</strong> <span id='t-cal'>{totals['calories']:.0f}</span> kcal</li>
<li><strong>Protein:</strong> <span id='t-pro'>{totals['protein_g']:.1f}</span> g</li>
<li><strong>Carbs:</strong> <span id='t-carb'>{totals['carbs_g']:.1f}</span> g</li>
<li><strong>Fat:</strong> <span id='t-fat'>{totals['fat_g']:.1f}</span> g</li></ul></section>
<section class='card'><h2>Entries</h2>{entries_html}</section>
</main>
<script>
const statusEl=document.getElementById('status');const dateEl=document.getElementById('entry-date');const inputEl=document.getElementById('food-input');
function setStatus(m,e=false){{statusEl.textContent=m;statusEl.style.color=e?'#b91c1c':'#065f46';}}
document.getElementById('submit-btn').addEventListener('click', async()=>{{const text=inputEl.value.trim();const date=dateEl.value;if(!text) return setStatus('Please enter what you ate.',true);setStatus('Analyzing...');
try{{const res=await fetch('/api/entries',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{text,date}})}});const data=await res.json();if(!res.ok)throw new Error(data.error||'Request failed');window.location='/?date='+encodeURIComponent(date);}}catch(err){{setStatus(err.message,true)}}
}});
document.getElementById('reset-btn').addEventListener('click', async()=>{{const date=dateEl.value;if(!confirm('Delete all entries for '+date+'?'))return;const res=await fetch('/api/reset',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{date}})}});if(res.ok)window.location='/?date='+encodeURIComponent(date);}});
dateEl.addEventListener('change',()=>window.location='/?date='+encodeURIComponent(dateEl.value));
</script></body></html>"""
    return html.encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    def _json(self, status: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path == "/favicon.ico":
            self.send_response(HTTPStatus.NO_CONTENT)
            self.end_headers()
            return

        if path not in {"/", "/index.html"}:
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        selected_date = date.today().isoformat()
        for pair in query.split("&"):
            if pair.startswith("date="):
                selected_date = pair.split("=", 1)[1]

        body = render_page(selected_date)
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path not in {"/api/entries", "/api/reset"}:
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        content_length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(content_length) or "{}")
        entry_date = str(payload.get("date", date.today().isoformat())).strip()

        if self.path == "/api/reset":
            with get_db() as conn:
                conn.execute("DELETE FROM entries WHERE entry_date = ?", (entry_date,))
            self._json(HTTPStatus.OK, {"ok": True})
            return

        text = str(payload.get("text", "")).strip()
        if not text:
            self._json(HTTPStatus.BAD_REQUEST, {"error": "text is required"})
            return

        try:
            result = estimate_nutrition(text)
        except Exception as exc:
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
            return

        with get_db() as conn:
            cursor = conn.execute(
                "INSERT INTO entries(entry_date, input_text, result_json) VALUES (?, ?, ?)",
                (entry_date, text, json.dumps(result)),
            )
            entry_id = cursor.lastrowid

        self._json(HTTPStatus.CREATED, {"id": entry_id, "entry_date": entry_date, "input_text": text, "result": result})


if __name__ == "__main__":
    init_db()
    server = ThreadingHTTPServer(("0.0.0.0", 8000), Handler)
    print("Server running at http://localhost:8000")
    server.serve_forever()
