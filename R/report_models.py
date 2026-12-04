"""Fit and evaluate the gold-direction models for the R Markdown report.

Uses the existing processed data directly. No cleaning, scaling, date adjustment,
random split, or test-driven parameter search is performed.
"""
from pathlib import Path
from time import perf_counter
from datetime import datetime, timezone
from importlib.metadata import version
from itertools import product
import hashlib
import json

import numpy as np
import pandas as pd
import statsmodels.api as sm
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score, balanced_accuracy_score, precision_score, recall_score,
    f1_score, roc_auc_score, log_loss, confusion_matrix,
)
import xgboost as xgb
from global_indices import (
    GOLD_FEATURES, MACRO_FEATURES, BASE_FEATURES, EQUITY_RETURNS, EQUITY_DISPERSION,
    LAG1_GLOBAL_FEATURES, FULL_GLOBAL_FEATURES, CORRELATION_THRESHOLD, screen_global_features,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "R/report_outputs"
OUT.mkdir(parents=True, exist_ok=True)
SEED, THRESHOLD = 42, 0.5
started = perf_counter()
paths = {
    "train": ROOT / "data/processed/training_set/combined_returns.csv",
    "valid": ROOT / "data/processed/validating_set/combined_returns.csv",
    "test": ROOT / "data/processed/testing_set/combined_returns.csv",
}
data = {name: pd.read_csv(path) for name, path in paths.items()}
# The original return is used only to create the binary outcome.
y = {name: (df["target_return"] > 0).astype(int) for name, df in data.items()}
assert data["train"].day.max() < data["valid"].day.min()
assert data["valid"].day.max() < data["test"].day.min()

global_features, correlations, excluded = screen_global_features(data["train"])
model_names = {
    "prior": "Training-prior baseline", "gold": "Gold History",
    "macro": "Gold + Macro", "global_lag1": "Global Logistic (lag 1)",
    "global_full": "Global Logistic (full)",
    "global": "Global Logistic (screened)",
    "l1": "L1 global logistic", "l2": "L2 global logistic", "xgb_original": "Untuned global XGBoost",
    "xgb": "Tuned global XGBoost",
}
forecasts, specifications, coefficients = {}, [], []
training_prior = float(y["train"].mean())
forecasts["prior"] = lambda frame: np.full(len(frame), training_prior)
specifications.append({"id": "prior", "model": model_names["prior"], "features": 0,
                       "setting": "Training up-frequency; fixed threshold 0.5"})

# Compare both global models with the same unpenalized gold and macro baselines.
for key, columns in (("gold", GOLD_FEATURES), ("macro", BASE_FEATURES),
                     ("global_lag1", LAG1_GLOBAL_FEATURES),
                     ("global_full", FULL_GLOBAL_FEATURES), ("global", global_features)):
    X = sm.add_constant(data["train"][columns], has_constant="add")
    fitted = sm.Logit(y["train"], X).fit(disp=False, maxiter=1000)
    assert fitted.mle_retvals["converged"]
    forecasts[key] = lambda frame, fitted=fitted, columns=columns: np.asarray(
        fitted.predict(sm.add_constant(frame[columns], has_constant="add"))
    )
    specifications.append({"id": key, "model": model_names[key], "features": len(columns),
                           "setting": "Unpenalized logistic regression"})
    coefficients.extend({"model": model_names[key], "term": term, "coefficient": float(value)}
                        for term, value in fitted.params.items())

# The validation set selects C; no test labels enter this loop.
C_trials, selected_C = [], []
for key, ratio, solver in (("l1", 1.0, "liblinear"), ("l2", 0.0, "newton-cholesky")):
    best_loss, best_model, best_C = np.inf, None, None
    for C in np.logspace(-3, 3, 10):
        # liblinear converges on the original scales. Its larger intercept scale
        # reduces the penalty applied to the intercept.
        options = {"intercept_scaling": 100} if key == "l1" else {}
        candidate = LogisticRegression(
            C=float(C), l1_ratio=ratio, solver=solver,
            max_iter=50000, tol=1e-6, random_state=SEED, **options,
        ).fit(data["train"][global_features], y["train"])
        assert candidate.n_iter_.max() < candidate.max_iter, "Logistic solver did not converge."
        probability = candidate.predict_proba(data["valid"][global_features])[:, 1]
        loss = log_loss(y["valid"], probability, labels=[0, 1])
        C_trials.append({"model": model_names[key], "C": float(C), "validation_LogLoss": loss})
        if loss < best_loss:
            best_loss, best_model, best_C = loss, candidate, float(C)
    forecasts[key] = lambda frame, fitted=best_model: fitted.predict_proba(frame[global_features])[:, 1]
    specifications.append({"id": key, "model": model_names[key], "features": len(global_features),
                           "setting": f"C={best_C:.6g}; selected by validation LogLoss"})
    selected_C.append({
        "id": key, "model": model_names[key], "C": best_C,
        "solver": solver, "validation_LogLoss": best_loss,
        "nonzero_features": int(np.count_nonzero(best_model.coef_)),
    })
    coefficients.extend({"model": model_names[key], "term": term, "coefficient": float(value)}
                        for term, value in zip(["const"] + global_features,
                                               np.r_[best_model.intercept_, best_model.coef_[0]]))

# Use the same global inputs as the logistic models and select on validation.
xgb_defaults = {
    "n_estimators": 1000, "learning_rate": 0.03, "max_depth": 2,
    "min_child_weight": 1, "subsample": 1.0, "colsample_bytree": 1.0,
    "early_stopping_rounds": 50, "reg_alpha": 0.0, "reg_lambda": 0.0,
    "gamma": 0.0, "objective": "binary:logistic", "eval_metric": "logloss",
    "base_score": training_prior, "tree_method": "hist", "random_state": SEED, "n_jobs": 1,
}
X_train, X_valid = data["train"][global_features], data["valid"][global_features]
xgb_trials = []
best_trial = None
for depth, rate, child_weight in product((1, 2, 3), (0.01, 0.03, 0.05), (1, 5, 10)):
    params = {**xgb_defaults, "max_depth": depth, "learning_rate": rate,
              "min_child_weight": child_weight}
    candidate = xgb.XGBClassifier(**params).fit(
        X_train, y["train"], eval_set=[(X_train, y["train"]), (X_valid, y["valid"])],
        verbose=False,
    )
    rounds = int(candidate.best_iteration) + 1
    probability = candidate.predict_proba(X_valid, iteration_range=(0, rounds))[:, 1]
    loss = log_loss(y["valid"], probability, labels=[0, 1])
    is_original = (depth, rate, child_weight) == (2, 0.03, 1)
    trial = {"max_depth": depth, "learning_rate": rate, "min_child_weight": child_weight,
             "best_rounds": rounds, "validation_LogLoss": loss, "original": is_original}
    xgb_trials.append(trial)
    # Ties favor a shallower tree, fewer rounds and then a larger minimum child weight.
    rank = (loss, depth, rounds, -child_weight, rate)
    if best_trial is None or rank < best_rank:
        best_trial, best_rank = trial, rank
        xgb_model, xgb_params, best_rounds = candidate, params, rounds
    if is_original:
        original_model, original_trial = candidate, trial

for key, fitted, trial in (("xgb_original", original_model, original_trial),
                            ("xgb", xgb_model, best_trial)):
    rounds = trial["best_rounds"]
    forecasts[key] = lambda frame, fitted=fitted, rounds=rounds: fitted.predict_proba(
        frame[global_features], iteration_range=(0, rounds)
    )[:, 1]
    specifications.append({
        "id": key, "model": model_names[key], "features": len(global_features),
        "setting": (f"Depth {trial['max_depth']}, learning rate {trial['learning_rate']}, "
                    f"child weight {trial['min_child_weight']}, {rounds} rounds"),
    })

rows, count_rows, prediction_tables = [], [], {}
for split in ("valid", "test"):
    frame, actual = data[split], y[split]
    predictions = pd.DataFrame({"day": frame.day, "actual_up": actual})
    for key, predict in forecasts.items():
        probability = np.asarray(predict(frame))
        predicted = (probability >= THRESHOLD).astype(int)
        assert np.isfinite(probability).all() and ((0 <= probability) & (probability <= 1)).all()
        predictions[f"{key}_prob_up"] = probability
        predictions[f"{key}_predicted_up"] = predicted
        tn, fp, fn, tp = confusion_matrix(actual, predicted, labels=[0, 1]).ravel()
        count_rows.append({"split": split, "id": key, "model": model_names[key],
                           "TN": tn, "FP": fp, "FN": fn, "TP": tp})
        rows.append({
            "split": split, "id": key, "model": model_names[key],
            "Accuracy": accuracy_score(actual, predicted),
            "Balanced_accuracy": balanced_accuracy_score(actual, predicted),
            "Precision_up": precision_score(actual, predicted, zero_division=0),
            "Recall_up": recall_score(actual, predicted, zero_division=0),
            "F1_up": f1_score(actual, predicted, zero_division=0),
            "ROC_AUC": roc_auc_score(actual, probability),
            "LogLoss": log_loss(actual, probability, labels=[0, 1]),
            "Predicted_up_share": float(predicted.mean()),
        })
    prediction_tables[split] = predictions
    predictions.to_csv(OUT / f"{split}_predictions.csv", index=False)

pd.DataFrame(rows).to_csv(OUT / "metrics.csv", index=False)
pd.DataFrame(specifications).to_csv(OUT / "model_settings.csv", index=False)
pd.DataFrame(C_trials).to_csv(OUT / "validation_C_trials.csv", index=False)
pd.DataFrame(selected_C).to_csv(OUT / "selected_C.csv", index=False)
pd.DataFrame(xgb_trials).to_csv(OUT / "validation_xgb_trials.csv", index=False)
pd.DataFrame(count_rows).to_csv(OUT / "confusion_counts.csv", index=False)
pd.DataFrame(coefficients).to_csv(OUT / "logistic_coefficients.csv", index=False)
# Record all candidates and mark which columns the screened models receive.
pd.DataFrame([{"group": group, "feature": feature, "retained": feature in global_features}
              for group, features in (("Gold", GOLD_FEATURES), ("Macro", MACRO_FEATURES),
                                      ("Equity returns", EQUITY_RETURNS),
                                      ("Equity volatility", EQUITY_DISPERSION))
              for feature in features]).to_csv(OUT / "global_features.csv", index=False)
correlations.to_csv(OUT / "feature_correlations.csv", index_label="feature")
excluded.to_csv(OUT / "correlation_exclusions.csv", index=False)
coverage = pd.DataFrame([
    {"split": split, "rows": len(frame), "first_day": frame.day.min(), "last_day": frame.day.max(),
     "up_count": int(y[split].sum()), "up_share": float(y[split].mean()),
     "flat_count": int((frame.target_return == 0).sum())}
    for split, frame in data.items()
])
coverage.to_csv(OUT / "sample_coverage.csv", index=False)
history = xgb_model.evals_result()
pd.DataFrame({"round": np.arange(1, len(history["validation_0"]["logloss"]) + 1),
              "train_LogLoss": history["validation_0"]["logloss"],
              "valid_LogLoss": history["validation_1"]["logloss"]}).to_csv(OUT / "xgb_learning_curve.csv", index=False)
pd.DataFrame(confusion_matrix(y["test"], prediction_tables["test"].xgb_predicted_up, labels=[0, 1]),
             index=["Actual down/flat", "Actual up"],
             columns=["Predicted down/flat", "Predicted up"]).to_csv(OUT / "xgb_confusion.csv")
xgb_model.save_model(OUT / "xgb_classifier.json")
metadata = {
    "executed_at_utc": datetime.now(timezone.utc).isoformat(),
    "seed": SEED, "threshold": THRESHOLD, "best_rounds": best_rounds,
    "versions": {p: version(p) for p in ("numpy", "pandas", "scipy", "scikit-learn", "statsmodels", "xgboost")},
    "xgboost_parameters": xgb_params,
    "global_features": global_features,
    "full_global_features": FULL_GLOBAL_FEATURES,
    "correlation_threshold": CORRELATION_THRESHOLD,
    "xgboost_original": original_trial, "xgboost_selected": best_trial,
    "xgboost_selection": "Minimum validation LogLoss across a fixed 27-setting grid.",
    "target_rule": "1 if next-observation gold log return > 0 else 0; flat remains in class 0",
    "input_files": {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths.values()},
    "elapsed_seconds": perf_counter() - started, "external_api_cost": 0,
    "test_status": "Previously inspected period; exploratory re-evaluation, not a fresh holdout.",
}
(OUT / "run_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
print(f"Report models reproduced: {len(forecasts)} pipelines; XGBoost best rounds={best_rounds}.")
