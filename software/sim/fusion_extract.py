"""Pull kinematics and body geometry out of the live Fusion assembly (READ-ONLY).

Runs a read-only script inside Fusion through the Fusion MCP server (http://127.0.0.1:27182/mcp).
The script cannot modify the design (the MCP enforces readOnly). It writes:
  software/sim/cad/fusion_dump.json   every body: occurrence path, volume, Fusion COM, low-quality mesh (cm)
                                      plus the as-built joints (origin, axis, limits, current value)
Usage:  python -B software/sim/fusion_extract.py
"""
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "cad", "fusion_dump.json")
URL = "http://127.0.0.1:27182/mcp"

FUSION_SCRIPT = r'''
import adsk.core, adsk.fusion, json, math
OUT = r"__OUT__"
def run(_c):
    app = adsk.core.Application.get()
    des = adsk.fusion.Design.cast(app.activeProduct)
    root = des.rootComponent
    bodies = []
    for occ in root.allOccurrences:
        for b in occ.bRepBodies:
            pp = b.physicalProperties
            com = pp.centerOfMass
            mc = b.meshManager.createMeshCalculator()
            mc.setQuality(adsk.fusion.TriangleMeshQualityOptions.LowQualityTriangleMesh)
            m = mc.calculate()
            bodies.append(dict(occ=occ.fullPathName, body=b.name, solid=b.isSolid,
                               volume=pp.volume, com=[com.x, com.y, com.z],
                               verts=[round(v, 4) for v in m.nodeCoordinatesAsDouble],
                               tris=list(m.nodeIndices)))
    joints = []
    for j in root.allAsBuiltJoints:
        mo = adsk.fusion.RevoluteJointMotion.cast(j.jointMotion)
        if mo is None:
            continue
        o = j.geometry.origin
        ax = mo.rotationAxisVector
        lim = mo.rotationLimits
        joints.append(dict(name=j.name, child=j.occurrenceOne.fullPathName, parent=j.occurrenceTwo.fullPathName,
                           origin_cm=[o.x, o.y, o.z], axis=[ax.x, ax.y, ax.z],
                           value_deg=math.degrees(mo.rotationValue),
                           min_deg=math.degrees(lim.minimumValue) if lim.isMinimumValueEnabled else None,
                           max_deg=math.degrees(lim.maximumValue) if lim.isMaximumValueEnabled else None))
    doc = dict(document=app.activeDocument.name, units="cm", bodies=bodies, joints=joints)
    with open(OUT, "w") as f:
        json.dump(doc, f)
    print("document", doc["document"], "bodies", len(bodies), "joints", len(joints))
'''


def _post(body, sid=None):
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if sid:
        h["MCP-Session-Id"] = sid
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers=h)
    with urllib.request.urlopen(req, timeout=900) as r:
        sid = r.headers.get("MCP-Session-Id") or sid
        txt = r.read().decode("utf-8", "replace")
    for line in txt.splitlines():
        if line.startswith("data:"):
            txt = line[5:].strip()
    return (json.loads(txt) if txt.strip() else None), sid


def run_readonly(script):
    _, sid = _post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "robopig-sim", "version": "1"}}})
    _post({"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
    r, _ = _post({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "fusion_mcp_execute",
        "arguments": {"featureType": "script", "object": {"script": script, "readOnly": True}}}}, sid)
    return r


if __name__ == "__main__":
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    r = run_readonly(FUSION_SCRIPT.replace("__OUT__", OUT))
    print(json.dumps(r)[:2000])
    if not os.path.exists(OUT):
        sys.exit("Fusion did not write the dump")
