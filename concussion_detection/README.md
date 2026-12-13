# Cricket Helmet Hit-Severity Monitor

A low-cost helmet logger (ESP32 + MPU6050) that records real hits and uses unsupervised machine learning to say whether a hit was **light** or **STRONG**.

This measures **hit severity**. It is **not a medical device** and it does **not detect concussion**. All tests used a sandbag as the head. Never test it on a person's head.

![Helmet setup](images/helmet_setup.png)

## What is in this folder

| File | What it does |
|---|---|
| `firmware/helmet_logger_wifi/helmet_logger_wifi.ino` | Runs on the ESP32. Senses hits and sends them over its own Wi-Fi. |
| `collect_data.py` | Runs on the laptop. Turns each hit into 6 numbers and saves it in `data/hits.csv`. |
| `data/hits.csv` | The 240 real hits (80 soft, 80 medium, 80 hard). |
| `Helmet_Hit_Severity.ipynb` | Colab notebook. Trains the model once and saves `helmet_model.joblib`. |
| `helmet_model.joblib` | The trained model (already included). |
| `live_score.py` | Hit the helmet and see light or STRONG on the screen. |
| `use_model.py` | Scores the hits already saved in `data/hits.csv`. |
| `report/` | The project report (Word file). |

## Quick start

1. Install the libraries: `pip install -r requirements.txt`
2. Score the saved hits (no helmet needed): `python use_model.py`
3. Live scoring with the helmet:
   - Upload `firmware/helmet_logger_wifi/helmet_logger_wifi.ino` to the ESP32 with the Arduino IDE.
   - Power the ESP32 with a power bank.
   - Join the laptop to the `helmet-esp32` Wi-Fi. The password is set in the `.ino` file.
   - Run `python live_score.py`, then hit the helmet. Press Ctrl+C to stop.

To collect more hits instead, run `python collect_data.py`. It asks for a strength tag and a side after each hit.

## Wiring

| MPU6050 | ESP32 |
|---|---|
| VCC | 3V3 |
| GND | GND |
| SCL | GPIO22 |
| SDA | GPIO21 |

## How it works

1. The ESP32 reads the sensor 1000 times per second. A hit starts at 2 g. It keeps 20 readings before and 100 after, 120 rows per hit.
2. Each hit becomes 6 numbers: `peak_acc_g`, `duration_ms`, `energy_g_ms`, `time_at_max_ms`, `peak_gyro_dps`, `jerk_g_per_ms`.
3. An Isolation Forest is trained on soft hits only. A hit that looks unusual compared with soft hits gets a high score and is called STRONG.
4. K-Means (no tags) is used to check how many natural groups the hits form.

The strength tags (soft, medium, hard) are never used to train. They are only an answer key to check the results.

## Results

| Check | Result |
|---|---|
| Soft vs medium + hard (AUC, mean of 20 splits) | 0.89 |
| Soft vs hard | 0.94 |
| Soft vs medium | 0.84 |
| Medium vs hard | 0.69 (close to a coin flip) |
| K-Means groups (silhouette) | 2 groups, 0.61 |

## Limits

- The sensor stops at 16 g. 144 of 237 hits touched that limit, so medium and hard hits cannot be told apart.
- Only 20 soft hits were kept aside for checking, so the numbers move a little between splits.
- The tags are how hard the ball was thrown, not a measured force. One helmet, one sensor position, a sandbag, hand throws.
- `live_score.py` was tested with a simulated helmet. Testing with real throws is the next step.

## Notes

- `helmet_model.joblib` was saved with scikit-learn 1.9.1. If you see a version warning, run the Colab notebook again (upload `data/hits.csv`, Run all) and replace the file.
- Python 3.9 or newer is recommended.
