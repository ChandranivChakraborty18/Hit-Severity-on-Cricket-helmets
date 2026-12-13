"""
collect_data.py - receives hits from the helmet and saves them in data/hits.csv

How to use:
  1. Check the SETTINGS below.
  2. Run:   python collect_data.py
  3. Hit the helmet. The 6 numbers of the hit are printed.
  4. Type the tag (soft / medium / hard / odd) and the direction. The hit is saved.
  5. Hit again. Press Ctrl+C only when you are finished.
"""
import csv
import math
import os
import socket
import time
from datetime import datetime

import serial

# ---------------- SETTINGS ----------------
USE_WIFI = True                  # True = Wi-Fi, False = USB cable
HELMET_ADDRESS = "192.168.4.1"   # used when USE_WIFI is True
HELMET_PORT = 5000               # used when USE_WIFI is True
USB_PORT = "COM3"                # used when USE_WIFI is False
BAUD_RATE = 115200               # speed of the USB cable

SAMPLES_PER_HIT = 120            # same as TOTAL in the ESP32 code (20 before + 100 after)
SAMPLES_BEFORE_HIT = 20          # the first 20 rows were recorded BEFORE the hit
SAVE_FILE = "data/hits.csv"      # the only data file
# ------------------------------------------

# The first row of the CSV file
HEADER = ["hit_id", "data_source", "throw_tag", "direction",
          "peak_acc_g", "duration_ms", "energy_g_ms", "time_at_max_ms",
          "peak_gyro_dps", "jerk_g_per_ms", "timestamp"]


class WifiPort:
    """Reads lines from the helmet over Wi-Fi. It has a readline() like the USB port."""

    def __init__(self, address, port):
        self.connection = socket.create_connection((address, port), timeout=5)
        self.connection.settimeout(1.0)    # wait at most 1 second, so Ctrl+C still works
        self.waiting_text = b""            # data that arrived but is not a full line yet

    def readline(self):
        # Keep receiving until we have at least one full line
        while b"\n" not in self.waiting_text:
            try:
                new_data = self.connection.recv(4096)
            except socket.timeout:
                return b""                 # nothing arrived within 1 second
            if new_data == b"":
                raise ConnectionError("Helmet disconnected")
            self.waiting_text = self.waiting_text + new_data

        # Cut off the first line and keep the rest for next time
        parts = self.waiting_text.split(b"\n", 1)
        line = parts[0] + b"\n"
        self.waiting_text = parts[1]
        return line


def connect_to_helmet():
    if USE_WIFI:
        helmet = WifiPort(HELMET_ADDRESS, HELMET_PORT)
        print("Connected to the helmet over Wi-Fi.")
    else:
        helmet = serial.Serial(USB_PORT, BAUD_RATE, timeout=1)
        time.sleep(2)                      # the ESP32 restarts when the USB port opens
        helmet.reset_input_buffer()
        print("Connected to the helmet over USB.")
    return helmet


def read_one_hit(helmet):
    """
    Reads lines until one full hit has arrived.
    Returns a list of 120 rows. Each row is [time_ms, ax, ay, az, gx, gy, gz].
    Returns None if nothing arrived or the hit was bad.
    """
    rows = []
    inside_hit = False
    empty_lines = 0

    while True:
        line = helmet.readline().decode(errors="ignore").strip()

        if line == "":
            if not inside_hit:
                return None                # nothing arrived, go back and check again
            empty_lines = empty_lines + 1
            if empty_lines > 5:
                print("The hit was cut off. Skipped it.")
                return None
            continue

        empty_lines = 0

        if line == "HIT_START":
            rows = []
            inside_hit = True

        elif line == "HIT_END":
            if inside_hit and len(rows) == SAMPLES_PER_HIT:
                return rows
            print("Bad hit (wrong number of rows). Skipped it.")
            return None

        elif inside_hit:
            parts = line.split(",")
            if len(parts) != 7:
                print("Bad line. Skipping this hit.")
                inside_hit = False
                continue
            try:
                numbers = []
                for part in parts:
                    numbers.append(float(part))
            except ValueError:
                print("Bad number. Skipping this hit.")
                inside_hit = False
                continue
            rows.append(numbers)


def calculate_features(rows):
    """Turns the 120 rows of one hit into the 6 numbers the model uses."""
    totals = []               # total shock in g, one number per row
    gyro_totals = []          # total rotation in deg/s, one number per row
    time_at_max = 0           # number of rows where the sensor reached its 16 g limit

    for row in rows:
        ax = row[1]
        ay = row[2]
        az = row[3]
        gx = row[4]
        gy = row[5]
        gz = row[6]

        total = math.sqrt(ax * ax + ay * ay + az * az)
        gyro_total = math.sqrt(gx * gx + gy * gy + gz * gz)
        totals.append(total)
        gyro_totals.append(gyro_total)

        if abs(ax) >= 15.9 or abs(ay) >= 15.9 or abs(az) >= 15.9:
            time_at_max = time_at_max + 1

    # Resting level = average of the rows before the hit (about 1 g from gravity)
    rest_sum = 0
    for i in range(SAMPLES_BEFORE_HIT):
        rest_sum = rest_sum + totals[i]
    rest_level = rest_sum / SAMPLES_BEFORE_HIT

    # How far each row is above the resting level
    above_rest = []
    for total in totals:
        above_rest.append(total - rest_level)

    # Feature 1: peak_acc_g = the strongest shock
    peak_acc = max(totals)

    # Feature 2: duration_ms = from the first to the last row that is clearly above rest
    first_row = -1
    last_row = -1
    for i in range(len(above_rest)):
        if above_rest[i] > 1.0:
            if first_row == -1:
                first_row = i
            last_row = i
    if first_row == -1:
        duration = 0
    else:
        duration = last_row - first_row + 1      # each row is 1 millisecond

    # Feature 3: energy_g_ms = total shock above rest, added up
    energy = 0
    for value in above_rest:
        if value > 0:
            energy = energy + value

    # Feature 4: time_at_max_ms = counted above (each row is 1 millisecond)

    # Feature 5: peak_gyro_dps = the strongest rotation
    peak_gyro = max(gyro_totals)

    # Feature 6: jerk_g_per_ms = the biggest jump between two rows next to each other
    jerk = 0
    for i in range(1, len(totals)):
        jump = abs(totals[i] - totals[i - 1])
        if jump > jerk:
            jerk = jump

    features = {
        "peak_acc_g": round(peak_acc, 2),
        "duration_ms": round(duration, 2),
        "energy_g_ms": round(energy, 2),
        "time_at_max_ms": round(time_at_max, 2),
        "peak_gyro_dps": round(peak_gyro, 1),
        "jerk_g_per_ms": round(jerk, 2),
    }
    return features


def get_next_hit_id():
    if not os.path.exists(SAVE_FILE):
        return 1
    with open(SAVE_FILE) as file:
        lines = file.readlines()
    if len(lines) == 0:
        return 1
    return len(lines)          # the header is 1 line, so the next hit number = number of lines


def save_hit(hit_id, tag, direction, features):
    folder = os.path.dirname(SAVE_FILE)
    if folder != "" and not os.path.exists(folder):
        os.makedirs(folder)

    file_is_new = (not os.path.exists(SAVE_FILE)) or os.path.getsize(SAVE_FILE) == 0

    with open(SAVE_FILE, "a", newline="") as file:
        writer = csv.writer(file)
        if file_is_new:
            writer.writerow(HEADER)
        row = [hit_id, "REAL", tag, direction,
               features["peak_acc_g"], features["duration_ms"], features["energy_g_ms"],
               features["time_at_max_ms"], features["peak_gyro_dps"], features["jerk_g_per_ms"],
               datetime.now().isoformat(timespec="seconds")]
        writer.writerow(row)


def print_hit(hit_id, features):
    print("HIT_START   (hit " + str(hit_id) + ")")
    print("  peak_acc_g     =", features["peak_acc_g"])
    print("  duration_ms    =", features["duration_ms"])
    print("  energy_g_ms    =", features["energy_g_ms"])
    print("  time_at_max_ms =", features["time_at_max_ms"])
    print("  peak_gyro_dps  =", features["peak_gyro_dps"])
    print("  jerk_g_per_ms  =", features["jerk_g_per_ms"])
    print("HIT_END")
    if features["time_at_max_ms"] > 0:
        print("  WARNING: too hard, the sensor reached its 16 g limit.")


def ask_choice(question, choices, last_answer):
    """
    Asks until the answer is one of the choices.
    If the user only presses Enter, the last answer is used again.
    """
    while True:
        answer = input(question).strip().lower()
        if answer == "" and last_answer != "":
            return last_answer
        if answer in choices:
            return answer
        print("Please type one of:", choices)


def main():
    try:
        helmet = connect_to_helmet()
    except OSError as error:
        print("Could not connect to the helmet:", error)
        print("Check the power, and check that the laptop is on the helmet-esp32 Wi-Fi.")
        return

    hit_id = get_next_hit_id()
    last_tag = ""
    last_direction = ""
    print("Waiting for hits... Hit the helmet. Press Ctrl+C when you are finished.")

    try:
        while True:
            rows = read_one_hit(helmet)
            if rows is None:
                continue

            features = calculate_features(rows)
            print_hit(hit_id, features)

            # Ask AFTER the hit, so you can throw soft, medium, hard in any order
            tag = ask_choice("Tag for this hit (soft / medium / hard / odd, or skip): ",
                             ["soft", "medium", "hard", "odd", "skip"], last_tag)
            if tag == "skip":
                print("Skipped. Not saved.")
                print()
                continue
            direction = ask_choice("Direction (front / side / back / top, Enter = same as before): ",
                                   ["front", "side", "back", "top"], last_direction)

            save_hit(hit_id, tag, direction, features)
            print("Saved hit " + str(hit_id) + " as " + tag + ", " + direction + " in " + SAVE_FILE)
            print()

            last_tag = tag
            last_direction = direction
            hit_id = hit_id + 1
    except KeyboardInterrupt:
        print("Stopped. Hits are saved in", SAVE_FILE)
    except ConnectionError:
        print("Helmet disconnected. Check its power and the Wi-Fi, then start again.")


if __name__ == "__main__":
    main()
