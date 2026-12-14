try:
    import pandas as pd
    import streamlit as st
except ImportError:
    import subprocess
    import sys
    from pathlib import Path

    requirements = Path(__file__).with_name("requirements.txt")
    print("Missing dependencies. Installing from requirements.txt...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(requirements)])
    import pandas as pd
    import streamlit as st

st.set_page_config(
    page_title="Wealthsimple Managed Investing Simulation (Part 3)",
    page_icon="📈",
    layout="wide",
)

# Target asset class weights (Equity vs Fixed Income) by Risk Level (1-10)
# Columns: [CA_Eq, US_Eq, Intl_Eq, Gov_Bond, Corp_Bond]
RISK_ALLOCATIONS = {
    1:  (0.05, 0.10, 0.05, 0.55, 0.25),
    2:  (0.08, 0.12, 0.05, 0.50, 0.25),
    3:  (0.10, 0.15, 0.10, 0.45, 0.20),
    4:  (0.12, 0.20, 0.13, 0.35, 0.20),
    5:  (0.15, 0.25, 0.15, 0.30, 0.15),
    6:  (0.18, 0.30, 0.17, 0.22, 0.13),
    7:  (0.20, 0.35, 0.20, 0.15, 0.10),
    8:  (0.22, 0.40, 0.23, 0.10, 0.05),
    9:  (0.25, 0.45, 0.25, 0.03, 0.02),
    10: (0.28, 0.47, 0.25, 0.00, 0.00),
}

ETF_BASKETS = {
    "Classic": [
        ("CA_Eq",     "XIC.TO", "Canadian Equity ETF",      32.50),
        ("US_Eq",     "XUU.TO", "US Equity ETF",            42.00),
        ("Intl_Eq",   "XEF.TO", "International Equity ETF", 34.00),
        ("Gov_Bond",  "XGB.TO", "Government Bond ETF",      21.50),
        ("Corp_Bond", "XCB.TO", "Corporate Bond ETF",       20.00),
    ],
    "SRI": [
        ("CA_Eq",     "XSH.TO", "SRI Canadian Equity (Proxy)",      31.00),
        ("US_Eq",     "XUSR.TO","SRI US Equity (Proxy)",            44.50),
        ("Intl_Eq",   "XAW.TO", "SRI Global/Intl Equity (Proxy)",   38.00),
        ("Gov_Bond",  "XGB.TO", "Government Bond ETF",              21.50),
        ("Corp_Bond", "XCB.TO", "Corporate Bond ETF",               20.00),
    ],
}

EMERGENCY_OPTIONS = ["0 months", "1-3 months", "3-6 months", "6+ months"]
DROP_OPTIONS = [
    "Sell everything immediately",
    "Sell a portion to reduce stress",
    "Stay invested and do nothing",
    "Stay invested and buy more",
]


def validate_inputs(record: dict) -> list[str]:
    errors = []
    if record["kyc_bank_status"] != "Pass":
        errors.append("KYC & bank link check failed (Pass required to proceed).")
    if record["investment_horizon_yrs"] < 0 or record["investment_horizon_yrs"] > 40:
        errors.append("Investment horizon must be between 0 and 40 years.")
    if record["annual_income"] < 0:
        errors.append("Annual income cannot be negative.")
    if record["monthly_debt"] < 0:
        errors.append("Monthly debt cannot be negative.")
    if record["deposit_amount"] <= 0:
        errors.append("Deposit amount must be greater than $0 CAD.")
    if record["emergency_fund"] not in EMERGENCY_OPTIONS:
        errors.append("Invalid emergency fund selection.")
    if record["drop_reaction"] not in DROP_OPTIONS:
        errors.append("Invalid market drop reaction selection.")
    if not (1 <= record["stability_preference"] <= 5):
        errors.append("Return vs. stability preference must be between 1 and 5.")
    return errors


def score_profile(record: dict) -> dict:
    # 1. Risk Capacity (R_cap) on 1..10 scale
    horizon = float(record["investment_horizon_yrs"])
    horizon_score = min(10.0, max(1.0, 1.0 + (horizon / 25.0) * 9.0))

    annual_income = float(record["annual_income"])
    monthly_debt = float(record["monthly_debt"])
    monthly_income = max(annual_income / 12.0, 1.0)
    dti_ratio = min(1.0, max(0.0, monthly_debt / monthly_income))
    dti_score = max(1.0, min(10.0, 10.0 * (1.0 - dti_ratio)))

    ef_map = {"0 months": 1.0, "1-3 months": 4.0, "3-6 months": 7.0, "6+ months": 10.0}
    ef_score = ef_map[record["emergency_fund"]]

    r_cap_raw = 0.50 * horizon_score + 0.30 * ef_score + 0.20 * dti_score
    r_cap = int(round(min(10.0, max(1.0, r_cap_raw))))

    # 2. Risk Tolerance (R_tol) on 1..10 scale
    drop_map = {
        "Sell everything immediately": 2.0,
        "Sell a portion to reduce stress": 4.5,
        "Stay invested and do nothing": 7.5,
        "Stay invested and buy more": 9.5,
    }
    drop_score = drop_map[record["drop_reaction"]]
    stab_score = float(record["stability_preference"]) * 2.0  # 1..5 -> 2..10

    r_tol_raw = 0.60 * drop_score + 0.40 * stab_score
    r_tol = int(round(min(10.0, max(1.0, r_tol_raw))))

    # 3. Composite Risk Score R = min(R_cap, R_tol) + guardrails
    risk_score = min(r_cap, r_tol)
    notes = []
    human_review = False

    if record["emergency_fund"] == "0 months":
        if risk_score > 3:
            risk_score = 3
            notes.append("Capped at Risk 3 due to 0-month emergency fund.")

    if record["investment_horizon_yrs"] < 3:
        if risk_score > 3:
            risk_score = 3
            notes.append("Capped at Risk 3 due to horizon under 3 years.")

    if abs(r_cap - r_tol) >= 4:
        human_review = True
        notes.append(f"Suitability mismatch detected (|R_cap - R_tol| = {abs(r_cap - r_tol)} >= 4): flagged for Advising Representative review.")

    if risk_score <= 3:
        category = "Conservative"
    elif risk_score <= 6:
        category = "Balanced"
    elif risk_score <= 8:
        category = "Growth"
    else:
        category = "Aggressive"

    # 4. Portfolio allocation & fractional ETF order sizing
    weights = RISK_ALLOCATIONS[risk_score]
    basket = ETF_BASKETS[record["portfolio_theme"]]
    deposit = float(record["deposit_amount"])

    rows = []
    equity_pct = 0.0
    bond_pct = 0.0
    for idx, (asset_cls, ticker, name, price) in enumerate(basket):
        w = weights[idx]
        dollars = round(deposit * w, 2)
        shares = round(dollars / price, 4)
        if asset_cls in ("CA_Eq", "US_Eq", "Intl_Eq"):
            equity_pct += w * 100.0
        else:
            bond_pct += w * 100.0
        rows.append({
            "Asset Class": asset_cls,
            "ETF Ticker": ticker,
            "Description": name,
            "Target Weight (%)": round(w * 100.0, 1),
            "Allocation ($ CAD)": dollars,
            "Est. Price ($)": price,
            "Fractional Shares": shares,
        })

    tlh_eligible = record["account_type"] == "Non-Registered"

    return {
        "r_cap": r_cap,
        "r_tol": r_tol,
        "dti_pct": round(dti_ratio * 100.0, 1),
        "risk_score": risk_score,
        "category": category,
        "equity_pct": round(equity_pct, 1),
        "bond_pct": round(bond_pct, 1),
        "human_review": human_review,
        "tlh_eligible": tlh_eligible,
        "notes": notes,
        "orders_df": pd.DataFrame(rows),
    }


st.title("Wealthsimple Managed Investing — Decision & Allocation Simulation")
st.caption("FINA58686 Part 3 Simulation: Risk Profiling, SRI/Classic ETF Mapping, and Order Sizing")

sample_df = pd.read_csv("sample_scenarios.csv")

tab_sim, tab_batch = st.tabs(["Interactive Profile Simulator", "Sample Scenarios Batch Table"])

with tab_sim:
    st.sidebar.header("Customer & Account Inputs")
    preset_choice = st.sidebar.selectbox(
        "Load Sample Scenario",
        ["Custom Input"] + sample_df["scenario_id"].tolist(),
    )

    if preset_choice != "Custom Input":
        preset = sample_df[sample_df["scenario_id"] == preset_choice].iloc[0].to_dict()
        st.sidebar.info(preset["description"])
    else:
        preset = {
            "kyc_bank_status": "Pass",
            "investment_horizon_yrs": 15,
            "annual_income": 80000,
            "monthly_debt": 1200,
            "emergency_fund": "3-6 months",
            "drop_reaction": "Stay invested and do nothing",
            "stability_preference": 3,
            "deposit_amount": 10000.0,
            "account_type": "TFSA",
            "portfolio_theme": "Classic",
        }

    kyc_bank_status = st.sidebar.selectbox(
        "KYC & Bank Link Status",
        ["Pass", "Fail"],
        index=0 if preset["kyc_bank_status"] == "Pass" else 1,
    )
    investment_horizon_yrs = st.sidebar.number_input(
        "Investment Horizon (years)",
        min_value=0,
        max_value=40,
        value=int(preset["investment_horizon_yrs"]),
        step=1,
    )
    annual_income = st.sidebar.number_input(
        "Annual Income ($ CAD)",
        min_value=0.0,
        value=float(preset["annual_income"]),
        step=5000.0,
    )
    monthly_debt = st.sidebar.number_input(
        "Monthly Debt Payments ($ CAD)",
        min_value=0.0,
        value=float(preset["monthly_debt"]),
        step=100.0,
    )
    emergency_fund = st.sidebar.selectbox(
        "Emergency Fund Coverage",
        EMERGENCY_OPTIONS,
        index=EMERGENCY_OPTIONS.index(preset["emergency_fund"]) if preset["emergency_fund"] in EMERGENCY_OPTIONS else 2,
    )
    drop_reaction = st.sidebar.selectbox(
        "Reaction to a 20% Market Drop",
        DROP_OPTIONS,
        index=DROP_OPTIONS.index(preset["drop_reaction"]) if preset["drop_reaction"] in DROP_OPTIONS else 2,
    )
    stability_preference = st.sidebar.slider(
        "Return vs. Stability Preference (1 = Stability, 5 = Growth)",
        min_value=1,
        max_value=5,
        value=int(preset["stability_preference"]),
    )
    deposit_amount = st.sidebar.number_input(
        "Deposit Amount ($ CAD)",
        value=float(preset["deposit_amount"]),
        step=500.0,
    )
    account_type = st.sidebar.selectbox(
        "Account Type",
        ["TFSA", "RRSP", "FHSA", "Non-Registered"],
        index=["TFSA", "RRSP", "FHSA", "Non-Registered"].index(preset["account_type"]),
    )
    portfolio_theme = st.sidebar.toggle(
        "Socially Responsible Investing (SRI) Theme",
        value=(preset["portfolio_theme"] == "SRI"),
    )

    current_record = {
        "kyc_bank_status": kyc_bank_status,
        "investment_horizon_yrs": investment_horizon_yrs,
        "annual_income": annual_income,
        "monthly_debt": monthly_debt,
        "emergency_fund": emergency_fund,
        "drop_reaction": drop_reaction,
        "stability_preference": stability_preference,
        "deposit_amount": deposit_amount,
        "account_type": account_type,
        "portfolio_theme": "SRI" if portfolio_theme else "Classic",
    }

    errors = validate_inputs(current_record)
    if errors:
        st.error("Validation Failed — Simulation Halted")
        for err in errors:
            st.write(f"- {err}")
    else:
        res = score_profile(current_record)

        if res["human_review"]:
            st.warning("Status: Flagged for Advising Representative Review (Suitability Mismatch)")
        else:
            st.success("Status: Automated Recommendation Approved")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Final Risk Score", f"{res['risk_score']} / 10", res["category"])
        c2.metric("Risk Capacity (R_cap)", f"{res['r_cap']} / 10", f"DTI: {res['dti_pct']}%")
        c3.metric("Risk Tolerance (R_tol)", f"{res['r_tol']} / 10")
        c4.metric("Equity / Bond Split", f"{res['equity_pct']}% / {res['bond_pct']}%", current_record["portfolio_theme"])

        if res["notes"]:
            st.subheader("Decision Rules & Guardrails Triggered")
            for n in res["notes"]:
                st.write(f"- {n}")

        st.subheader("Target ETF Allocation & Fractional Order Sizing")
        st.dataframe(res["orders_df"], use_container_width=True, hide_index=True)

        st.caption(
            f"Account: {account_type} | Tax-Loss Harvesting Eligibility Flag: "
            f"{'Eligible (Non-Registered)' if res['tlh_eligible'] else 'Not Applicable (Registered/Tax-Advantaged)'}"
        )

with tab_batch:
    st.subheader("Sample Dataset Evaluation (sample_scenarios.csv)")
    summary_rows = []
    for _, row in sample_df.iterrows():
        rec = row.to_dict()
        errs = validate_inputs(rec)
        if errs:
            summary_rows.append({
                "Scenario ID": rec["scenario_id"],
                "Theme": rec["portfolio_theme"],
                "Deposit ($)": rec["deposit_amount"],
                "Outcome": "BLOCKED",
                "Risk Score": "-",
                "Category": "-",
                "Equity %": "-",
                "Review Flag": "; ".join(errs),
            })
        else:
            out = score_profile(rec)
            summary_rows.append({
                "Scenario ID": rec["scenario_id"],
                "Theme": rec["portfolio_theme"],
                "Deposit ($)": rec["deposit_amount"],
                "Outcome": "APPROVED",
                "Risk Score": f"{out['risk_score']}/10",
                "Category": out["category"],
                "Equity %": f"{out['equity_pct']}%",
                "Review Flag": "Human Review" if out["human_review"] else "None",
            })
    st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)
