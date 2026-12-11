"""Build the Robo-Pig MuJoCo model from the Fusion extraction.

Input : cad/fusion_dump.json            (from fusion_extract.py, read-only from Fusion)
Output: pig.xml                          MuJoCo model (floor + free torso + 8 leg servos + head yaw)
        meshes/<link>.stl                link-frame meshes (metres)
        mass_ledger.json                 every body: link, mass rule, grams; per-link totals

Why masses are assigned here: in the DEC7 Fusion file every body uses the default "Steel" material
(4.6 kg in total), so Fusion's own masses are wrong. Each body keeps its Fusion geometry (volume,
centre, inertia shape) and gets a realistic mass from the rules below. Edit RULES / FIXED_GRAMS and
rebuild when parts are weighed.

Joint convention (same as the CAD as-built joints and the partner's leg_calibration.py):
  angle 0 = CAD neutral ("standing": knee ~20 mm behind the hip, hoof under the hip axis)
  positive = hoof swings BACKWARD (toward the tail), negative = FORWARD (toward the snout).
Usage: <venv python> -B software/sim/build_pig.py
"""
import json
import math
import os
import re

import numpy as np

try:
    import trimesh
except ImportError:  # the monitor venv has no trimesh; fall back to our own mass properties
    trimesh = None

HERE = os.path.dirname(os.path.abspath(__file__))
DUMP = os.path.join(HERE, "cad", "fusion_dump.json")
MESH_DIR = os.path.join(HERE, "meshes")
LEGS = ["FL", "FR", "RL", "RR"]

# ---------------------------------------------------------------- servo constants (MG996R @ 6.0 V)
MG996R_STALL_NM = 1.08   # 11 kg.cm at 6 V (datasheet); real servos rarely hold this continuously
MG996R_SPEED = 7.5       # rad/s no-load (0.14 s / 60 deg at 6 V)
SERVO_KP = 12.0          # N.m/rad: full stall torque at ~5 deg error (typical hobby-servo stiffness)
SERVO_DAMP = 0.06        # N.m.s/rad joint damping (gearbox + motor back-EMF, estimate)
SERVO_ARMATURE = 0.0015  # kg.m^2 reflected rotor inertia (estimate)
SERVO_FRICTION = 0.03    # N.m gearbox friction (estimate)
HEAD_STALL_NM = 0.18     # MS60 head servo, estimate
FOOT_FRICTION = 0.6      # PLA hoof on a table / hard floor, estimate

# ---------------------------------------------------------------- what is not in the walking build
EXCLUDE = [r"Battery", r"Pack liner", r"Pack strap", r"LB011", r"Charging_fuse", r"Carrier_M2x5",
           r"carrier_insert", r"DORHEA", r"ESP32_RF_shield", r"ESP32_header", r"ESP32_USB_C", r"DFPlayer",
           r"microSD", r"Speaker_8ohm", r"Logic converter clearance", r"cradle", r"settling frame",
           r"ARCHIVED", r"mated connector", r"service cover", r"Head ring keeper - fit study"]

# grams for bought parts whose CAD body is only an envelope (mass spread over the envelope volume)
FIXED_GRAMS = [
    (r"MG996R nominal envelope", 55.0, "MG996R datasheet 55 g"),
    (r"MS60 head servo", 13.0, "head servo, estimate (not weighed)"),
    (r"UBEC25 servo regulator", 35.0, "8 A UBEC + 5 V UBEC, estimate"),
    (r"NKK_JWMW12RAA", 8.0, "switch, estimate"),
    (r"Distribution_fuse", 5.0, "fuse holder, estimate"),
    (r"CMS2850", 6.0, "speaker, estimate"),
    (r"PCA9685_PCB", 5.0, "PCA9685 board"),
    (r"PCA9685_servo_headers", 3.0, "headers"),
    (r"PCA9685_terminal", 1.5, "terminal"),
    (r"PCA9685_capacitor", 1.0, "capacitor"),
    (r"Pig YD Board outline", 6.0, "ESP32-S3 board"),
    (r"Pig YD USB", 1.0, "USB-C receptacle"),
    (r"Pig YD antenna", 0.5, "antenna"),
    (r"Pig YD header_tail", 1.5, "pin header"),
]
# density rules, g/cm^3, first match wins (applied to occurrence path + body name)
RULES = [
    (r"screw|nut|washer|insert|M2x|M3x|M2\.5|CNC Kitchen|ruthex|RX[-_]M|Axle|axle|Bearing|SPACER_NOMINAL|solder_tag|Switch_terminal", 7.9, "steel/brass hardware"),
    (r"_Horn|HEAD_YAW horn", 2.7, "aluminium disc horn"),
    (r"conductive PLA electrode", 1.15, "conductive PLA"),
    (r"audio|converter|BOARD|HEADER", 1.9, "small PCB / module"),
    (r".", 1.24, "printed PLA (solid-ish: slicer grams in PRINT_ORDER.csv exceed solid volume)"),
]
WIRING_ALLOWANCE_G = 60.0  # servo leads, power wiring, tether pigtail inside the body (estimate)


def link_of(path, body):
    for L in LEGS:
        if f"{L}_leg" in path:
            leaf = path.split("+")[-1]
            if re.search(r"Upper_Link|Hip_Horn|Knee_Cheek|Knee_MG996R|Knee_Axle|Knee_Bearing", leaf):
                return f"{L}_upper"
            if re.search(r"Lower_Hoof_Link|Knee_Horn", leaf):
                return f"{L}_lower"
            return "torso"
    if re.search(r"Head yaw carrier|Minipig face|HEAD_YAW horn", path):
        return "head"
    return "torso"


def mass_rule(path, body):
    key = path + " / " + body
    for pat, g, why in FIXED_GRAMS:
        if re.search(pat, key):
            return "fixed", g, why
    for pat, rho, why in RULES:
        if re.search(pat, key):
            return "density", rho, why
    raise AssertionError


def mesh_props(V, F):
    """Volume, centroid and inertia (about the origin, unit density) of a closed triangle mesh."""
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    d = np.einsum("ij,ij->i", a, np.cross(b, c))  # 6 * signed tetra volume
    vol = d.sum() / 6.0
    if abs(vol) < 1e-15:
        return 0.0, None, None
    cen = ((a + b + c) * d[:, None]).sum(0) / (24.0 * vol)
    # second moments  C = integral of x x^T dV  (Tonon 2004 closed form for tetrahedra from origin)
    C = np.zeros((3, 3))
    for i in range(3):
        for j in range(3):
            C[i, j] = (d * (2 * (a[:, i] * a[:, j] + b[:, i] * b[:, j] + c[:, i] * c[:, j])
                            + a[:, i] * b[:, j] + a[:, j] * b[:, i] + a[:, i] * c[:, j] + a[:, j] * c[:, i]
                            + b[:, i] * c[:, j] + b[:, j] * c[:, i])).sum() / 120.0
    if vol < 0:
        vol, C = -vol, -C
    I = np.trace(C) * np.eye(3) - C  # inertia about origin, unit density
    return vol, cen, I


def write_stl(path, V, F):
    tri = V[F].astype("<f4")
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(F), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, tri
    with open(path, "wb") as f:
        f.write(b"robo-pig sim link mesh".ljust(80, b" "))
        f.write(np.uint32(len(F)).tobytes())
        f.write(rec.tobytes())


def main():
    dump = json.load(open(DUMP))
    joints = {j["name"]: j for j in dump["joints"]}
    links = {}  # name -> dict(m, msum (first moment), I about world origin, V list, F list)
    ledger = []
    for b in dump["bodies"]:
        path, name = b["occ"], b["body"]
        if any(re.search(p, path + " / " + name) for p in EXCLUDE):
            continue
        if b["volume"] <= 1e-6:
            continue
        V = np.array(b["verts"], float).reshape(-1, 3) / 100.0  # cm -> m
        F = np.array(b["tris"], int).reshape(-1, 3)
        link = link_of(path, name)
        kind, val, why = mass_rule(path, name)
        grams = val if kind == "fixed" else val * b["volume"]
        m = grams / 1000.0
        vol, cen, I0 = mesh_props(V, F)
        fus_vol = b["volume"] * 1e-6
        com_f = np.array(b["com"]) / 100.0
        if vol > 0 and abs(vol - fus_vol) / fus_vol < 0.2:
            I_o = I0 * (m / vol)  # about world origin
            com = cen
            src = "mesh"
        else:  # badly tessellated body: point mass at Fusion centre + its bounding box
            ext = V.max(0) - V.min(0)
            Ic = m / 12.0 * np.diag([ext[1] ** 2 + ext[2] ** 2, ext[0] ** 2 + ext[2] ** 2, ext[0] ** 2 + ext[1] ** 2])
            com = com_f
            I_o = Ic + m * (np.dot(com, com) * np.eye(3) - np.outer(com, com))
            src = "bbox"
        L = links.setdefault(link, dict(m=0.0, mc=np.zeros(3), I=np.zeros((3, 3)), V=[], F=[], n=0))
        L["F"].append(F + L["n"]); L["V"].append(V); L["n"] += len(V)
        L["m"] += m; L["mc"] += m * com; L["I"] += I_o
        ledger.append(dict(link=link, occurrence=path.split("+")[-1], body=name, rule=why,
                           grams=round(grams, 2), cad_volume_cm3=round(b["volume"], 3), inertia_from=src))
    # wiring allowance: lumped at the electronics deck region of the torso (spread as a small box)
    torso = links["torso"]
    wpos = torso["mc"] / torso["m"]
    mw = WIRING_ALLOWANCE_G / 1000.0
    Iw = mw / 12 * 0.06 ** 2 * 2 * np.eye(3) + mw * (np.dot(wpos, wpos) * np.eye(3) - np.outer(wpos, wpos))
    torso["m"] += mw; torso["mc"] += mw * wpos; torso["I"] += Iw
    ledger.append(dict(link="torso", occurrence="(allowance)", body="wiring and leads", rule="estimate",
                       grams=WIRING_ALLOWANCE_G, cad_volume_cm3=None, inertia_from="box"))

    # link frames: torso = CAD origin, leg links = their joint origin, head = head joint origin
    origin = {"torso": np.zeros(3)}
    for L in LEGS:
        origin[f"{L}_upper"] = np.array(joints[f"{L} J1 hip"]["origin_cm"]) / 100.0
        origin[f"{L}_lower"] = np.array(joints[f"{L} J2 knee"]["origin_cm"]) / 100.0
    origin["head"] = np.array(joints["Head yaw - MS60"]["origin_cm"]) / 100.0

    os.makedirs(MESH_DIR, exist_ok=True)
    inertial = {}
    summary = {}
    chunks, hulls = {}, {}
    for name, L in links.items():
        m = L["m"]; c = L["mc"] / m
        Ic = L["I"] - m * (np.dot(c, c) * np.eye(3) - np.outer(c, c))  # about COM, world axes
        o = origin[name]
        inertial[name] = (m, c - o, Ic)
        V = np.vstack(L["V"]) - o; F = np.vstack(L["F"])
        chunks[name] = 0
        for k in range(0, len(F), 150000):  # MuJoCo reads at most 200k faces per STL
            write_stl(os.path.join(MESH_DIR, f"{name}_{chunks[name]}.stl"), V, F[k:k + 150000])
            chunks[name] += 1
        hulls[name] = hull_points(V)
        summary[name] = dict(grams=round(m * 1000, 1), com_link_mm=[round(x * 1000, 2) for x in (c - o)])
    # hoof sole point (lowest region of each lower link, link frame) and leg geometry for IK
    geom = {}
    for Lg in LEGS:
        V = np.vstack(links[f"{Lg}_lower"]["V"])
        zmin = V[:, 2].min()
        low = V[V[:, 2] < zmin + 0.002]
        sole = np.array([low[:, 0].mean(), low[:, 1].mean(), zmin])
        geom[Lg] = dict(hip=origin[f"{Lg}_upper"].tolist(), knee=origin[f"{Lg}_lower"].tolist(),
                        sole_world_at_zero=sole.tolist(), sole_in_lower=(sole - origin[f"{Lg}_lower"]).tolist())

    total = sum(L["m"] for L in links.values())
    com_all = sum(L["mc"] for L in links.values()) / total
    json.dump(dict(source_document=dump["document"], total_grams=round(total * 1000, 1),
                   com_world_mm=[round(x * 1000, 1) for x in com_all], links=summary, legs=geom,
                   joints={k: {kk: v[kk] for kk in ("origin_cm", "axis", "min_deg", "max_deg")} for k, v in joints.items()},
                   bodies=ledger), open(os.path.join(HERE, "mass_ledger.json"), "w"), indent=1)

    write_xml(inertial, origin, joints, geom, chunks, hulls)
    print(f"total {total*1000:.0f} g, COM (mm) {np.round(com_all*1000,1)}")
    for k, v in summary.items():
        print(f"  {k:9s} {v['grams']:7.1f} g  com {v['com_link_mm']}")


def fmt(v):
    return " ".join(f"{x:.6g}" for x in v)


def inertial_xml(m, c, I):
    return (f'<inertial pos="{fmt(c)}" mass="{m:.6g}" '
            f'fullinertia="{I[0,0]:.6g} {I[1,1]:.6g} {I[2,2]:.6g} {I[0,1]:.6g} {I[0,2]:.6g} {I[1,2]:.6g}"/>')


def hull_points(V, voxel=0.002):
    """Thin a link's vertices to one per 2 mm voxel; MuJoCo builds the convex hull for collisions."""
    key = np.floor(V / voxel).astype(np.int64)
    _, idx = np.unique(key, axis=0, return_index=True)
    return V[np.sort(idx)]


def vis(name, chunks):
    return "\n".join(f'<geom class="visual" mesh="{name}_{k}"/>' for k in range(chunks[name]))


def write_xml(inertial, origin, joints, geom, chunks, hulls):
    sole_z = min(g["sole_world_at_zero"][2] for g in geom.values())
    z0 = -sole_z + 0.002  # start with the hooves 2 mm above the floor
    legs_xml = []
    for L in LEGS:
        hip, knee = joints[f"{L} J1 hip"], joints[f"{L} J2 knee"]
        up, lo = origin[f"{L}_upper"], origin[f"{L}_lower"]
        s = geom[L]["sole_in_lower"]
        legs_xml.append(f"""
      <body name="{L}_upper" pos="{fmt(up)}">
        {inertial_xml(*inertial[f'{L}_upper'])}
        <joint name="{L}_hip" class="servo" axis="{fmt(hip['axis'])}" range="{hip['min_deg']:.3g} {hip['max_deg']:.3g}"/>
        {vis(f"{L}_upper", chunks)}
        <geom class="collide" mesh="{L}_upper_hull"/>
        <body name="{L}_lower" pos="{fmt(lo - up)}">
          {inertial_xml(*inertial[f'{L}_lower'])}
          <joint name="{L}_knee" class="servo" axis="{fmt(knee['axis'])}" range="{knee['min_deg']:.3g} {knee['max_deg']:.3g}"/>
          {vis(f"{L}_lower", chunks)}
          <geom class="collide" mesh="{L}_lower_hull" friction="{FOOT_FRICTION} 0.005 0.0001"/>
          <site name="{L}_sole" pos="{fmt(s)}" size="0.003" rgba="1 0 0 1"/>
        </body>
      </body>""")
    head = joints["Head yaw - MS60"]
    acts = "\n".join(f'    <position name="{L}_{j}" joint="{L}_{j}" class="servo"/>' for L in LEGS for j in ("hip", "knee"))
    meshes = "\n".join(f'    <mesh name="{n}_{k}" file="meshes/{n}_{k}.stl"/>' for n in chunks for k in range(chunks[n]))
    meshes += "\n" + "\n".join(f'    <mesh name="{n}_hull" vertex="{fmt(hulls[n].ravel())}"/>' for n in hulls if n != "head")
    xml = f"""<mujoco model="robo_pig">
  <!-- Generated by build_pig.py from the Fusion document; do not edit by hand. -->
  <compiler angle="degree" meshdir="."/>
  <option timestep="0.001" integrator="implicitfast" cone="elliptic" impratio="10"/>
  <size memory="64M"/>
  <visual><global offwidth="1280" offheight="960"/><quality shadowsize="4096"/></visual>
  <default>
    <default class="servo">
      <joint damping="{SERVO_DAMP}" armature="{SERVO_ARMATURE}" frictionloss="{SERVO_FRICTION}" limited="true"/>
      <position kp="{SERVO_KP}" forcerange="-{MG996R_STALL_NM} {MG996R_STALL_NM}" forcelimited="true" inheritrange="1"/>
    </default>
    <default class="visual"><geom type="mesh" contype="0" conaffinity="0" group="1" rgba="0.95 0.72 0.76 1" mass="0"/></default>
    <default class="collide"><geom type="mesh" contype="1" conaffinity="0" group="3" mass="0" friction="0.5 0.005 0.0001" solref="0.004 1"/></default>
  </default>
  <asset>
{meshes}
    <texture name="grid" type="2d" builtin="checker" rgb1="0.82 0.84 0.86" rgb2="0.74 0.76 0.78" width="512" height="512"/>
    <material name="grid" texture="grid" texrepeat="20 20" reflectance="0.05"/>
  </asset>
  <worldbody>
    <light pos="0.3 -0.5 1.2" dir="-0.3 0.5 -1" diffuse="0.8 0.8 0.8"/>
    <geom name="floor" type="plane" size="2 2 0.05" material="grid" contype="0" conaffinity="1" friction="{FOOT_FRICTION} 0.005 0.0001"/>
    <body name="torso" pos="0 0 {z0:.4f}">
      <freejoint name="root"/>
      {inertial_xml(*inertial['torso'])}
      {vis("torso", chunks)}
      <geom class="collide" mesh="torso_hull"/>
      <site name="imu" pos="0 0 0.03" size="0.004"/>
      <body name="head" pos="{fmt(origin['head'])}">
        {inertial_xml(*inertial['head'])}
        <joint name="head_yaw" axis="{fmt(head['axis'])}" range="{head['min_deg']:.3g} {head['max_deg']:.3g}" damping="0.02" armature="0.0005" limited="true"/>
        {vis("head", chunks)}
      </body>{''.join(legs_xml)}
    </body>
  </worldbody>
  <actuator>
{acts}
    <position name="head_yaw" joint="head_yaw" kp="3" inheritrange="1" forcerange="-{HEAD_STALL_NM} {HEAD_STALL_NM}" forcelimited="true"/>
  </actuator>
  <sensor>
    <framequat name="torso_quat" objtype="body" objname="torso"/>
    <framepos name="torso_pos" objtype="body" objname="torso"/>
  </sensor>
</mujoco>
"""
    open(os.path.join(HERE, "pig.xml"), "w").write(xml)


if __name__ == "__main__":
    main()
