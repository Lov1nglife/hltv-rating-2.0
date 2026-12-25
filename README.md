[English](README.md) | [简体中文](README.zh-CN.md)

# Reverse-Engineered HLTV Rating 2.0 (`v9`) — Exact Formula & Precision Benchmarks

A complete, independently verified reverse-engineering specification and reference implementation of **HLTV Rating 2.0** (calibration **`v9`**), derived from clean CS:GO Big Events / MVP match demos and audited across **9,516 CS:GO maps**, **4,626+ CS2 maps**, and **11 years (2016–2026) of Big Events 6-slice leaderboards**.

---

## Headline Precision Highlights

| Benchmark Scope | Sample Size | Exact 2dp Match | Within `±0.01` | Within `±0.02` | Continuous `MAE` | Notes |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Formula Calibration Pool (`TierA_v9_clean` + `S0`)** | `430,375` eqs | **`99.9905%`** (`430,334`) | **`100.0000%`** (`0` over) | `100.0000%` | **`0.002511`** | `R² = 0.999965`, `max_abs = 0.005006` |
| **8-Year Strict LOYO-CV (`2016–2023`, `BOTH`)** | `88,190` rows | **`99.9830%`** (`88,175`) | **`100.0000%`** (`0` over) | `100.0000%` | **`0.002503`** | `Impact CT/T`: **`100.0000%`** (`0` misses) |
| **Temporal Zero-Shot (`Pre-21 -> Post-21`, `BOTH`)** | `21,720` rows | **`99.9678%`** (`21,713`) | **`100.0000%`** (`0` over) | `100.0000%` | **`0.002509`** | Zero future leakage |
| **Temporal Zero-Shot (`Post-21 -> Pre-21`, `BOTH`)** | `66,470` rows | **`99.9654%`** (`66,447`) | **`100.0000%`** (`0` over) | `100.0000%` | **`0.002501`** | Backwards zero-shot |
| **CS:GO End-to-End Demo (`OffImp_Snap`, `v9_complete`)** | `91,794` BOTH | **`99.9521%`** | **`100.0000%`** (`0` over) | `100.0000%` | **`0.002504`** | `9,179` complete CS:GO maps |
| **CS:GO End-to-End Demo (`Mode A phiSync`, `v9_complete`)** | `91,794` BOTH | **`99.7396%`** | **`99.8911%`** | `99.9684%` | **`0.002534`** | Demo + clock sync only |
| **CS:GO Pure `.dem` Zero-Leakage (`Mode B V10`, `v9_complete`)** | `91,794` BOTH | `82.9237%` | **`98.3779%`** | `99.5011%` | **`0.001951`** | Pure `.dem` only |
| **CS2 `4,626` Complete Maps (`Mode A phiSync`, `2023–2026`)** | `46,260` BOTH | **`99.9978%`** | **`100.0000%`** (`0` over) | `100.0000%` | **`0.002506`** | `99.9986%` (`138,778/138,780`) 2dp-locked |
| **2016–2026 Big Events 6-Slice Complete Cohort (`Mode A`)** | `5,741` rows | **`99.9652%`** (`5,739`) | **`100.0000%`** (`0` over) | `100.0000%` | **`0.002544`** | Group 2 Full-Buy: **`100.00%`** (`2,628/2,628` exact `0.00`) |
| **2016–2026 Big Events 6-Slice Complete Cohort (`Mode B`)** | `5,741` rows | `91.7610%` | **`99.4252%`** | `99.8432%` | **`0.002873`** | Zero-leakage pure `.dem` |

> **Why is theoretical `MAE` ~`0.002500`?** HLTV publishes Ratings rounded to **2 decimal places** (`±0.005` quantization width). A uniform rounding error on `[-0.005, +0.005]` has an exact mathematical expectation of `MAE = 0.002500` and `RMSE = 0.002887` (`0.005 / sqrt(3)`). Our `v9` formula hits `MAE = 0.002503` and `RMSE = 0.002889` on unseen LOYO-CV folds — essentially at the information-theoretic floor of 2-decimal-place ground truth.

---

## 1. Exact Mathematical Architecture

HLTV Rating 2.0 is **Side-First** (evaluated separately for `CT` and `T` over exact unrounded per-round rates, then combined by round counts for `BOTH` — **never** by averaging `BOTH` input rates directly):

$$R_s = 0.2 \times \left( r_{D,s} + r_{KA,s} + r_{S,s} + r_{K,s} + r_{I,s} \right), \qquad s \in \{\mathrm{CT}, \mathrm{T}\}$$

where each sub-rating is an exact power-law curve (clamped to `0` if the input rate is `<= 0`, and `KAST` clamped to `[0, 1]`):

$$r_{D,s} = 5 a_{D,s}\,\mathrm{ADR}_s^{\,p_{D,s}}, \quad r_{KA,s} = 5 a_{KA,s}\,\mathrm{KAST}_s^{\,p_{KA,s}}, \quad r_{S,s} = 5 a_{S,s}\,\mathrm{sv}_s^{\,p_{S,s}}$$

$$r_{K,s} = 5 a_{K,s}\,\mathrm{ke}_s^{\,p_{K,s}}, \quad r_{I,s} = a_{I,s}\,i_{01,s}^{\,p_{I,s}} = \mathrm{Impact}_s$$

Equivalently, written directly in terms of each side's characteristic baseline constant $\mu_{X,s}$ (where $5 a_{X,s} = \mu_{X,s}^{-p_{X,s}}$ for $D, KA, S, K$ and $a_{I,s} = \mu_{I,s}^{-p_{I,s}}$ for Impact):

$$R_s = \frac{1}{5}\left[ \left(\frac{\mathrm{ADR}_s}{\mu_{D,s}}\right)^{p_{D,s}} + \left(\frac{\mathrm{KAST}_s}{\mu_{KA,s}}\right)^{p_{KA,s}} + \left(\frac{\mathrm{sv}_s}{\mu_{S,s}}\right)^{p_{S,s}} + \left(\frac{\mathrm{ke}_s}{\mu_{K,s}}\right)^{p_{K,s}} + \left(\frac{i_{01,s}}{\mu_{I,s}}\right)^{p_{I,s}} \right]$$

For combined (`BOTH`) stats or multi-map pooling, HLTV first pools the raw side numerators across all selected rounds (`sum(x) / sum(n_s)`) and combines `CT` and `T` with **zero intermediate rounding**:

$$R_{\mathrm{BOTH}} = \frac{n_{\mathrm{CT}}\,R_{\mathrm{CT}} + n_{\mathrm{T}}\,R_{\mathrm{T}}}{n_{\mathrm{CT}} + n_{\mathrm{T}}}$$

### Locked `v9` Parameter Table (20 Parameters)

| Side | Factor | `a_X` | `p_X` | `scale100_X` ($=\mu_X^{-p_X}$) | $\mu_X$ (1.00 Baseline) | 1D Feasible Slice Width (`v9`) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| **CT** | `ADR` (`D`) | `0.0002476278501200188` | `1.5373214416682202` | `0.0012381392506000941` | `77.82179710021889` | `Δa = 6.08e-9`, `Δp = 5.10e-6` |
| **CT** | `KAST` (`KA`) | `0.38123784703240715` | `1.8070591256226645` | `1.9061892351620358` | `0.6997779283152681` | `Δa = 8.05e-6`, `Δp = 7.94e-5` |
| **CT** | `Survival` (`S`) | `0.5988675692884783` | `1.0034634237772424` | `2.9943378464423915` | `0.3352302016710178` | `Δa = 1.11e-5`, `Δp = 2.74e-5` |
| **CT** | `Kill Eff.` (`K`) | `0.2673421210746864` | `1.2964382811445785` | `1.3367106053734321` | `0.799432503333543` | `Δa = 6.24e-6`, `Δp = 1.75e-5` |
| **CT** | `Impact_01` (`I`) | `4.007344053956186` | `0.9618967691179477` | `4.007344053956186` | `0.23619062280521336` | `Δa = 3.98e-5`, `Δp = 9.55e-6` |
| **T** | `ADR` (`D`) | `0.0004218178091050481` | `1.4469805968203233` | `0.0021090890455252405` | `70.6809978309594` | `Δa = 5.71e-9`, `Δp = 2.77e-6` |
| **T** | `KAST` (`KA`) | `0.4200691090818661` | `1.7494454063187626` | `2.1003455454093305` | `0.654297821651491` | `Δa = 7.63e-6`, `Δp = 7.95e-5` |
| **T** | `Survival` (`S`) | `0.6489607357880408` | `0.9753131530922041` | `3.244803678940204` | `0.2991386431375462` | `Δa = 1.26e-5`, `Δp = 2.67e-5` |
| **T** | `Kill Eff.` (`K`) | `0.31898024169826145` | `1.2329643136471782` | `1.5949012084913072` | `0.6848130944774665` | `Δa = 4.37e-6`, `Δp = 2.33e-5` |
| **T** | `Impact_01` (`I`) | `3.8472391123010494` | `0.8571522333190288` | `3.8472391123010494` | `0.20765071226265655` | `Δa = 4.29e-5`, `Δp = 1.96e-5` |

### Verified Rounding Specification
- **Core / Eco / Impact / Rating**: Exact IEEE-754 `float64` rounded **half-to-even** (`bin64_HE`, matching Python `round()` / `Decimal.from_float().quantize(ROUND_HALF_EVEN)`).
- **Intermediate Rounding**: **None** across all 5 sub-ratings and `CT`/`T` $\rightarrow$ `BOTH` round weighting.
- **Parameter Precision Sensitivity** (`430,375` equations, `a_X` & `p_X` rounded to $N$ significant digits):
  - `3` sigfigs: `333,919` (`77.59%`) exact, `430,177` (`99.95%`) `<= ±0.01`, `max_abs = 0.049987`
  - `4` sigfigs: `424,571` (`98.65%`) exact, **`430,375` (`100.00%`) `<= ±0.01`**, `max_abs = 0.008424`
  - `5` sigfigs: `429,816` (`99.87%`) exact, `430,375` (`100.00%`) `<= ±0.01`, `max_abs = 0.005121`
  - `6` sigfigs: `430,278` (`99.98%`) exact, `430,375` (`100.00%`) `<= ±0.01`, `max_abs = 0.005005`
  - `7` sigfigs: `430,339` (`99.99%`) exact, `430,375` (`100.00%`) `<= ±0.01`, `max_abs = 0.005006`

---

## 2. Exact Atomic Feature Definitions & Lookup Tables

### 2.1 `ADR`, `KAST`, and `Survival` ($\mathrm{sv}$)
- **`ADR`**: Unrounded total damage dealt (capped at victim remaining HP) divided by `n_s`.
- **`KAST`**: Fraction of rounds with Kill, Assist (CS:GO Damage Assist **`>= 41`**, CS2 Damage Assist **`>= 26`**, or Flash Assist), Survival (until `round_end`), or Traded death (teammate kills your killer within **5.0s** before round end).
- **`Survival` ($\mathrm{sv}$)** per-round weights:
  - **CT**: `1.0 * Survived + 0.3 * Traded - 0.3 * OpeningDeath`
  - **T** : `1.0 * Survived + 0.4 * Traded - 0.2 * OpeningDeath`

### 2.2 `Kill Efficiency` ($\mathrm{ke}$) Combat Weight Table
For every kill scored by the attacker:
- **CT**: $w_{\mathrm{CT}} = 1.0 + 0.3 \cdot \mathbb{I}(\text{vic\_dmg\_to\_atk} = 0) - 0.4 \cdot \mathbb{I}(\text{atk\_dmg\_to\_vic} < 60) + 0.2 \cdot \mathbb{I}(\text{OpK})$
- **T** : $w_{\mathrm{T}}  = 1.0 + 0.2 \cdot \mathbb{I}(\text{vic\_dmg\_to\_atk} = 0) - 0.4 \cdot \mathbb{I}(\text{atk\_dmg\_to\_vic} < 60) + 0.3 \cdot \mathbb{I}(\text{OpK})$

| Tier | Victim Damage to Attacker | Attacker Damage to Victim | CT Base Weight | CT (+OpK) | T Base Weight | T (+OpK) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `T1_noRet_ge60` | `0` (No return damage) | `>= 60` | **1.3** | **1.5** | **1.2** | **1.5** |
| `T2_ret_ge60` | `> 0` (Took return damage) | `>= 60` | **1.0** | **1.2** | **1.0** | **1.3** |
| `T3_noRet_lt60` | `0` (No return damage) | `< 60` | **0.9** | **1.1** | **0.8** | **1.1** |
| `T4_ret_lt60` | `> 0` (Took return damage) | `< 60` | **0.6** | **0.8** | **0.6** | **0.9** |

### 2.3 Complete Round `Impact_01` Lookup Tables
Per-round `i01` points equal:
$$i_{01,\text{round}} = \mathrm{Table}_s[K, \mathrm{DA}, S] + \text{opk\_pts}_s \cdot \mathbb{I}(\mathrm{OpK}) + 0.4 \cdot X_{\text{clutch}}$$
where **`opk_pts` = `0.6` (CT) / `0.8` (T)**, and **`clutch_pts_per_enemy` = `0.4`** for each opponent in a valid `1vsX` clutch win. Only `(K, DA, S)` determines the base table cell (`(0K..5K)`):

| `(K, DA)` | CT `S=0` | CT `S=1` | T `S=0` | T `S=1` | | `(K, DA)` | CT `S=0` | CT `S=1` | T `S=0` | T `S=1` |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `(0K, 0DA)` | 0.0 | 0.0 | 0.0 | 0.0 | | `(2K, 1DA)` | 0.9 | 1.0 | 0.9 | 1.0 |
| `(0K, 1DA)` | 0.0 | 0.0 | 0.0 | 0.0 | | `(2K, 2DA)` | 1.0 | 1.2 | 1.0 | 1.2 |
| `(0K, 2DA)` | 0.2 | 0.3 | 0.2 | 0.3 | | `(2K, 3DA)` | 1.4 | 1.4 | 1.4 | 1.4 |
| `(0K, 3DA)` | 0.3 | 0.4 | 0.3 | 0.4 | | `(3K, 0DA)` | 0.8 | 1.2 | 0.6 | 1.2 |
| `(0K, 4DA)` | 0.4 | 0.6 | 0.4 | 0.6 | | `(3K, 1DA)` | 1.3 | 1.4 | 1.3 | 1.4 |
| `(0K, 5DA)` | 0.8 | 0.8 | *(0.8)*† | 0.8 | | `(3K, 2DA)` | 1.6 | 1.6 | 1.6 | 1.6 |
| `(1K, 0DA)` | 0.0 | 0.0 | 0.0 | 0.0 | | `(4K, 0DA)` | 1.2 | 1.6 | 0.8 | 1.6 |
| `(1K, 1DA)` | 0.5 | 0.6 | 0.5 | 0.6 | | `(4K, 1DA)` | 2.0 | 2.0 | 2.0 | 2.0 |
| `(1K, 2DA)` | 0.6 | 0.8 | 0.6 | 0.8 | | `(5K, 0DA)` | 2.8 | 2.8 | 2.8 | 2.8 |
| `(1K, 3DA)` | 0.8 | 1.0 | 0.8 | 1.0 | | | | | | |
| `(1K, 4DA)` | 1.2 | 1.2 | 1.2 | 1.2 | | | | | | |
| `(2K, 0DA)` | 0.5 | 0.8 | 0.4 | 0.8 | | | | | | |

> † `T (0K, 5DA, S=0)` is the sole unobserved state across 14,155 CS:GO/CS2 maps (`42/42` observed on CT, `41/42` observed on T; inferred as `0.8` by symmetry with `CT (0K, 5DA, S=0)=0.8` and `T (0K, 5DA, S=1)=0.8`). Note also `CT (2K/3K/4K, 0DA, S=0)` (`0.5 / 0.8 / 1.2`) differs systematically from `T` (`0.4 / 0.6 / 0.8`).

### 2.4 Exact `1vsX` Clutch Rules (`v9`)
- **Entry**: First pre-`round_end` death where the winning team drops to `1` alive vs `X >= 1` alive opponents.
- **Posthumous teammate kill subtraction**: Any kill by an already-dead teammate after entry (before `round_end`) decrements `X -= 1` (if `X_adj <= 0`, not a clutch); enemy teamkills do not decrement `X`.
- **CT bomb-defused guard**: Valid if round ends by CTs winning / Target Saved; if Bomb Defused, require `(enter_tick - winning_defuse_start_tick) / tickrate <= 0.5s`.
- **T post-plant timer**: Valid if no bomb planted before `enter_tick`, or if planted and remaining C4 time `sp <= 35.5s` (when any alive CT has a kit) else `<= 30.5s` — plus active-defuse guard when a live CT has started defusing before `enter_tick` with feasible completion time and is killed `> 0.5s` after `enter_tick`.

---

## 3. Comprehensive Validation & Precision Benchmarks

### Mode A vs. Mode B Explained
- **Mode A (`phiSync`)**: Uses HLTV match-page sub-events only to lock the physical `1/64s` GOTV/server clock phase offset $\phi = k/64$ (`k in 0..63`, eliminating 5.0s traded/damage-window boundary jitter between `.dem` ticks and HLTV logs), with **strict zero leakage** of Rating formula weights.
- **Mode B (Pure `.dem`)**: Strict zero external HLTV data whatsoever — predicts Rating 2.0 purely from `.dem` files via zero-leakage phase marginalization (`V10` for CS:GO, `30V9` for CS2).

### 3.1 Formula-Level Exactness & Zero-Leakage Cross-Validation (`TierA_v9_clean` + `S0`)

| Split / Side | Equations (`n`) | Exact 2dp | `<= ±0.01` | `MAE` | `RMSE` | `R²` | `max_abs_err` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **In-Sample Joint (`All`)** | `430,375` | **`99.9905%`** (`430,334`) | **`100.0000%`** | `0.002511` | `0.002897` | `0.999965` | `0.005006` |
| **In-Sample (`BOTH`)** | `88,190` | `99.9819%` (`88,174`) | `100.0000%` | `0.002503` | `0.002889` | `0.999920` | `0.005006` |
| **In-Sample (`CT` / `T`)** | `88,190` / `88,190` | `99.9875%` / `99.9841%` | `100.0000%` | `0.002497` / `0.002492` | `0.002886` / `0.002880` | `0.999958` / `0.999961` | `0.005004` |
| **8-Yr LOYO-CV (`BOTH`)** | `88,190` | **`99.9830%`** (`88,175`) | **`100.0000%`** | `0.002503` | `0.002889` | `0.999920` | `0.005007` |
| **8-Yr LOYO-CV (`CT` / `T`)** | `88,190` / `88,190` | `99.9830%` / `99.9819%` | `100.0000%` | `0.002497` / `0.002492` | `0.002886` / `0.002880` | `0.999958` / `0.999961` | `0.005027` / `0.005005` |
| **8-Yr LOYO-CV (`Impact CT` / `T`)** | `84,113` / `81,572` | **`100.0000%`** (`0` miss) | **`100.0000%`** | `0.002468` / `0.002600` | `0.002860` / `0.002973` | `0.999977` / `0.999973` | `0.004999` |
| **Zero-Shot `Pre21 -> Post21` (`BOTH`)** | `21,720` | `99.9678%` (`21,713`) | `100.0000%` | `0.002509` | `0.002894` | `0.999912` | `0.005003` |
| **Zero-Shot `Post21 -> Pre21` (`BOTH`)** | `66,470` | `99.9654%` (`66,447`) | `100.0000%` | `0.002501` | `0.002888` | `0.999923` | `0.005005` |

### 3.2 CS:GO End-to-End `.dem` Reconstruction (`9,516` MVP Maps, `2016–2023`)

| Cohort | Track | `BOTH <= ±0.01` (`exact 2dp`) | `CT <= ±0.01` (`exact 2dp`) | `T <= ±0.01` (`exact 2dp`) | `BOTH <= ±0.02` | `BOTH MAE` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `v8_complete` (`7,724` maps) | `OffImp_Snap` | **`100.0000%`** (`99.9819%`) | **`100.0000%`** (`99.9845%`) | **`100.0000%`** (`99.9819%`) | `100.0000%` | `0.002503` |
| `v8_complete` (`7,724` maps) | `Mode A phiSync` | `99.8938%` (`99.7747%`) | `99.9819%` (`99.9650%`) | `99.8149%` (`99.7929%`) | `99.9689%` | `0.002532` |
| `v8_complete` (`7,724` maps) | `Mode B V10` | `98.3805%` (`83.0835%`) | `99.1792%` (`94.5276%`) | `98.2497%` (`90.3149%`) | `99.4783%` | `0.001940` |
| `v9_clean_tierA` (`8,819` maps) | `OffImp_Snap` | **`100.0000%`** (`99.9807%`) | **`100.0000%`** (`99.9853%`) | **`100.0000%`** (`99.9830%`) | `100.0000%` | `0.002503` |
| `v9_clean_tierA` (`8,819` maps) | `Mode A phiSync` | `99.8901%` (`99.7699%`) | `99.9819%` (`99.9660%`) | `99.8107%` (`99.7903%`) | `99.9671%` | `0.002533` |
| `v9_clean_tierA` (`8,819` maps) | `Mode B V10` | `98.3634%` (`83.0032%`) | `99.1715%` (`94.4669%`) | `98.1991%` (`90.1884%`) | `99.4900%` | `0.001947` |
| `v9_complete` (`9,179` maps) | `OffImp_Snap` | **`100.0000%`** (`99.9521%`) | `99.9967%` (`99.9651%`) | `99.9989%` (`99.9630%`) | `100.0000%` | `0.002504` |
| `v9_complete` (`9,179` maps) | `Mode A phiSync` | `99.8911%` (`99.7396%`) | `99.9782%` (`99.9455%`) | `99.8094%` (`99.7690%`) | `99.9684%` | `0.002534` |
| `v9_complete` (`9,179` maps) | `Mode B V10` | `98.3779%` (`82.9237%`) | `99.1655%` (`94.4549%`) | `98.1916%` (`90.1887%`) | `99.5011%` | `0.001951` |
| `all_9516` (incl. HLTV-damaged) | `OffImp_Snap` | `99.3715%` (`99.1287%`) | `99.5406%` (`99.3808%`) | `99.5343%` (`99.3798%`) | `99.5060%` | `0.003049` |
| CS:GO Big Events Pooled (`1,158` py) | `Mode A` / `Mode B V10` | `99.6546%` / `99.4819%` | — | — | `99.8273%` | `0.002841` / `0.003023` |

### 3.3 CS2 Cross-Era Conversion & Dual-Track (`4,626` Complete Maps, `2023–2026`)

| Scope | Track | `BOTH <= ±0.01` (`exact 2dp`) | `CT <= ±0.01` (`exact 2dp`) | `T <= ±0.01` (`exact 2dp`) | Notes |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Phase Ambiguity Closure (`138,780` rows)** | `Mode A` | **`100.0000%`** (`99.9986%` locked) | — | — | `138,778 / 138,780` uniquely 2dp-locked |
| **Single-Map (`46,260` / side)** | `Mode A phiSync` | **`100.0000%`** (`99.9978%`) | **`100.0000%`** (`99.9957%`) | `99.9978%` (`99.9978%`) | `max_err`: `0.01` BOTH/CT, `0.02` T |
| **Single-Map (`46,260` / side)** | `Mode B 30V9_Bayes01` | `98.9019%` (`88.8262%`) | `99.4466%` (`94.5136%`) | `99.0186%` (`92.2460%`) | Zero external data |
| **CS2 Big Events Pooled (`455` py)** | `Mode A phiSync` | **`100.0000%`** (`100.0000%`) | **`100.0000%`** (`100.0000%`) | **`100.0000%`** (`100.0000%`) | `455/455` exact `0.00` on CT/T/BOTH |
| **CS2 Big Events Pooled (`455` py)** | `Mode B 30V9_Mean` | **`100.0000%`** (`95.1648%`) | **`100.0000%`** (`96.9231%`) | **`100.0000%`** (`93.8462%`) | `0` over `±0.01` on CT/T/BOTH |

> **Cross-Era Calibration Note (2023 CS:GO vs. CS2)**: When HLTV transitioned to CS2 in Q4 2023 (`379` player-year mixes in Big Events), damage assists changed from **`DA >= 41`** (CS:GO) to **`DA >= 26`** (CS2) and `1vsX` edge guards differed slightly. To benchmark 2016–2026 fairly on a unified CS:GO scale, our cross-era converter evaluates CS2 rounds with **`DA >= 41`** and CS:GO `1vsX` semantics while applying the exact locked `v9` formula.

### 3.4 2016–2026 Big Events 6-Slice Full Reconstruction (`11,539` Rows)
Covers all 6 HLTV filters (`All`, `Playoffs`, `vs Top 5` × `All Buys`, `Full Buy vs Full Buy`):
- **`complete_cohort_mix23` (`n = 5,741`)**: Mode A = **`100.0000% <= ±0.01`** (`99.9652%` = `5,739/5,741` exact 2dp; Full-Buy Group 2 `2,628/2,628 = 100.0000%` exact `0.00`, `MAE = 0.002544`); Mode B = **`99.4252% <= ±0.01`** (`99.8432% <= ±0.02`, `MAE = 0.002873`).
- **`all_gt_2016_2023_mix23` (`n = 7,745`)**: Mode A = **`100.0000% <= ±0.01`** (`99.8838%` = `7,736/7,745` exact 2dp, `MAE = 0.002522`); Mode B = **`98.3602% <= ±0.01`** (`99.2253% <= ±0.02`, `MAE = 0.003522`).
- **`2024–2026` CS2 6-Slice Conversion (`3,794` rows)**: **`3,794 / 3,794` (`100.0000%`)** uniquely locked to 2 decimal places.

---

## 4. Quick Start (`Python 3.9+`, Zero External Dependencies)

```bash
# Run built-in verification against 3 real HLTV CS:GO matches + round-event aggregation
python rating2_v9_calculator.py --self-test

# Evaluate a single side directly from exact per-round rates
python rating2_v9_calculator.py --side CT --adr 119.8 --kast 0.8666667 --sv 0.38 --ke 1.44 --i01 0.5533333
```

```python
from rating2_v9_calculator import eval_side_rates, eval_both_sides, load_formula

fm = load_formula()
ct = eval_side_rates("CT", adr=119.8, kast=13 / 15, sv=0.38, ke=1.44, i01=8.3 / 15, formula=fm)
t = eval_side_rates("T", adr=732 / 7, kast=6 / 7, sv=3.2 / 7, ke=9.4 / 7, i01=3.7 / 7, formula=fm)
both = eval_both_sides(15, ct, 7, t)

print(ct["Rating_2dp"], t["Rating_2dp"], both["Rating_2dp"])  # 1.79  1.88  1.82
```

---

## 5. Repository Contents

- [`formula/rating2_exact_formula_v9.json`](formula/rating2_exact_formula_v9.json) — Complete locked `v9` parameter bundle, 1D conditional feasible slices, significant-digit sensitivity, `Impact_01` lookup tables, `1vsX` clutch specification, and LOYO-CV / temporal zero-shot audits.
- [`rating2_v9_calculator.py`](rating2_v9_calculator.py) — Standalone, zero-dependency Python 3.9+ reference implementation & CLI self-test.
- [`README.md`](README.md) / [`README.zh-CN.md`](README.zh-CN.md) — Bilingual technical documentation and full precision benchmarks.
- [`LICENSE`](LICENSE) — MIT License.
