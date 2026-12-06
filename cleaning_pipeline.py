"""Reusable cleaning pipeline for the mobile money agent network extract.

Usage
-----
    import pandas as pd
    from cleaning_pipeline import clean_agent_data, audit_raw_data

    txns = pd.read_csv("agent_transactions.csv")
    agents = pd.read_csv("agents.csv")
    clean_df, log = clean_agent_data(txns, agents)

Every rule is applied in code. Nothing is keyed to a row number and nothing
is edited by hand, so next week's extract can be cleaned with the same call.
"""

import numpy as np
import pandas as pd

CANONICAL_TYPES = {"deposit": "Deposit", "withdrawal": "Withdrawal"}


def _iqr_fences(values, k=1.5):
    """Return the (lower, upper) Tukey fences for a numeric Series."""
    q1, q3 = values.quantile([0.25, 0.75])
    iqr = q3 - q1
    return q1 - k * iqr, q3 + k * iqr


def audit_raw_data(txns, agents, raw_amount_text=None):
    """Build the data-quality audit table for the raw extract.

    Parameters
    ----------
    txns, agents : DataFrames exactly as loaded from the CSV files.
    raw_amount_text : optional Series of the amount column read with
        ``keep_default_na=False``. When given, blank amounts and the literal
        text "N/A" are counted separately (pandas reads both as NaN).

    Returns
    -------
    DataFrame with columns issue, dimension, column, rows_affected.
    Counts are on the raw rows, duplicates included.
    """
    rows = []

    def add(issue, dimension, column, count):
        rows.append({"issue": issue, "dimension": dimension,
                     "column": column, "rows_affected": int(count)})

    # Completeness
    if raw_amount_text is not None:
        text = raw_amount_text.astype("string").str.strip()
        add("Amount is blank (missing)", "Completeness", "amount",
            (text == "").sum())
        add("Amount is the text 'N/A' (read by pandas as missing)",
            "Completeness", "amount", (text.str.upper() == "N/A").sum())
    add("Amount missing after load (blank or 'N/A', total)",
        "Completeness", "amount", txns["amount"].isna().sum())

    # Uniqueness
    full_dupes = txns.duplicated().sum()
    key_dupes = txns["txn_id"].duplicated().sum()
    add("Exact duplicate rows (every column identical)",
        "Uniqueness", "all columns", full_dupes)
    add("Repeated txn_id (extra copies of a transaction)",
        "Uniqueness", "txn_id", key_dupes)
    add("Repeated txn_id where the copies disagree (agent_id differs)",
        "Uniqueness", "txn_id", key_dupes - full_dupes)

    # Consistency
    types = txns["txn_type"].astype("string")
    add("txn_type spelt in 5 variants (case and trailing spaces)",
        "Consistency", "txn_type", (~types.isin(CANONICAL_TYPES.values())).sum())
    add("txn_type has stray leading/trailing whitespace",
        "Consistency", "txn_type", (types != types.str.strip()).sum())
    known = txns["agent_id"].isin(agents["agent_id"])
    add("agent_id not found in the agent register (e.g. AG099)",
        "Consistency", "agent_id", (~known).sum())

    # Validity
    add("txn_date uses YYYY/MM/DD instead of ISO YYYY-MM-DD",
        "Validity", "txn_date", txns["txn_date"].astype("string").str.contains("/").sum())
    amt = pd.to_numeric(txns["amount"], errors="coerce")
    add("Amount zero or negative", "Validity", "amount", (amt <= 0).sum())

    # Accuracy
    lo, hi = _iqr_fences(amt.dropna())
    add(f"Amount above IQR upper fence (KES {hi:,.0f})",
        "Accuracy", "amount", (amt > hi).sum())
    add("Amount is exactly KES 250,000 (suspicious round value)",
        "Accuracy", "amount", (amt == 250000).sum())

    # Timeliness
    dates = pd.to_datetime(txns["txn_date"].astype("string").str.replace("/", "-"),
                           format="%Y-%m-%d", errors="coerce")
    add("txn_date unparseable", "Timeliness", "txn_date", dates.isna().sum())
    onboard = txns["agent_id"].map(
        agents.set_index("agent_id")["onboarded"].pipe(pd.to_datetime))
    add("Transaction dated before the agent was onboarded",
        "Timeliness", "txn_date", (dates < onboard).sum())
    add("Transaction dated after the extract date (future dated)",
        "Timeliness", "txn_date", (dates > pd.Timestamp("2026-04-30")).sum())

    return pd.DataFrame(rows)


def clean_agent_data(txns, agents):
    """Clean the raw transaction extract and merge it with the agent register.

    Rules, applied in this order:
      1. Trim whitespace in ID columns.
      2. Standardise txn_type to exactly "Deposit" or "Withdrawal".
      3. Parse txn_date (handles YYYY/MM/DD) into a proper datetime.
      4. Convert amount to numeric; blanks, "N/A" and any other text become NaN.
      5. Remove duplicate transactions (one row per txn_id). Where copies
         disagree, the copy whose agent is in the register is kept.
      6. Flag outliers with the IQR rule on observed amounts (before filling).
      7. Impute missing amounts with the median amount of the same txn_type
         and set amount_imputed = True. Rows are kept, never dropped.
      8. Left-join the agent register (many_to_one). Transactions whose agent
         is not registered are kept with county "Unknown" and unknown_agent True.

    Parameters
    ----------
    txns : DataFrame
        Raw transactions (txn_id, agent_id, txn_type, amount, txn_date).
    agents : DataFrame
        Agent register (agent_id, county, onboarded).

    Returns
    -------
    (clean_df, log) : tuple
        clean_df is the cleaned and merged DataFrame; log is a list of plain
        English strings describing what each rule changed.
    """
    log = []
    out = txns.copy()
    reg = agents.copy()
    n_raw = len(out)
    log.append(f"Loaded {n_raw} raw transaction rows and {len(reg)} registered agents")

    # 1. Trim IDs
    for col in ["txn_id", "agent_id"]:
        out[col] = out[col].astype("string").str.strip()
    reg["agent_id"] = reg["agent_id"].astype("string").str.strip()
    reg["county"] = reg["county"].astype("string").str.strip().str.title()

    # 2. Consistency: txn_type
    before = out["txn_type"].astype("string")
    out["txn_type"] = before.str.strip().str.lower().map(CANONICAL_TYPES)
    changed = (before != out["txn_type"]).sum()
    unmapped = out["txn_type"].isna().sum()
    log.append(f"Standardised txn_type to 'Deposit'/'Withdrawal': {changed} rows changed, "
               f"{unmapped} rows unmapped")

    # 3. Validity: dates
    raw_dates = out["txn_date"].astype("string").str.strip()
    n_slash = raw_dates.str.contains("/", na=False).sum()
    out["txn_date"] = pd.to_datetime(raw_dates.str.replace("/", "-", regex=False),
                                     format="%Y-%m-%d", errors="coerce")
    log.append(f"Parsed txn_date to datetime: {n_slash} rows used YYYY/MM/DD, "
               f"{out['txn_date'].isna().sum()} rows could not be parsed")

    # 4. Validity: amount
    raw_amount = out["amount"]
    was_missing = raw_amount.isna()
    numeric = pd.to_numeric(
        raw_amount.astype("string").str.replace(",", "", regex=False).str.strip(),
        errors="coerce")
    n_text = (~was_missing & numeric.isna()).sum()
    n_nonpos = (numeric <= 0).sum()
    numeric = numeric.where(numeric > 0)
    out["amount"] = numeric.astype("float64")
    log.append(f"Converted amount to numeric (counts are raw rows, before "
               f"de-duplication): {was_missing.sum()} missing "
               f"(blank or 'N/A'), {n_text} other invalid strings, "
               f"{n_nonpos} zero or negative values set to missing")

    # 5. Uniqueness: one row per txn_id
    known_agent = out["agent_id"].isin(reg["agent_id"])
    n_exact = out.duplicated().sum()
    ordered = (out.assign(_known=known_agent)
                  .sort_values("_known", ascending=False, kind="stable"))
    deduped = ordered.drop_duplicates(subset="txn_id", keep="first")
    out = deduped.drop(columns="_known").sort_index()
    n_dupes = n_raw - len(out)
    log.append(f"Removed {n_dupes} duplicate transactions by txn_id "
               f"({n_exact} exact copies, {n_dupes - n_exact} copies that differed "
               f"only in agent_id; the copy with a registered agent was kept)")

    # 6. Accuracy: IQR outliers on observed amounts (flag before filling)
    lower, upper = _iqr_fences(out["amount"].dropna())
    out["is_outlier"] = (out["amount"] > upper) | (out["amount"] < lower)
    n_250k = (out["amount"] == 250000).sum()
    log.append(f"Flagged {out['is_outlier'].sum()} amounts outside the IQR fences "
               f"(KES {max(lower, 0):,.0f} to {upper:,.0f}); {n_250k} are exactly "
               f"KES 250,000. Outliers are kept and flagged, not deleted")

    # 7. Completeness: impute and flag
    out["amount_imputed"] = out["amount"].isna()
    medians = out.groupby("txn_type")["amount"].median()
    out["amount"] = out["amount"].fillna(out["txn_type"].map(medians))
    med_text = ", ".join(f"{k} KES {v:,.0f}" for k, v in medians.items())
    log.append(f"Imputed {out['amount_imputed'].sum()} missing amounts with the "
               f"median of their txn_type ({med_text}) and set amount_imputed = True")

    # 8. Merge with the register
    n_before = len(out)
    merged = out.merge(reg[["agent_id", "county", "onboarded"]],
                       on="agent_id", how="left", validate="many_to_one")
    merged["unknown_agent"] = merged["county"].isna()
    n_unknown = int(merged["unknown_agent"].sum())
    merged["county"] = merged["county"].fillna("Unknown")
    assert len(merged) == n_before, "Left join changed the row count"
    log.append(f"Left-joined the agent register: {n_before} rows before, "
               f"{len(merged)} after; {n_unknown} transactions reference unknown "
               f"agents and were kept with county 'Unknown' and unknown_agent = True")

    clean_df = merged[["txn_id", "agent_id", "txn_type", "amount", "txn_date",
                       "amount_imputed", "is_outlier", "county", "unknown_agent"]]
    clean_df = clean_df.reset_index(drop=True)
    log.append(f"Final clean table: {len(clean_df)} rows "
               f"(raw {n_raw} minus {n_dupes} duplicates)")
    return clean_df, log
