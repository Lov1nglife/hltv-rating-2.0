#!/usr/bin/env python3
"""
Standalone Reference Calculator for Reverse-Engineered HLTV Rating 2.0 (v9).

Implements the exact Side-First 5-Factor Power-Law Rating 2.0 formula calibrated
on 430,375 HLTV equations (8,819 clean CS:GO maps + 70 disjoint S0 anchors),
with zero external dependencies (Python 3.9+ standard library only).
"""

from __future__ import annotations

import argparse
from decimal import Decimal, ROUND_HALF_EVEN
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union


DEFAULT_FORMULA_PATH = Path(__file__).resolve().parent / "formula" / "rating2_exact_formula_v9.json"


def load_formula(path: Optional[Union[str, Path]] = None) -> Dict[str, Any]:
    """Load the locked v9 HLTV Rating 2.0 formula parameters and lookup tables."""
    target = Path(path) if path is not None else DEFAULT_FORMULA_PATH
    with target.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if "locked_formula_v9" not in data:
        raise KeyError(f"Missing 'locked_formula_v9' key in {target}")
    return data["locked_formula_v9"]


def _normalize_side(side: str) -> str:
    s = str(side).strip().upper()
    if s in ("CT", "COUNTER_TERRORIST", "COUNTERTERRORIST"):
        return "CT"
    if s in ("T", "TERRORIST"):
        return "T"
    raise ValueError(f"Invalid side {side!r}; expected 'CT' or 'T'.")


def round_half_even(value: float, digits: int = 2) -> float:
    """
    Round an IEEE-754 float64 value using exact half-to-even (banker's rounding),
    matching HLTV's verified bin64_HE core Rating / Impact rounding behavior.
    """
    q = Decimal("1") if digits <= 0 else Decimal("1." + "0" * digits)
    return float(Decimal.from_float(float(value)).quantize(q, rounding=ROUND_HALF_EVEN))


def score_survival_round(
    side: str,
    survived: Union[bool, int],
    traded: Union[bool, int, float],
    is_opd: Union[bool, int],
) -> float:
    """
    Compute per-round survival credit on the [0, 1]-like Survival sub-scale:
      - CT: 1.0 * S + 0.3 * Traded - 0.3 * OpD
      - T : 1.0 * S + 0.4 * Traded - 0.2 * OpD
    """
    sd = _normalize_side(side)
    s_v = 1.0 if bool(survived) else 0.0
    t_v = float(traded)
    opd_v = 1.0 if bool(is_opd) else 0.0
    if sd == "CT":
        return s_v + 0.3 * t_v - 0.3 * opd_v
    return s_v + 0.4 * t_v - 0.2 * opd_v


def score_kill_weight(
    side: str,
    atk_dmg_to_vic: float,
    vic_dmg_to_atk: float,
    is_opk: Union[bool, int] = False,
) -> float:
    """
    Compute single-kill weight for Kill Efficiency (ke):
      - CT: 1.0 + 0.3 * (vic_dmg_to_atk == 0) - 0.4 * (atk_dmg_to_vic < 60) + 0.2 * is_opk
      - T : 1.0 + 0.2 * (vic_dmg_to_atk == 0) - 0.4 * (atk_dmg_to_vic < 60) + 0.3 * is_opk
    """
    sd = _normalize_side(side)
    no_ret = 1.0 if float(vic_dmg_to_atk) <= 0.0 else 0.0
    low_dmg = 1.0 if float(atk_dmg_to_vic) < 60.0 else 0.0
    opk = 1.0 if bool(is_opk) else 0.0
    if sd == "CT":
        return 1.0 + 0.3 * no_ret - 0.4 * low_dmg + 0.2 * opk
    return 1.0 + 0.2 * no_ret - 0.4 * low_dmg + 0.3 * opk


def score_round_impact_01(
    side: str,
    kills: int,
    damage_assists: int,
    survived: Union[bool, int],
    is_opk: Union[bool, int] = False,
    clutch_x: int = 0,
    formula: Optional[Dict[str, Any]] = None,
) -> float:
    """
    Compute unscaled per-round Impact score (before dividing by rounds and applying a_I * i01^p_I):
      impact_01_pts = table[side][(K, DA, S)] + opk_pts * is_opk + 0.4 * clutch_x
    """
    sd = _normalize_side(side)
    fm = formula if formula is not None else load_formula()
    imp_cfg = fm["impact_01_table_v9"][sd]
    tbl = imp_cfg["round_state_01_table"]

    k_i = int(kills)
    da_i = int(damage_assists)
    s_i = 1 if bool(survived) else 0
    if not (0 <= k_i <= 5) or da_i < 0:
        raise ValueError(f"Invalid round combat state: kills={k_i}, damage_assists={da_i}")
    # A player cannot damage-assist on the same enemy they killed; cap effective DA cleanly.
    da_capped = min(da_i, 5 - k_i) if k_i < 5 else 0
    key = f"{k_i}K_{da_capped}DA_S{s_i}"

    if key in tbl:
        base_pts = float(tbl[key])
    elif sd == "T" and key == "0K_5DA_S0":
        # Sole unobserved (K, DA, S) state across 14,155 CS:GO/CS2 maps; mirrors CT_(0,5,0)=0.8 & T_(0,5,1)=0.8.
        base_pts = 0.8
    else:
        raise KeyError(f"Unrecognized Impact_01 state key {key!r} for side={sd}")

    opk_pts = float(imp_cfg["opk_pts"]) if bool(is_opk) else 0.0
    clutch_pts = float(imp_cfg["clutch_pts_per_enemy"]) * max(0, int(clutch_x))
    return base_pts + opk_pts + clutch_pts


def eval_side_rates(
    side: str,
    adr: float,
    kast: float,
    sv: float,
    ke: float,
    i01: float,
    formula: Optional[Dict[str, Any]] = None,
) -> Dict[str, float]:
    """
    Evaluate side-level Rating 2.0 (v9) and Impact Rating from exact unrounded per-round rates:
      - adr : total_damage / n_rounds
      - kast: kast_rounds / n_rounds in [0, 1]
      - sv  : sum(score_survival_round) / n_rounds
      - ke  : sum(score_kill_weight) / n_rounds
      - i01 : sum(score_round_impact_01) / n_rounds

    All 5 sub-ratings and the final Rating use full unrounded IEEE-754 float64 arithmetic.
    """
    sd = _normalize_side(side)
    fm = formula if formula is not None else load_formula()
    c = fm["constants_by_side"][sd]

    adr_p = max(0.0, float(adr))
    ka_p = max(0.0, min(1.0, float(kast)))
    sv_p = max(0.0, float(sv))
    ke_p = max(0.0, float(ke))
    i01_p = max(0.0, float(i01))

    r_d = 5.0 * float(c["a_D"]) * (adr_p ** float(c["p_D"])) if adr_p > 0.0 else 0.0
    r_ka = 5.0 * float(c["a_KA"]) * (ka_p ** float(c["p_KA"])) if ka_p > 0.0 else 0.0
    r_s = 5.0 * float(c["a_S"]) * (sv_p ** float(c["p_S"])) if sv_p > 0.0 else 0.0
    r_k = 5.0 * float(c["a_K"]) * (ke_p ** float(c["p_K"])) if ke_p > 0.0 else 0.0
    r_i = float(c["a_I"]) * (i01_p ** float(c["p_I"])) if i01_p > 0.0 else 0.0
    rating = 0.2 * (r_d + r_ka + r_s + r_k + r_i)

    return {
        "side": sd,
        "ADR": adr_p,
        "KAST": ka_p,
        "sv": sv_p,
        "ke": ke_p,
        "i01": i01_p,
        "rD": float(r_d),
        "rKA": float(r_ka),
        "rS": float(r_s),
        "rK": float(r_k),
        "Impact": float(r_i),
        "Impact_2dp": round_half_even(r_i, 2),
        "Rating": float(rating),
        "Rating_2dp": round_half_even(rating, 2),
    }


def eval_both_sides(
    ct_rounds: int,
    ct_result: Mapping[str, Any],
    t_rounds: int,
    t_result: Mapping[str, Any],
) -> Dict[str, Any]:
    """
    Combine unrounded CT and T Rating 2.0 values via exact round-count weighting:
      R_BOTH = (n_CT * R_CT + n_T * R_T) / (n_CT + n_T)
    """
    n_ct = int(ct_rounds)
    n_t = int(t_rounds)
    tot = n_ct + n_t
    if tot <= 0:
        raise ValueError("Total rounds (ct_rounds + t_rounds) must be positive.")

    def _wavg(key: str) -> float:
        vc = float(ct_result[key]) if n_ct > 0 else 0.0
        vt = float(t_result[key]) if n_t > 0 else 0.0
        return (n_ct * vc + n_t * vt) / float(tot)

    r_both = _wavg("Rating")
    imp_both = _wavg("Impact")
    return {
        "n_rounds": tot,
        "n_CT": n_ct,
        "n_T": n_t,
        "ADR": _wavg("ADR"),
        "KAST": _wavg("KAST"),
        "sv": _wavg("sv"),
        "ke": _wavg("ke"),
        "i01": _wavg("i01"),
        "Impact": imp_both,
        "Impact_2dp": round_half_even(imp_both, 2),
        "Rating": r_both,
        "Rating_2dp": round_half_even(r_both, 2),
    }


def eval_from_round_events(
    rounds_by_side: Mapping[str, Sequence[Mapping[str, Any]]],
    formula: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Aggregate round-level combat event dicts per side and compute CT, T, and BOTH Rating 2.0.

    Each round dict supports:
      - dmg (float): damage dealt in the round
      - kast (bool|int): 1 if K/A/S/T occurred in the round
      - survived (bool|int): 1 if survived round
      - traded (bool|int): 1 if death was traded within 5s
      - is_opd (bool|int): 1 if player suffered the opening death of the round
      - kills_list (list[tuple[float, float, bool]]): (atk_dmg_to_vic, vic_dmg_to_atk, is_opk)
      - damage_assists (int): count of damaged opponents not killed by player (DA >= 41 in CS:GO)
      - is_opk (bool|int): 1 if player scored the opening kill of the round
      - clutch_x (int): X for a valid 1vsX clutch win, else 0
    """
    fm = formula if formula is not None else load_formula()
    side_results: Dict[str, Dict[str, float]] = {}
    side_counts: Dict[str, int] = {"CT": 0, "T": 0}

    for raw_side, rlist in rounds_by_side.items():
        sd = _normalize_side(raw_side)
        n_r = len(rlist)
        side_counts[sd] = n_r
        if n_r == 0:
            continue
        tot_dmg = 0.0
        tot_kast = 0.0
        tot_sv = 0.0
        tot_ke = 0.0
        tot_i01 = 0.0

        for rd in rlist:
            kills_list = rd.get("kills_list", ())
            n_kills = len(kills_list)
            survived = bool(rd.get("survived", False))
            traded = bool(rd.get("traded", False))
            is_opd = bool(rd.get("is_opd", False))
            is_opk = bool(rd.get("is_opk", False))
            da = int(rd.get("damage_assists", 0))
            clutch_x = int(rd.get("clutch_x", 0))

            tot_dmg += float(rd.get("dmg", 0.0))
            tot_kast += 1.0 if bool(rd.get("kast", False)) else 0.0
            tot_sv += score_survival_round(sd, survived=survived, traded=traded, is_opd=is_opd)
            tot_ke += sum(
                score_kill_weight(sd, atk_dmg, vic_dmg, is_opk=k_opk)
                for (atk_dmg, vic_dmg, k_opk) in kills_list
            )
            tot_i01 += score_round_impact_01(
                sd,
                kills=n_kills,
                damage_assists=da,
                survived=survived,
                is_opk=is_opk,
                clutch_x=clutch_x,
                formula=fm,
            )

        side_results[sd] = eval_side_rates(
            sd,
            adr=tot_dmg / n_r,
            kast=tot_kast / n_r,
            sv=tot_sv / n_r,
            ke=tot_ke / n_r,
            i01=tot_i01 / n_r,
            formula=fm,
        )

    out: Dict[str, Any] = dict(side_results)
    if side_counts["CT"] > 0 and side_counts["T"] > 0:
        out["BOTH"] = eval_both_sides(
            side_counts["CT"], side_results["CT"],
            side_counts["T"], side_results["T"],
        )
    return out


def run_self_test(formula_path: Optional[Union[str, Path]] = None) -> None:
    """Run regression checks against 3 real official HLTV CS:GO matches + round-event aggregation."""
    fm = load_formula(formula_path)

    real_matches = [
        {
            "label": "s1mple — MLG Columbus 2016 Mirage (msid=29575, 2016-04-02)",
            "CT": {"ns": 15, "adr": 119.8, "kast": 13 / 15, "sv": 0.38, "ke": 1.44, "i01": 8.3 / 15, "exp_imp": 2.27, "exp_r": 1.79},
            "T": {"ns": 7, "adr": 732 / 7, "kast": 6 / 7, "sv": 3.2 / 7, "ke": 9.4 / 7, "i01": 3.7 / 7, "exp_imp": 2.23, "exp_r": 1.88},
            "exp_both": 1.82,
        },
        {
            "label": "ZywOo — IEM Katowice 2019 Mirage (msid=81661, 2019-02-20)",
            "CT": {"ns": 12, "adr": 117.0, "kast": 11 / 12, "sv": 7.3 / 12, "ke": 15.5 / 12, "i01": 6.2 / 12, "exp_imp": 2.12, "exp_r": 1.86},
            "T": {"ns": 15, "adr": 99.6, "kast": 12 / 15, "sv": 5.4 / 15, "ke": 15.5 / 15, "i01": 4.6 / 15, "exp_imp": 1.40, "exp_r": 1.46},
            "exp_both": 1.64,
        },
        {
            "label": "NiKo — IEM Katowice 2016 Mirage (msid=28386, 2016-03-02)",
            "CT": {"ns": 15, "adr": 1840 / 15, "kast": 12 / 15, "sv": 5.0 / 15, "ke": 18.4 / 15, "i01": 6.4 / 15, "exp_imp": 1.77, "exp_r": 1.56},
            "T": {"ns": 9, "adr": 1043 / 9, "kast": 8 / 9, "sv": 4.2 / 9, "ke": 9.1 / 9, "i01": 2.5 / 9, "exp_imp": 1.28, "exp_r": 1.64},
            "exp_both": 1.59,
        },
    ]

    print("[Self-Test] Verifying 3 real HLTV CS:GO maps (15 official 2dp targets)...")
    for m in real_matches:
        ct_in = m["CT"]
        t_in = m["T"]
        res_ct = eval_side_rates("CT", ct_in["adr"], ct_in["kast"], ct_in["sv"], ct_in["ke"], ct_in["i01"], formula=fm)
        res_t = eval_side_rates("T", t_in["adr"], t_in["kast"], t_in["sv"], t_in["ke"], t_in["i01"], formula=fm)
        res_b = eval_both_sides(ct_in["ns"], res_ct, t_in["ns"], res_t)

        assert res_ct["Impact_2dp"] == ct_in["exp_imp"], f"{m['label']} CT Impact: {res_ct['Impact_2dp']} != {ct_in['exp_imp']}"
        assert res_ct["Rating_2dp"] == ct_in["exp_r"], f"{m['label']} CT Rating: {res_ct['Rating_2dp']} != {ct_in['exp_r']}"
        assert res_t["Impact_2dp"] == t_in["exp_imp"], f"{m['label']} T Impact: {res_t['Impact_2dp']} != {t_in['exp_imp']}"
        assert res_t["Rating_2dp"] == t_in["exp_r"], f"{m['label']} T Rating: {res_t['Rating_2dp']} != {t_in['exp_r']}"
        assert res_b["Rating_2dp"] == m["exp_both"], f"{m['label']} BOTH Rating: {res_b['Rating_2dp']} != {m['exp_both']}"

        print(
            f"  PASS | {m['label']}\n"
            f"         CT: Imp={res_ct['Impact_2dp']:.2f}, R={res_ct['Rating_2dp']:.2f} ({res_ct['Rating']:.4f}) | "
            f"T: Imp={res_t['Impact_2dp']:.2f}, R={res_t['Rating_2dp']:.2f} ({res_t['Rating']:.4f}) | "
            f"BOTH: R={res_b['Rating_2dp']:.2f} ({res_b['Rating']:.4f})"
        )

    # Round-event aggregation smoke test (verifying score_survival_round, score_kill_weight, score_round_impact_01)
    sample_rounds = {
        "CT": [
            {
                "dmg": 145.0, "kast": True, "survived": True, "traded": False, "is_opd": False,
                "kills_list": [(100.0, 0.0, True), (45.0, 20.0, False)],
                "damage_assists": 0, "is_opk": True, "clutch_x": 0,
            },
            {
                "dmg": 52.0, "kast": True, "survived": False, "traded": True, "is_opd": True,
                "kills_list": [], "damage_assists": 1, "is_opk": False, "clutch_x": 0,
            },
        ],
        "T": [
            {
                "dmg": 180.0, "kast": True, "survived": True, "traded": False, "is_opd": False,
                "kills_list": [(100.0, 0.0, False), (80.0, 30.0, False)],
                "damage_assists": 0, "is_opk": False, "clutch_x": 1,
            },
        ],
    }
    agg = eval_from_round_events(sample_rounds, formula=fm)
    # CT r1: sv=1.0, ke=1.5+0.6=2.1, i01=0.8+0.6=1.4; r2: sv=0.3-0.3=0.0, ke=0, i01=0.0 -> avg: sv=0.5, ke=1.05, i01=0.7
    assert abs(agg["CT"]["sv"] - 0.5) < 1e-12
    assert abs(agg["CT"]["ke"] - 1.05) < 1e-12
    assert abs(agg["CT"]["i01"] - 0.7) < 1e-12
    # T r1: sv=1.0, ke=1.2+1.0=2.2, i01=0.8+0.4=1.2
    assert abs(agg["T"]["sv"] - 1.0) < 1e-12
    assert abs(agg["T"]["ke"] - 2.2) < 1e-12
    assert abs(agg["T"]["i01"] - 1.2) < 1e-12
    assert "BOTH" in agg and agg["BOTH"]["n_rounds"] == 3
    print("  PASS | Round-event aggregation & lookup-table test (15/15 HLTV + round-events OK)")


def main() -> int:
    ap = argparse.ArgumentParser(description="Reverse-engineered HLTV Rating 2.0 (v9) Calculator")
    ap.add_argument("--self-test", action="store_true", help="Run built-in official HLTV & round-event tests")
    ap.add_argument("--formula", type=Path, default=DEFAULT_FORMULA_PATH, help="Path to rating2_exact_formula_v9.json")
    ap.add_argument("--side", choices=["CT", "T"], help="Side to evaluate (CT or T)")
    ap.add_argument("--adr", type=float, help="Average Damage per Round (exact unrounded)")
    ap.add_argument("--kast", type=float, help="KAST fraction in [0, 1] (e.g. 0.75)")
    ap.add_argument("--sv", type=float, help="Survival score per round")
    ap.add_argument("--ke", type=float, help="Kill Efficiency score per round")
    ap.add_argument("--i01", type=float, help="Impact_01 points per round")
    args = ap.parse_args()

    if args.self_test:
        run_self_test(args.formula)
        return 0

    required = [args.side, args.adr, args.kast, args.sv, args.ke, args.i01]
    if any(v is None for v in required):
        ap.error("Provide --self-test OR all of --side, --adr, --kast, --sv, --ke, --i01.")

    fm = load_formula(args.formula)
    res = eval_side_rates(args.side, args.adr, args.kast, args.sv, args.ke, args.i01, formula=fm)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
