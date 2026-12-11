"""Head calibration page for the closed pig: http://127.0.0.1:8796/

Needs the CONTROLLER on this laptop by USB (battery switch OFF) and the pig powered. Each "Move" sends a
tiny /head.txt over the radio (ota_push.py); the pig restarts (about 5 s) and holds that pulse.
Higher us = head turns LEFT (seen from above, pig facing forward), lower = RIGHT, 1500 = 90 deg.
"Save" sends 'range LEFT RIGHT CENTRE': the head rests at the centre and the touch shake stays inside.

    python head_dashboard.py [COM5]
"""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = sys.argv[1] if len(sys.argv) > 1 else "COM5"
HEAD = os.path.join(tempfile.gettempdir(), "head.txt")

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Pig head calibration</title>
<style>body{font:16px system-ui,sans-serif;max-width:640px;margin:30px auto;padding:0 16px;color:#222}
h1{font-size:22px}button{font:inherit;padding:8px 14px;margin:3px;border-radius:8px;border:1px solid #999;background:#f4f4f4;cursor:pointer}
button.pri{background:#d9534f;color:#fff;border-color:#b52b27}input[type=range]{width:100%}
.big{font-size:34px;font-weight:700}.row{margin:14px 0}.mute{color:#666;font-size:14px}
#log{white-space:pre-wrap;background:#f7f7f7;border:1px solid #ddd;border-radius:8px;padding:10px;font:13px monospace;min-height:60px}
table td{padding:4px 10px}</style></head><body>
<h1>Pig head calibration (over the radio)</h1>
<p class="mute">Controller on this laptop by USB (battery OFF), pig powered. Each move restarts the pig: wait about 5 s.
Higher = head turns <b>left</b>, lower = <b>right</b> (from above, pig facing forward). 1500 = 90&deg;.</p>
<div class="row"><span class="big" id="v">1500</span> &micro;s</div>
<input type="range" id="s" min="900" max="2300" step="10" value="1500">
<div class="row"><button onclick="nudge(50)">&#9664; left 50</button><button onclick="nudge(10)">left 10</button>
<button onclick="nudge(-10)">right 10</button><button onclick="nudge(-50)">right 50 &#9654;</button>
<button class="pri" onclick="move()">Move head here</button></div>
<div class="row"><button onclick="mark('left')">This is the LEFT end</button><button onclick="mark('right')">This is the RIGHT end</button>
<button onclick="mark('centre')">This is CENTRE (straight)</button></div>
<table><tr><td>Left end</td><td id="left">-</td></tr><tr><td>Right end</td><td id="right">-</td></tr><tr><td>Centre</td><td id="centre">-</td></tr></table>
<div class="row"><button class="pri" onclick="save()">Save to the pig</button></div>
<div id="log">Ready.</div>
<script>
const s=document.getElementById('s'),v=document.getElementById('v'),log=document.getElementById('log');
const marks=JSON.parse(localStorage.getItem('headmarks')||'{}');for(const k in marks)document.getElementById(k).textContent=marks[k];
s.oninput=()=>v.textContent=s.value;
function nudge(d){s.value=+s.value+d;v.textContent=s.value}
async function send(body){log.textContent='Sending '+body+' ...';try{const r=await fetch('/send',{method:'POST',body});log.textContent=await r.text()}catch(e){log.textContent='Failed: '+e}}
function move(){send('hold '+s.value)}
function mark(k){marks[k]=+s.value;localStorage.setItem('headmarks',JSON.stringify(marks));document.getElementById(k).textContent=s.value}
function save(){if(!(marks.left&&marks.right&&marks.centre)){log.textContent='Mark left, right and centre first.';return}send('range '+marks.left+' '+marks.right+' '+marks.centre)}
</script></body></html>"""


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE.encode())

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode().strip()
        w = body.split()
        ok = (len(w) == 2 and w[0] == "hold") or (len(w) == 4 and w[0] == "range")
        ok = ok and all(p.isdigit() and 800 <= int(p) <= 2400 for p in w[1:])
        if not ok:
            out = "Refused: " + body
        else:
            open(HEAD, "w").write(body + "\n")
            out = ""
            for attempt in range(3):
                r = subprocess.run([sys.executable, os.path.join(HERE, "ota_push.py"), PORT, HEAD],
                                   capture_output=True, text=True, timeout=60)
                out = (r.stdout + r.stderr).replace("\r", "\n")
                if "done in" in out:
                    break
            lines = [l.strip() for l in out.splitlines() if l.strip() and "packets" not in l]
            out = ("SENT: " if "done in" in out else "NOT SENT (pig not answering? power-cycle it): ") + body + "\n" + "\n".join(lines[-3:])
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(out.encode())

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("Head calibration page: http://127.0.0.1:8796/  (controller on", PORT + ")")
    http.server.ThreadingHTTPServer(("127.0.0.1", 8796), H).serve_forever()
