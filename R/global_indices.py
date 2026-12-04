"""Predictor groups and training-only correlation screening for the gold models."""

import pandas as pd

GOLD_FEATURES = ["lag_1_gold", "lag_2_gold", "lag_3_gold", "lag_5_gold"]
MACRO_FEATURES = ["DGS10", "DGS2", "DXY", "VIX"]
BASE_FEATURES = GOLD_FEATURES + MACRO_FEATURES
CORRELATION_THRESHOLD = 0.85

# Consider recent returns first and keep the broad US index ahead of Nasdaq-100.
MARKETS = ("sp500", "stoxx600", "nikkei", "csi", "hsi", "nasdaq")
EQUITY_RETURNS = [f"lag_{lag}_{market}" for lag in (1, 2, 3, 5) for market in MARKETS]
EQUITY_DISPERSION = [f"{market}_past_volatility" for market in MARKETS]
LAG1_GLOBAL_FEATURES = BASE_FEATURES + [f"lag_1_{market}" for market in MARKETS]
FULL_GLOBAL_FEATURES = BASE_FEATURES + EQUITY_RETURNS + EQUITY_DISPERSION


def screen_global_features(train):
    """Keep the baseline and screen each equity column against retained columns."""
    correlations = train[FULL_GLOBAL_FEATURES].corr(method="pearson")
    retained = BASE_FEATURES.copy()
    dropped = []
    for feature in EQUITY_RETURNS + EQUITY_DISPERSION:
        relationships = correlations.loc[feature, retained]
        matched = relationships.abs().idxmax()
        coefficient = float(relationships[matched])
        if abs(coefficient) >= CORRELATION_THRESHOLD:
            dropped.append({"excluded": feature, "retained": matched,
                            "correlation": coefficient})
        else:
            retained.append(feature)
    excluded = pd.DataFrame(dropped, columns=["excluded", "retained", "correlation"])
    return retained, correlations, excluded
