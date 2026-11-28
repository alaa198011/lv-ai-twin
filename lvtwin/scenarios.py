"""Scenario generation. One (case, seed) gives one fixed scenario: demand of every node every step,
event loads, source voltage, ambient temperature, plant events (faults, protection) and, for Part 2,
the measurement / communication / switching disturbance specification.

Random streams are separate (np.random.default_rng([seed, stream])), so adding Part 2 disturbances
never changes the Part 1 values of the same seed (roadmap §10.5)."""
from pathlib import Path

import numpy as np
import yaml
from scipy.signal import lfilter

ROOT = Path(__file__).resolve().parent.parent
S_DEMAND, S_EVENTS, S_MEAS, S_COMM, S_SWITCH, S_INJECT = range(6)


def load_yaml(path):
    with open(path) as fh:
        return yaml.safe_load(fh)


def load_config(root=ROOT):
    return (load_yaml(Path(root) / "config" / "feeder.yaml"), load_yaml(Path(root) / "config" / "cases.yaml"),
            load_yaml(Path(root) / "config" / "study.yaml"))


def build_nodes(cfg):
    nodes, k = [], 0
    for ph in range(3):
        for cls in cfg["nodes_per_phase"]:
            k += 1
            c = cfg["node_classes"][cls]
            nodes.append({"id": f"N{k:02d}", "cls": cls, "kw": c["kw"], "priority": c["priority"],
                          "supply": c["supply"], "load_type": c["load_type"], "home_phase": ph,
                          "bus": f"b{(k - 1) % 3 + 1}", "min_on_s": c["min_on_s"], "min_off_s": c["min_off_s"]})
    return nodes


def _u(rng, r):
    return float(rng.uniform(r[0], r[1]))


def _interp_shape(shape, hours):
    pts = np.array(shape, float)
    return np.interp(np.mod(hours, 24), pts[:, 0], pts[:, 1])


def generate(cases_cfg, cfg, case, seed, dt_s=1, duration_h=24):
    """Returns a dict describing the scenario (arrays are per step)."""
    spec = dict(cases_cfg["cases"][case])
    nodes = build_nodes(cfg)
    rng_ev = np.random.default_rng([seed, S_EVENTS])
    base_case = case
    if "base" in spec:                       # Part 2 cases 12-15 reuse a case 4 or 5 load pattern
        base_case = int(rng_ev.choice(spec["base"]))
        part2 = {k: v for k, v in spec.items() if k not in ("name", "group", "base")}
        spec = dict(cases_cfg["cases"][base_case], **part2, name=spec["name"], group=spec["group"])
    n = int(duration_h * 3600 / dt_s)
    t = np.arange(n) * dt_s
    hours = t / 3600
    if "seasons" in spec:
        season = str(rng_ev.choice(sorted(spec["seasons"])))
        spec = dict(spec, **spec["seasons"][season])
    else:
        season = "-"
    peaks = np.array([_u(rng_ev, r) for r in spec["peak"]])
    perm = rng_ev.permutation(3) if spec.get("permute_phases") else np.arange(3)
    peaks = peaks[np.argsort(perm)] if spec.get("permute_phases") else peaks   # peaks[phase]
    amb_mean, amb_swing = _u(rng_ev, spec["ambient"][0]), _u(rng_ev, spec["ambient"][1])
    ambient = amb_mean + amb_swing * np.sin(2 * np.pi * (hours - 9) / 24)   # max at 15:00
    ramp = np.ones(n)
    if "ramp" in spec:
        r = spec["ramp"]
        s0, up, hold, down, ex = (_u(rng_ev, r[k]) for k in ("start", "up", "hold", "down", "extra"))
        ramp = 1 + ex * np.interp(hours, [0, s0, s0 + up, s0 + up + hold, s0 + up + hold + down, 1e9], [0, 0, 1, 1, 0, 0])
    pulse = np.zeros((n, 3))
    for p in spec.get("pulses", []):
        s0, du, ad = _u(rng_ev, p["start"]), _u(rng_ev, p["dur"]), _u(rng_ev, p["add"])
        on = (hours >= s0) & (hours < s0 + du)
        for ph in p["phases"]:
            pulse[on, ph] += ad
    if "repeat_pulses" in spec:
        r = spec["repeat_pulses"]
        k = int(rng_ev.integers(r["n"][0], r["n"][1] + 1))
        s0, per = _u(rng_ev, r["start"]), _u(rng_ev, r["period_min"]) / 60
        w = np.array([_u(rng_ev, r["phase_weight"]) for _ in range(3)])
        w[int(rng_ev.integers(3))] = 1.0
        for i in range(k):
            du, ad = _u(rng_ev, r["dur_min"]) / 60, _u(rng_ev, r["add"])
            on = (hours >= s0 + i * per) & (hours < s0 + i * per + du)
            pulse[on] += ad * w
    evt = np.zeros((n, 3))
    plant_events = []
    if "step_load" in spec:
        r = spec["step_load"]
        kw, s0, du = _u(rng_ev, r["kw"]), _u(rng_ev, r["start"]), _u(rng_ev, r["dur"])
        ph = int(rng_ev.integers(3))
        evt[(hours >= s0) & (hours < s0 + du), ph] = kw
        plant_events.append({"t_s": s0 * 3600, "type": "large_load_on", "phase": ph, "kw": kw})
        plant_events.append({"t_s": (s0 + du) * 3600, "type": "large_load_off", "phase": ph, "kw": kw})
    src = np.ones(n)
    for v in spec.get("voltage", []):
        s0, du, pu = _u(rng_ev, v["start"]), _u(rng_ev, v["dur"]), _u(rng_ev, v["pu"])
        src[(hours >= s0) & (hours < s0 + du)] = pu
        plant_events.append({"t_s": s0 * 3600, "type": "source_voltage", "pu": pu, "dur_s": du * 3600})
    faults = []
    for f in spec.get("faults", []):
        at = _u(rng_ev, f["at"])
        rep = _u(rng_ev, f["repair_min"]) * 60
        fd = {"t_s": int(at * 3600 / dt_s) * dt_s, "kind": f["kind"], "repair_s": rep}
        if f["kind"] == "pn":
            fd.update(bus=f["bus"], phases=[int(rng_ev.integers(3))], r_ohm=f["r_ohm"])
        elif f["kind"] == "pp":
            ph = sorted(rng_ev.choice(3, 2, replace=False).tolist())
            fd.update(bus=f["bus"], phases=ph, r_ohm=f["r_ohm"])
        faults.append(fd)

    # ---- per-node demand (stream S_DEMAND)
    shape = cases_cfg["daily_shape"]
    dv = cases_cfg["node_diversity"]
    rng = np.random.default_rng([seed, S_DEMAND])
    scale = np.exp(rng.normal(0, dv["scale_sigma"], len(nodes)))
    shift_h = rng.normal(0, dv["shift_sigma_min"], len(nodes)) / 60
    a = np.exp(-dt_s / dv["noise_tau_s"])
    sig = dv["noise_pct"] / 100
    e = rng.standard_normal((n, len(nodes))) * sig * np.sqrt(1 - a * a)
    e[0] = rng.standard_normal(len(nodes)) * sig
    z = lfilter([1.0], [1.0, -a], e, axis=0)
    demand = np.empty((n, len(nodes)), dtype=np.float64)
    for j, nd in enumerate(nodes):
        p = nd["home_phase"]
        m = peaks[p] * _interp_shape(shape, hours - shift_h[j]) * ramp + pulse[:, p]
        demand[:, j] = nd["kw"] * scale[j] * m * np.clip(1 + z[:, j], 0.4, 1.6)
    # rescale so that the phase total matches the intended multiplier (node scale only redistributes)
    for p in range(3):
        idx = [j for j, nd in enumerate(nodes) if nd["home_phase"] == p]
        demand[:, idx] *= sum(nodes[j]["kw"] for j in idx) / sum(nodes[j]["kw"] * scale[j] for j in idx)

    scn = {"case": case, "base_case": base_case, "seed": seed, "name": spec["name"], "group": spec["group"],
           "season": season, "dt_s": dt_s, "duration_h": duration_h, "t": t, "demand": demand, "evt_kw": evt,
           "src_pu": src, "ambient": ambient, "peaks": peaks.tolist(), "faults": faults,
           "plant_events": plant_events, "nodes": nodes,
           "id": f"c{case:02d}_s{seed}"}
    scn["p2"] = part2_spec(cases_cfg, spec, seed, n, dt_s, nodes, case)
    return scn


def part2_spec(cases_cfg, spec, seed, n, dt_s, nodes, case):
    """Measurement, communication, switching and injection settings for Part 2 runs (separate streams)."""
    d = dict(cases_cfg["p2_defaults"])
    rm = np.random.default_rng([seed, S_MEAS])
    rc = np.random.default_rng([seed, S_COMM])
    out = {"defaults": d,
           "ct_bias": rm.normal(0, d["ct_bias_pct"] / 100, 3).tolist(),
           "meas_rng_seed": [seed, S_MEAS, 1], "comm_rng_seed": [seed, S_COMM, 1],
           "switch_rng_seed": [seed, S_SWITCH], "inject_rng_seed": [seed, S_INJECT]}
    peak_window = (17.5 * 3600, 21.5 * 3600)
    if "meas_faults" in spec:
        mf = spec["meas_faults"]
        s0 = rm.uniform(*peak_window)
        out["ct_dropout"] = {"phase": int(rm.integers(3)), "t0": s0, "t1": s0 + 60 * rm.uniform(*mf["ct_dropout"]["dur_min"])}
        s1 = rm.uniform(17.0 * 3600, 19.0 * 3600)
        out["ct_wrong"] = {"phase": None, "scale": rm.uniform(*mf["ct_wrong"]["scale"]),
                           "t0": s1, "t1": s1 + 60 * rm.uniform(*mf["ct_wrong"]["dur_min"])}   # phase set at run time = heaviest
        k = int(rm.integers(mf["stuck_meters"][0], mf["stuck_meters"][1] + 1))
        out["stuck_meters"] = {"nodes": rm.choice(len(nodes), k, replace=False).tolist(), "t0": rm.uniform(16 * 3600, 18 * 3600)}
    if "comm" in spec:
        c = spec["comm"]
        s0 = rc.uniform(18.0 * 3600, 20.0 * 3600)
        out["broker_outage"] = {"t0": s0, "t1": s0 + 60 * rc.uniform(*c["outage_min"])}
        out["defaults"] = dict(d, delay_mean_s=c["delay_mean_s"], loss=c["loss"])
        k = int(rc.integers(c["restarts"][0], c["restarts"][1] + 1))
        out["restarts"] = [{"node": int(rc.integers(len(nodes))), "t": float(rc.uniform(12 * 3600, 23 * 3600)), "down_s": 60}
                           for _ in range(k)]
    if "switch_fail" in spec:
        out["switch_fail"] = spec["switch_fail"]
    if "inject" in spec:
        out["inject_every_s"] = spec["inject"]["every_min"] * 60
    return out
