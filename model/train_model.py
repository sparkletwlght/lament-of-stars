from collections.abc import Sequence
from pathlib import Path

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

if __package__:
  from .matching_features import FEATURE_COLUMNS
else:
  from matching_features import FEATURE_COLUMNS

WORKSPACE = Path(__file__).resolve().parent


def preprocess_data(csv_path: Path, feature_columns: Sequence[str]):
  """1. Pra-Pemrosesan: load, validasi, split stratified, dan siapkan scaler."""
  df = pd.read_csv(csv_path)
  expected_columns = set(feature_columns) | {"is_match"}
  if df.columns.duplicated().any() or set(df.columns) != expected_columns:
    raise ValueError(
        "Dataset v2 harus berisi tepat fitur "
        f"{list(feature_columns)} dan label is_match; didapat {list(df.columns)}."
    )

  X = df.loc[:, feature_columns].apply(pd.to_numeric, errors="raise")
  y = pd.to_numeric(df["is_match"], errors="raise")

  if X.isna().any().any() or y.isna().any():
    raise ValueError("Dataset v2 tidak boleh memiliki nilai kosong.")
  if not set(y.unique()).issubset({0, 1}):
    raise ValueError("Label is_match harus hanya berisi 0 atau 1.")
  for column in feature_columns[:4]:
    if not X[column].between(1, 10).all():
      raise ValueError(f"Fitur {column} harus berada pada rentang 1-10.")
  if not X["matrix_diff"].between(0, 9).all():
    raise ValueError("Fitur matrix_diff harus berada pada rentang 0-9.")
  for column in feature_columns[5:]:
    if not X[column].between(0, 1).all():
      raise ValueError(f"Fitur {column} harus berada pada rentang 0-1.")

  X_train, X_test, y_train, y_test = train_test_split(
      X, y, test_size=0.2, random_state=42, stratify=y
  )

  # StandardScaler dipasang di pipeline; fitting scaler dilakukan saat train_model()
  # agar parameter scaling hanya dihitung dari X_train (bebas data leakage).
  scaler = StandardScaler()

  print("\n=== 1. PRA-PEMROSESAN ===")
  print(f"Total data valid  : {len(df)} baris")
  print(f"Data latih (train): {len(X_train)} baris ({len(X_train)/len(df):.0%})")
  print(f"Data uji (test)   : {len(X_test)} baris ({len(X_test)/len(df):.0%})")
  print("Scaling           : StandardScaler (fit pada data latih saja)")

  return X_train, X_test, y_train, y_test, scaler


def train_model(X_train: pd.DataFrame, y_train: pd.Series, scaler: StandardScaler):
  """2. Pelatihan Model: latih pipeline pada data latih & ambil bobot fitur."""
  print("\n=== 2. PELATIHAN MODEL ===")
  model = make_pipeline(
      scaler, LogisticRegression(C=1.0, random_state=42)
  )
  model.fit(X_train, y_train)

  coefs = model.named_steps["logisticregression"].coef_[0]
  feat_df = (
      pd.DataFrame({
          "Feature": X_train.columns,
          "Coef_Std": coefs,
          "Abs_Impact": np.abs(coefs),
      })
      .sort_values("Abs_Impact", ascending=False)
      .drop(columns=["Abs_Impact"])
      .reset_index(drop=True)
  )
  feat_df["Coef_Std"] = feat_df["Coef_Std"].map(lambda v: round(v, 4))

  print("Status            : Pelatihan selesai (StandardScaler + LogisticRegression).")
  print("\n=== BOBOT FITUR HASIL PELATIHAN ===")
  print(feat_df.to_string(index=False))

  return model, feat_df


def evaluate_model(
    model,
    X_test: pd.DataFrame,
    y_test: pd.Series,
    feat_df: pd.DataFrame,
    output_dir: Path,
):
  """3. Pengujian Model: evaluasi pada data uji, cetak laporan, simpan artefak."""
  print("\n=== 3. PENGUJIAN MODEL (DATA TEST) ===")
  preds = model.predict(X_test)
  probs = model.predict_proba(X_test)[:, 1]

  metrics_df = pd.DataFrame({
      "Metric": ["Accuracy", "Precision", "Recall", "F1-Score", "ROC-AUC"],
      "Score": [
          accuracy_score(y_test, preds),
          precision_score(y_test, preds),
          recall_score(y_test, preds),
          f1_score(y_test, preds),
          roc_auc_score(y_test, probs),
      ],
  })
  metrics_df["Score"] = metrics_df["Score"].map(lambda v: round(v, 4))

  print("\n=== TABEL METRIK EVALUASI ===")
  print(metrics_df.to_string(index=False))

  print("\n=== CLASSIFICATION REPORT ===")
  print(classification_report(y_test, preds, digits=4))

  joblib.dump(model, output_dir / "destiny_match_model.joblib")
  print(f"Model disimpan ke : {output_dir / 'destiny_match_model.joblib'}")

  plt.style.use("dark_background")
  fig, axes = plt.subplots(1, 3, figsize=(16, 4.8), dpi=150)
  fig.patch.set_facecolor("#12091c")

  cm = confusion_matrix(y_test, preds)
  axes[0].imshow(cm, cmap="magma")
  axes[0].set_title(
      "Confusion Matrix (Test Set)", color="#f5d08a", fontsize=11, pad=10
  )
  axes[0].set_xticks([0, 1])
  axes[0].set_yticks([0, 1])
  axes[0].set_xticklabels(["Pred 0", "Pred 1"], color="#e5e7eb")
  axes[0].set_yticklabels(["Actual 0", "Actual 1"], color="#e5e7eb")
  for i in range(cm.shape[0]):
    for j in range(cm.shape[1]):
      axes[0].text(
          j,
          i,
          str(cm[i, j]),
          ha="center",
          va="center",
          color="#ffffff",
          fontsize=12,
          fontweight="bold",
      )

  fpr, tpr, _ = roc_curve(y_test, probs)
  auc_val = roc_auc_score(y_test, probs)
  axes[1].plot(fpr, tpr, color="#f59e0b", lw=2.2, label=f"ROC-AUC = {auc_val:.3f}")
  axes[1].plot(
      [0, 1], [0, 1], color="#6b7280", linestyle="--", lw=1.2, label="Random"
  )
  axes[1].set_title("ROC Curve", color="#f5d08a", fontsize=11, pad=10)
  axes[1].set_xlabel("False Positive Rate", color="#d1d5db")
  axes[1].set_ylabel("True Positive Rate", color="#d1d5db")
  axes[1].legend(
      loc="lower right", frameon=True, facecolor="#1e102e", edgecolor="#4b5563"
  )
  axes[1].grid(alpha=0.2)

  colors_bar = ["#f43f5e" if c < 0 else "#fbbf24" for c in feat_df["Coef_Std"]]
  y_pos = np.arange(len(feat_df))
  axes[2].barh(y_pos, feat_df["Coef_Std"], color=colors_bar)
  axes[2].axvline(0, color="#9ca3af", lw=1)
  axes[2].set_yticks(y_pos)
  axes[2].set_yticklabels(feat_df["Feature"], color="#e5e7eb", fontsize=9)
  axes[2].invert_yaxis()
  axes[2].set_title(
      "Feature Weights (Log-Odds)", color="#f5d08a", fontsize=11, pad=10
  )
  axes[2].set_xlabel("Standardized Coefficient", color="#d1d5db")
  axes[2].grid(axis="x", alpha=0.2)

  plt.tight_layout()
  plt.savefig(
      output_dir / "training_evaluation_report.png",
      dpi=150,
      facecolor=fig.get_facecolor(),
  )
  plt.close()
  print(f"Gambar disimpan ke : {output_dir / 'training_evaluation_report.png'}")


def main():
  X_train, X_test, y_train, y_test, scaler = preprocess_data(
      WORKSPACE / "lament_of_stars_dataset_v2.csv", FEATURE_COLUMNS
  )
  model, feat_df = train_model(X_train, y_train, scaler)
  evaluate_model(model, X_test, y_test, feat_df, WORKSPACE)


if __name__ == "__main__":
  main()