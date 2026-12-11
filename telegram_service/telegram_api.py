import sys, urllib.request, urllib.error, urllib.parse, json
sys.path.insert(0,"/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import url_with_surrogate_path_segment
CONNECTORS={"getMe":"custom.telegram-getme","getUpdates":"custom.telegram-updates","sendMessage":"custom.telegram-send"}
def call(method, body=None):
    url=urllib.parse.unquote(url_with_surrogate_path_segment(
        f"https://api.telegram.org/{{}}/{method}",CONNECTORS[method],allowed_hosts=["api.telegram.org"]))
    data=json.dumps(body).encode() if body is not None else None
    req=urllib.request.Request(url,data=data,method="POST" if data else "GET",
        headers={"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=70) as r: return r.status,json.load(r)
    except urllib.error.HTTPError as e:
        return e.code,{"ok":False,"error":e.read().decode(errors="replace")[:500]}
