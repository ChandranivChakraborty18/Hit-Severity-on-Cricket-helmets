# loads the model trained in colab and scores the hits saved in data/hits.csv
import joblib
import pandas as pd

saved = joblib.load("helmet_model.joblib")
scaler = saved["scaler"]
model = saved["model"]
features = saved["features"]

df = pd.read_csv("data/hits.csv")

X = scaler.transform(df[features])
df["score"] = -model.decision_function(X)     # higher = more unusual, cut-off is 0

df["verdict"] = "light"
df.loc[df["score"] > 0, "verdict"] = "STRONG"

print(df[["hit_id", "throw_tag", "peak_acc_g", "score", "verdict"]].tail(20))
print(df["verdict"].value_counts())
