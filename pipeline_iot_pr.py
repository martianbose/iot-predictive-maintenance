import sqlite3
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, f1_score, roc_auc_score
from sklearn.model_selection import TimeSeriesSplit

# 1. Synthesize Sample Telemetry Data
np.random.seed(42)
dates = pd.date_range(start="2026-09-01", periods=336, freq="h")
machines = ["Machine_A", "Machine_B", "Machine_C"]

data = []
for m in machines:
    temp = 65 + 10 * np.sin(np.linspace(0, 6 * np.pi, 336)) + np.random.normal(0, 2, 336)
    vib = 2.5 + 0.5 * np.cos(np.linspace(0, 6 * np.pi, 336)) + np.random.normal(0, 0.3, 336)
    op_hours = np.arange(1, 337)
    
    # Introduce random missingness (NaN in 5% of vibration entries)
    vib[np.random.choice(336, 17)] = np.nan
    
    # Inject sporadic extreme outliers in temperature (> 200°C)
    outlier_indices = np.random.choice(336, 5, replace=False)
    temp[outlier_indices] = np.random.uniform(205, 250, 5)
    
    failures = ((temp > 73) & (vib > 2.8)).astype(int)
    
    for d, t, v, h, f in zip(dates, temp, vib, op_hours, failures):
        data.append({
            "timestamp": d, 
            "machine_id": m, 
            "temperature_c": t, 
            "vibration_hz": v, 
            "operating_hours": h, 
            "failure_event": f
        })

df = pd.DataFrame(data)

# --- PHASE A: CLEANING & FEATURE ENGINEERING ---

# 1. Handle unphysical outliers and missing values dynamically
df.loc[df["temperature_c"] > 200, "temperature_c"] = np.nan

df["vibration_hz"] = df.groupby("machine_id")["vibration_hz"].transform(
    lambda x: x.interpolate(method="linear").ffill().bfill()
)
df["temperature_c"] = df.groupby("machine_id")["temperature_c"].transform(
    lambda x: x.interpolate(method="linear").ffill().bfill()
)

# 2. Feature Engineering: Rolling metrics, Thermal Stress Index, and lags
df = df.sort_values(["machine_id", "timestamp"])
df["vibration_roll_avg_6h"] = df.groupby("machine_id")["vibration_hz"].transform(lambda x: x.rolling(6, min_periods=1).mean())
df["vibration_roll_std_6h"] = df.groupby("machine_id")["vibration_hz"].transform(lambda x: x.rolling(6, min_periods=1).std()).fillna(0)

df["temp_roll_avg_6h"] = df.groupby("machine_id")["temperature_c"].transform(lambda x: x.rolling(6, min_periods=1).mean())
df["temp_roll_std_6h"] = df.groupby("machine_id")["temperature_c"].transform(lambda x: x.rolling(6, min_periods=1).std()).fillna(0)

df["thermal_stress_index"] = df["temperature_c"] * (df["operating_hours"] / 1000.0)

df["vibration_lag_1h"] = df.groupby("machine_id")["vibration_hz"].shift(1).bfill()
df["vibration_lag_3h"] = df.groupby("machine_id")["vibration_hz"].shift(3).bfill()

# 3. Predictive Analytics: Model Training via TimeSeriesSplit
features = [
    "vibration_hz", "temperature_c", "operating_hours", 
    "vibration_roll_avg_6h", "vibration_roll_std_6h", 
    "temp_roll_avg_6h", "temp_roll_std_6h", 
    "thermal_stress_index", "vibration_lag_1h", "vibration_lag_3h"
]

X = df[features]
y = df["failure_event"]

tscv = TimeSeriesSplit(n_splits=5)
model = RandomForestClassifier(n_estimators=100, random_state=42)

for train_idx, test_idx in tscv.split(X):
    X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
    y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]
    model.fit(X_train, y_train)

df["predicted_failure_prob"] = model.predict_proba(X)[:, 1]
y_pred = model.predict(X)

print("--- MODEL EVALUATION METRICS ---")
print("F1-Score:", f1_score(y, y_pred))
print("ROC-AUC:", roc_auc_score(y, df["predicted_failure_prob"]))


# --- PHASE B: SQL DATABASE INTEGRATION ---
conn = sqlite3.connect("factory_telemetry.db")
cursor = conn.cursor()

cursor.executescript("""
DROP TABLE IF EXISTS sensor_logs;
DROP TABLE IF EXISTS machines;

CREATE TABLE machines (
    machine_id TEXT PRIMARY KEY,
    machine_name TEXT NOT NULL,
    installation_date TEXT NOT NULL,
    location TEXT NOT NULL
);

CREATE TABLE sensor_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    machine_id TEXT NOT NULL,
    vibration_hz REAL,
    temperature_c REAL,
    thermal_stress_index REAL,
    predicted_failure_prob REAL,
    FOREIGN KEY (machine_id) REFERENCES machines(machine_id)
);
""")

machines_metadata = [
    ("Machine_A", "Industrial Lathe Alpha", "2024-01-15", "Plant Floor 1 - Sector A"),
    ("Machine_B", "Precision Milling Beta", "2024-03-20", "Plant Floor 1 - Sector B"),
    ("Machine_C", "Heavy Press Gamma", "2023-11-10", "Plant Floor 2 - Sector C")
]
cursor.executemany("INSERT INTO machines VALUES (?, ?, ?, ?);", machines_metadata)

logs_to_insert = df[[
    "timestamp", "machine_id", "vibration_hz", 
    "temperature_c", "thermal_stress_index", "predicted_failure_prob"
]].copy()
logs_to_insert["timestamp"] = logs_to_insert["timestamp"].astype(str)

logs_to_insert.to_sql("sensor_logs", conn, if_exists="append", index=False)
conn.commit()
conn.close()

print("Pipeline execution complete. Database 'factory_telemetry.db' generated successfully.")