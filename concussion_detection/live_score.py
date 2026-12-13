# live_score.py - hit the helmet with the ball and see light or STRONG on the screen
# Needs helmet_model.joblib (from Colab) in the same folder as this file.
#
# Run:  python live_score.py
# Stop: press Ctrl+C
import joblib
import pandas as pd

from collect_data import connect_to_helmet, read_one_hit, calculate_features

# load the model that was trained in Colab
try:
    saved = joblib.load("helmet_model.joblib")
except FileNotFoundError:
    print("helmet_model.joblib not found. Download it from Colab and keep it next to this file.")
    raise SystemExit

scaler = saved["scaler"]
model = saved["model"]
feature_names = saved["features"]

# connect to the helmet (laptop must be on the helmet-esp32 Wi-Fi)
try:
    helmet = connect_to_helmet()
except OSError as error:
    print("Could not connect to the helmet:", error)
    print("Check the power, and check that the laptop is on the helmet-esp32 Wi-Fi.")
    raise SystemExit

print("Ready. Hit the helmet. Press Ctrl+C when you are finished.")
print()

hit_number = 1
light_count = 0
strong_count = 0

try:
    while True:
        rows = read_one_hit(helmet)
        if rows is None:
            continue

        # the same 6 numbers that the model was trained on
        features = calculate_features(rows)

        # scale them and ask the model for a score (higher = more unusual)
        new_hit = pd.DataFrame([features])
        scaled = scaler.transform(new_hit[feature_names])
        score = -model.decision_function(scaled)[0]

        if score > 0:
            verdict = "STRONG"
            strong_count = strong_count + 1
        else:
            verdict = "light"
            light_count = light_count + 1

        print("Hit " + str(hit_number))
        print("  peak_acc_g    =", features["peak_acc_g"])
        print("  peak_gyro_dps =", features["peak_gyro_dps"])
        print("  score         =", round(score, 3))
        print("  RESULT        =", verdict)
        if features["time_at_max_ms"] > 0:
            print("  note: the sensor reached its 16 g limit, so the hit may be even harder.")
        print("  so far: " + str(light_count) + " light, " + str(strong_count) + " STRONG")
        print()

        hit_number = hit_number + 1

except KeyboardInterrupt:
    print("Stopped.")
    print("Total: " + str(light_count) + " light, " + str(strong_count) + " STRONG")
except ConnectionError:
    print("Helmet disconnected. Check its power and the Wi-Fi, then start again.")
