
import cv2
import numpy as np
from collections import deque
import csv
import os
import time
from datetime import datetime
import queue
import sounddevice as sd

from rudiment_library import RUDIMENTS, get_rudiment, generate_expected_events

# ==========================================
# 1. LAPTOP SCREEN CONFIGURATION
# ==========================================

# Use a safe default display size. The camera frame is resized
# proportionally for the preview window.
import ctypes

try:
    user32 = ctypes.windll.user32
    screen_width = user32.GetSystemMetrics(0)
    screen_height = user32.GetSystemMetrics(1)
except Exception:
    screen_width, screen_height = 1280, 800

# ==========================================
# 2. CAMERA CONFIGURATION
# ==========================================

camera = cv2.VideoCapture(0)

# Request improved camera performance
camera.set(cv2.CAP_PROP_FOURCC,
           cv2.VideoWriter_fourcc(*"MJPG"))

camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

camera.set(cv2.CAP_PROP_FPS, 60)

# Reduce queued frames and display latency where supported
camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)

print("Camera FPS:", camera.get(cv2.CAP_PROP_FPS))
print("Camera Width:", camera.get(cv2.CAP_PROP_FRAME_WIDTH))
print("Camera Height:", camera.get(cv2.CAP_PROP_FRAME_HEIGHT))
print("Controls: 1-4 = select rudiment | SPACE = start/stop practice | +/- = BPM | D = drumhead zone | I = ruler | R = reset | Q = quit")
print("Audio impact-like events use the selected webcam microphone.")
print("Rudiments: 1 Single Stroke | 2 Double Stroke | 3 Paradiddle | 4 Flam")
print("SPACE starts/stops rudiment practice; +/- changes tempo.")
print("          R = reset measurements | Q = quit")
print("Calibration runs inside the camera window; no second window is used.")

if not camera.isOpened():
    print("Camera not found!")
    exit()

WINDOW_NAME = "AI Drum Coach"

cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)

# Get camera dimensions
success, test_frame = camera.read()

if not success:
    print("Could not read camera!")
    camera.release()
    exit()

frame_height, frame_width = test_frame.shape[:2]

# Use 75% of laptop screen
max_width = int(screen_width * 0.75)
max_height = int(screen_height * 0.75)

# Preserve camera aspect ratio
scale = min(
    max_width / frame_width,
    max_height / frame_height
)

display_width = int(frame_width * scale)
display_height = int(frame_height * scale)
display_scale = scale

cv2.resizeWindow(
    WINDOW_NAME,
    display_width,
    display_height
)

# ==========================================
# 3. COLOR DETECTION SETTINGS
# ==========================================

MIN_AREA = 60

kernel = np.ones((3, 3), np.uint8)

YELLOW_LOWER = np.array([23, 140, 100])
YELLOW_UPPER = np.array([34, 255, 255])

BLUE_LOWER = np.array([95, 120, 70])
BLUE_UPPER = np.array([135, 255, 255])

# Camera ruler calibration is currently disabled; keep the dashboard safe.
pixels_per_inch = None
RULER_CALIBRATION_INCHES = 6.0  # Click the ends of a measured 6-inch ruler segment.
ruler_calibration_active = False
ruler_calibration_points = []

# Tracking / stroke quality settings
MAX_TRACK_JUMP_PX = 180
MAX_MISSED_FRAMES = 5
SMOOTHING_WINDOW = 5
MIN_STROKE_DURATION = 0.025
MAX_STROKE_DURATION = 1.5

# Stroke detection settings
MIN_STROKE_DISTANCE = 40
MIN_REBOUND_DISTANCE = 15

# Webcam microphone impact-detection settings.
# These are starting values; microphone sensitivity varies by webcam.
AUDIO_SAMPLE_RATE = 44100
AUDIO_BLOCK_SIZE = 512
AUDIO_PEAK_THRESHOLD = 0.12
AUDIO_RMS_THRESHOLD = 0.015
AUDIO_REFRACTORY_SECONDS = 0.10
AUDIO_CSV_FILE = "audio_impact_data.csv"

audio_events = queue.Queue()
audio_impact_count = 0
latest_audio_peak = 0.0
latest_audio_rms = 0.0
last_audio_event_time = 0.0
audio_stream = None

# Rudiment practice state. Camera events represent completed stick movements,
# not confirmed drumhead impacts.
RUDIMENT_KEYS = list(RUDIMENTS.keys())
selected_rudiment_index = 2  # Single Paradiddle by default
practice_bpm = 80.0
practice_repetitions = 2
practice_active = False
practice_start_time = None
practice_expected_events = []
practice_event_index = 0
practice_correct = 0
practice_incorrect = 0
practice_last_result = "Select a rudiment, then press SPACE to start."
practice_last_expected = "--"
practice_last_played = "--"

# Front-view drumhead contact zone.
# Calibrate with D by clicking LEFT, TOP, RIGHT, then BOTTOM
# edges of the visible drumhead.
contact_ellipse = None

# ==========================================
# 4. DRUMHEAD CONTACT-ZONE CALIBRATION
# ==========================================

# IMPORTANT:
# Calibration uses the existing camera window only.
# No second OpenCV window is created.
contact_ellipse = None
contact_calibration_active = False
contact_calibration_points = []


def handle_calibration_mouse(event, x, y, flags, param):
    global contact_calibration_points, ruler_calibration_points

    if event != cv2.EVENT_LBUTTONDOWN:
        return

    # Convert resized-window coordinates back to camera-frame pixels.
    frame_x = int(x / display_scale)
    frame_y = int(y / display_scale)

    if contact_calibration_active and len(contact_calibration_points) < 4:
        contact_calibration_points.append((frame_x, frame_y))
        print(f"Drumhead calibration click {len(contact_calibration_points)}/4")
    elif ruler_calibration_active and len(ruler_calibration_points) < 2:
        ruler_calibration_points.append((frame_x, frame_y))
        print(f"Ruler calibration click {len(ruler_calibration_points)}/2")


def finish_contact_calibration():
    global contact_ellipse, contact_calibration_active
    global contact_calibration_points

    if len(contact_calibration_points) != 4:
        return

    left_x = contact_calibration_points[0][0]
    top_y = contact_calibration_points[1][1]
    right_x = contact_calibration_points[2][0]
    bottom_y = contact_calibration_points[3][1]

    center_x = (left_x + right_x) // 2
    center_y = (top_y + bottom_y) // 2
    radius_x = abs(right_x - left_x) // 2
    radius_y = abs(bottom_y - top_y) // 2

    if radius_x < 5 or radius_y < 5:
        print("Calibration points too close together. Press D to try again.")
        contact_calibration_points = []
        return

    contact_ellipse = ((center_x, center_y), (radius_x, radius_y), 0)
    contact_calibration_active = False
    contact_calibration_points = []
    print("Drumhead zone calibrated successfully.")


def is_inside_contact_zone(x, y):
    if contact_ellipse is None:
        return False

    (cx, cy), (rx, ry), _ = contact_ellipse
    if rx <= 0 or ry <= 0:
        return False

    return (((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2) <= 1.0


# ==========================================
# 5. DRUMHEAD CONTACT-ZONE CALIBRATION
# ==========================================

# Calibration now happens inside the existing camera window.
# This avoids opening a second OpenCV window and blocking the
# camera-processing loop while waiting for mouse clicks.
contact_ellipse = None
contact_calibration_active = False
contact_calibration_points = []


def handle_calibration_mouse(event, x, y, flags, param):
    global contact_calibration_points, ruler_calibration_points

    if event != cv2.EVENT_LBUTTONDOWN:
        return

    # Convert resized-window coordinates back to original camera pixels.
    frame_x = int(x / display_scale)
    frame_y = int(y / display_scale)

    if contact_calibration_active and len(contact_calibration_points) < 4:
        contact_calibration_points.append((frame_x, frame_y))
        print(
            f"Drumhead calibration point {len(contact_calibration_points)}/4 "
            f"recorded: ({frame_x}, {frame_y})"
        )
    elif ruler_calibration_active and len(ruler_calibration_points) < 2:
        ruler_calibration_points.append((frame_x, frame_y))
        print(
            f"Ruler calibration point {len(ruler_calibration_points)}/2 "
            f"recorded: ({frame_x}, {frame_y})"
        )


def finish_contact_calibration():
    global contact_ellipse, contact_calibration_active
    global contact_calibration_points

    if len(contact_calibration_points) != 4:
        return

    left_x = contact_calibration_points[0][0]
    top_y = contact_calibration_points[1][1]
    right_x = contact_calibration_points[2][0]
    bottom_y = contact_calibration_points[3][1]

    center_x = (left_x + right_x) // 2
    center_y = (top_y + bottom_y) // 2
    radius_x = abs(right_x - left_x) // 2
    radius_y = abs(bottom_y - top_y) // 2

    if radius_x < 5 or radius_y < 5:
        print("Invalid contact zone. Press D and try again.")
        contact_calibration_points = []
        return

    contact_ellipse = (
        (center_x, center_y),
        (radius_x, radius_y),
        0
    )

    contact_calibration_active = False
    contact_calibration_points = []
    print("Drumhead contact zone calibrated.")


def finish_ruler_calibration():
    global pixels_per_inch, ruler_calibration_active, ruler_calibration_points
    if len(ruler_calibration_points) != 2:
        return
    p1, p2 = ruler_calibration_points
    distance_px = float(np.hypot(p2[0] - p1[0], p2[1] - p1[1]))
    if distance_px < 20:
        print("Ruler points are too close. Press I and try again.")
        ruler_calibration_points = []
        return
    pixels_per_inch = distance_px / RULER_CALIBRATION_INCHES
    ruler_calibration_active = False
    ruler_calibration_points = []
    print(f"Ruler calibrated: {pixels_per_inch:.2f} pixels per inch.")


def is_inside_contact_zone(x, y):

    if contact_ellipse is None:
        return False

    (center_x, center_y), (radius_x, radius_y), _ = contact_ellipse

    if radius_x <= 0 or radius_y <= 0:
        return False

    normalized_distance = (
        ((x - center_x) / radius_x) ** 2
        + ((y - center_y) / radius_y) ** 2
    )

    return normalized_distance <= 1.0


# ==========================================
# 6. STICK TRACKING DATA
# ==========================================

sticks = {

    "RIGHT": {
        "color": (0, 255, 255),
        "lower": YELLOW_LOWER,
        "upper": YELLOW_UPPER,
        "trail": deque(maxlen=30),
        "positions": deque(maxlen=SMOOTHING_WINDOW),
        "last_position": None,
        "missed_frames": 0,
        "highest": None,
        "lowest": None,
        "current_y": None,
        "previous_y": None,
        "potential_hit": False,

        # Stroke detection data
        "stroke_count": 0,
        "stroke_phase": "waiting",
        "stroke_top": None,
        "stroke_bottom": None,
        "stroke_start_time": None,
        "stroke_bottom_time": None,
        "stroke_start_x": None,
        "stroke_bottom_x": None,
        "stroke_contact": False
    },

    "LEFT": {
        "color": (255, 0, 0),
        "lower": BLUE_LOWER,
        "upper": BLUE_UPPER,
        "trail": deque(maxlen=30),
        "positions": deque(maxlen=SMOOTHING_WINDOW),
        "last_position": None,
        "missed_frames": 0,
        "highest": None,
        "lowest": None,
        "current_y": None,
        "previous_y": None,
        "potential_hit": False,

        # Stroke detection data
        "stroke_count": 0,
        "stroke_phase": "waiting",
        "stroke_top": None,
        "stroke_bottom": None,
        "stroke_start_time": None,
        "stroke_bottom_time": None,
        "stroke_start_x": None,
        "stroke_bottom_x": None,
        "stroke_contact": False
    }
}


# ==========================================
# 6. STROKE DETECTION
# ==========================================

recent_strokes = deque(maxlen=50)
total_hits = 0
CSV_FILE = "stroke_data.csv"


def selected_rudiment_key():
    return RUDIMENT_KEYS[selected_rudiment_index]


def select_rudiment(index):
    global selected_rudiment_index, practice_active, practice_last_result
    selected_rudiment_index = index % len(RUDIMENT_KEYS)
    practice_active = False
    practice_last_result = "Selected " + get_rudiment(selected_rudiment_key()).name
    print("Selected rudiment:", get_rudiment(selected_rudiment_key()).name)


def start_practice_session():
    global practice_active, practice_start_time, practice_expected_events
    global practice_event_index, practice_correct, practice_incorrect
    global practice_last_result, practice_last_expected, practice_last_played
    practice_start_time = time.perf_counter()
    practice_expected_events = generate_expected_events(
        selected_rudiment_key(), practice_bpm, practice_repetitions,
        start_time=practice_start_time
    )
    practice_event_index = 0
    practice_correct = 0
    practice_incorrect = 0
    practice_last_expected = "--"
    practice_last_played = "--"
    practice_active = True
    practice_last_result = "Practice running - follow the sticking pattern."
    print(f"Practice started: {get_rudiment(selected_rudiment_key()).name} at {practice_bpm:g} BPM")


def stop_practice_session():
    global practice_active, practice_last_result
    practice_active = False
    practice_last_result = f"Session stopped. Correct: {practice_correct}, mismatches: {practice_incorrect}."


def record_practice_stroke(hand):
    """Compare the next completed camera movement with the expected hand."""
    global practice_active, practice_event_index, practice_correct, practice_incorrect
    global practice_last_result, practice_last_expected, practice_last_played
    if not practice_active:
        return
    if practice_event_index >= len(practice_expected_events):
        practice_active = False
        practice_last_result = "Pattern complete! Start again with SPACE."
        return

    expected = practice_expected_events[practice_event_index]
    expected_hand = expected.hand
    expected_label = expected.label
    practice_last_expected = f"{expected_hand} {expected_label}"
    practice_last_played = hand
    if hand == expected_hand:
        practice_correct += 1
        practice_last_result = f"Correct: {hand} matched {expected_hand}."
    else:
        practice_incorrect += 1
        practice_last_result = f"Mismatch: played {hand}; expected {expected_hand}."
    practice_event_index += 1

    if practice_event_index >= len(practice_expected_events):
        practice_active = False
        practice_last_result += " Pattern complete!"


def save_stroke_event(event):
    fields = [
        "timestamp", "hand", "stroke_height_px", "stroke_height_inches",
        "downstroke_duration_ms", "downstroke_speed_px_per_sec",
        "downstroke_speed_inches_per_sec", "rebound_px",
        "contact_zone_entered", "approx_contact_x", "approx_contact_y"
    ]
    exists = os.path.exists(CSV_FILE)
    with open(CSV_FILE, "a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        if not exists:
            writer.writeheader()
        writer.writerow({field: event.get(field) for field in fields})


def detect_stroke(data, y, x, label):
    """Measure a downward stroke and its rebound using camera-frame pixels."""
    global total_hits
    now = time.perf_counter()

    if data["stroke_top"] is None:
        data["stroke_top"] = y
        data["stroke_start_time"] = now
        data["stroke_start_x"] = x
        return

    if data["stroke_phase"] == "waiting":
        if y < data["stroke_top"]:
            data["stroke_top"] = y
            data["stroke_start_time"] = now
            data["stroke_start_x"] = x

        if y - data["stroke_top"] >= MIN_STROKE_DISTANCE:
            data["stroke_phase"] = "descending"
            data["stroke_bottom"] = y
            data["stroke_bottom_time"] = now
            data["stroke_bottom_x"] = x
            data["stroke_contact"] = is_inside_contact_zone(x, y)

    elif data["stroke_phase"] == "descending":
        if y >= data["stroke_bottom"]:
            data["stroke_bottom"] = y
            data["stroke_bottom_time"] = now
            data["stroke_bottom_x"] = x

        if is_inside_contact_zone(x, y):
            data["stroke_contact"] = True

        rebound = data["stroke_bottom"] - y
        if rebound >= MIN_REBOUND_DISTANCE:
            height = data["stroke_bottom"] - data["stroke_top"]
            duration = data["stroke_bottom_time"] - data["stroke_start_time"]
            if duration < MIN_STROKE_DURATION or duration > MAX_STROKE_DURATION:
                data["stroke_phase"] = "waiting"
                data["stroke_top"] = y
                data["stroke_bottom"] = None
                data["stroke_start_time"] = now
                data["stroke_bottom_time"] = None
                data["stroke_start_x"] = x
                data["stroke_bottom_x"] = None
                data["stroke_contact"] = False
                return
            speed = height / duration

            data["stroke_count"] += 1
            total_hits += 1

            event = {
                "timestamp": datetime.now().isoformat(timespec="milliseconds"),
                "hand": label,
                "stroke_height_px": round(float(height), 1),
                "stroke_height_inches": (round(float(height / pixels_per_inch), 3)
                                          if pixels_per_inch else None),
                "downstroke_duration_ms": round(float(duration * 1000), 1),
                "downstroke_speed_px_per_sec": round(float(speed), 1),
                "downstroke_speed_inches_per_sec": (round(float(speed / pixels_per_inch), 2)
                                                     if pixels_per_inch else None),
                "rebound_px": round(float(rebound), 1),
                "contact_zone_entered": data["stroke_contact"],
                "approx_contact_x": data["stroke_bottom_x"],
                "approx_contact_y": data["stroke_bottom"]
            }
            recent_strokes.appendleft(event)
            save_stroke_event(event)
            record_practice_stroke("R" if label == "RIGHT" else "L")

            print(
                f"{label} stroke #{data['stroke_count']} | "
                f"height {height}px | speed {speed:.0f}px/s | "
                f"entered zone: {data['stroke_contact']}"
            )

            data["stroke_phase"] = "waiting"
            data["stroke_top"] = y
            data["stroke_bottom"] = None
            data["stroke_start_time"] = now
            data["stroke_bottom_time"] = None
            data["stroke_start_x"] = x
            data["stroke_bottom_x"] = None
            data["stroke_contact"] = False


# 7. TRACK INDIVIDUAL STICKS
# ==========================================

def track_stick(frame, hsv, label, data):

    mask = cv2.inRange(
        hsv,
        data["lower"],
        data["upper"]
    )

    # Clean up detection noise
    mask = cv2.morphologyEx(
        mask,
        cv2.MORPH_OPEN,
        kernel
    )

    mask = cv2.morphologyEx(
        mask,
        cv2.MORPH_CLOSE,
        kernel
    )

    contours, _ = cv2.findContours(
        mask,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    valid = [
        contour
        for contour in contours
        if cv2.contourArea(contour) > MIN_AREA
    ]

    if not valid:
        data["current_y"] = None
        data["missed_frames"] += 1
        # Do not connect a new detection to an old stroke after a long occlusion.
        if data["missed_frames"] > MAX_MISSED_FRAMES:
            data["previous_y"] = None
            data["last_position"] = None
            data["positions"].clear()
            data["stroke_phase"] = "waiting"
            data["stroke_top"] = None
            data["stroke_bottom"] = None
            data["stroke_start_time"] = None
            data["stroke_bottom_time"] = None
            data["stroke_contact"] = False
            data["trail"].clear()
        return False

    candidates = []
    for contour in valid:
        moments = cv2.moments(contour)
        if moments["m00"] == 0:
            continue
        cx = int(moments["m10"] / moments["m00"])
        cy = int(moments["m01"] / moments["m00"])
        area = cv2.contourArea(contour)
        candidates.append((cx, cy, area, contour))

    if not candidates:
        return False

    # Prefer the candidate nearest the last position; this reduces jumps to
    # unrelated objects of the same color. On reacquisition, prefer the largest.
    if data["last_position"] is None:
        chosen = max(candidates, key=lambda item: item[2])
    else:
        last_x, last_y = data["last_position"]
        chosen = min(candidates, key=lambda item: np.hypot(item[0] - last_x,
                                                           item[1] - last_y))
        jump = float(np.hypot(chosen[0] - last_x, chosen[1] - last_y))
        if jump > MAX_TRACK_JUMP_PX:
            chosen = max(candidates, key=lambda item: item[2])
            if np.hypot(chosen[0] - last_x, chosen[1] - last_y) > MAX_TRACK_JUMP_PX:
                data["current_y"] = None
                data["missed_frames"] += 1
                return False

    raw_x, raw_y, _, _ = chosen
    data["missed_frames"] = 0
    data["positions"].append((raw_x, raw_y))
    x = int(round(float(np.median([point[0] for point in data["positions"]]))))
    y = int(round(float(np.median([point[1] for point in data["positions"]]))))
    data["last_position"] = (x, y)

    # Update highest and lowest positions
    if data["highest"] is None:

        data["highest"] = y
        data["lowest"] = y

    else:

        data["highest"] = min(
            data["highest"], y
        )

        data["lowest"] = max(
            data["lowest"], y
        )

    # Check whether the marker is moving downward into the
    # calibrated drumhead image region.
    previous_y = data["previous_y"]
    moving_downward = previous_y is not None and y > previous_y
    inside_zone = is_inside_contact_zone(x, y)

    data["potential_hit"] = moving_downward and inside_zone
    data["previous_y"] = y
    data["current_y"] = y

    # Detect completed stick movement
    detect_stroke(data, y, x, label)

    # Save movement history
    data["trail"].append((x, y))

    # Draw tracking marker
    cv2.circle(
        frame,
        (x, y),
        9,
        data["color"],
        -1
    )

    # Draw movement trail
    for i in range(1, len(data["trail"])):

        cv2.line(
            frame,
            data["trail"][i - 1],
            data["trail"][i],
            data["color"],
            2
        )

    # Label stick
    cv2.putText(
        frame,
        label,
        (x + 12, y),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        data["color"],
        2
    )

    return True


# ==========================================
# 8. MEASUREMENT DASHBOARD
# ==========================================

def draw_dashboard(frame, detected):

    overlay = frame.copy()

    panel_width = min(340, frame.shape[1] - 20)
    panel_height = 525

    cv2.rectangle(
        overlay,
        (10, 10),
        (panel_width, panel_height),
        (25, 25, 25),
        -1
    )

    cv2.addWeighted(
        overlay,
        0.78,
        frame,
        0.22,
        0,
        frame
    )

    cv2.putText(
        frame,
        "AI DRUM COACH",
        (22, 34),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (255, 255, 255),
        2
    )

    positions = [
        ("RIGHT", 70),
        ("LEFT", 105)
    ]

    for label, y_pos in positions:

        data = sticks[label]

        color = data["color"]

        cv2.putText(
            frame,
            label,
            (22, y_pos),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            color,
            2
        )

        if detected[label]:

            movement_range = (
                data["lowest"] - data["highest"]
            )

            if pixels_per_inch is not None:

                inches = (
                    movement_range / pixels_per_inch
                )

                status = (
                    f"{movement_range}px "
                    f"({inches:.2f} in)"
                )

            else:

                status = f"{movement_range}px"

            cv2.putText(
                frame,
                f"Y: {data['current_y']}",
                (105, y_pos),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.4,
                (255, 255, 255),
                1
            )

            cv2.putText(
                frame,
                status,
                (195, y_pos),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.4,
                (0, 255, 0),
                1
            )

        else:

            cv2.putText(
                frame,
                "NOT DETECTED",
                (105, y_pos),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.4,
                (0, 0, 255),
                1
            )

    calibration_status = (
        f"RULER: {pixels_per_inch:.1f} px/in"
        if pixels_per_inch is not None
        else "RULER: press I to calibrate (6 inches)"
    )

    cv2.putText(
        frame,
        calibration_status,
        (22, 130),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.4,
        (200, 200, 200),
        1
    )

    # Display calibrated drumhead contact zone.
    if contact_ellipse is not None:
        cv2.ellipse(
            frame,
            contact_ellipse,
            (0, 255, 0),
            2
        )

        cv2.putText(
            frame,
            "DRUMHEAD ZONE",
            (contact_ellipse[0][0] - 70, contact_ellipse[0][1]),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 255, 0),
            2
        )

    contact_status = []
    if sticks["RIGHT"]["potential_hit"]:
        contact_status.append("RIGHT")
    if sticks["LEFT"]["potential_hit"]:
        contact_status.append("LEFT")

    status_text = (
        "POTENTIAL HIT: " + " + ".join(contact_status)
        if contact_status
        else "CONTACT: --"
    )

    cv2.putText(
        frame,
        status_text,
        (22, 185),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        (0, 255, 0) if contact_status else (200, 200, 200),
        1
    )

    # Latest completed stroke measurements.
    if recent_strokes:
        latest = recent_strokes[0]
        cv2.putText(
            frame,
            f"LAST: {latest['hand']}  HEIGHT: {latest['stroke_height_px']:.0f}px",
            (22, 220), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1
        )
        cv2.putText(
            frame,
            f"SPEED: {latest['downstroke_speed_px_per_sec']:.0f}px/s  "
            f"ZONE: {'YES' if latest['contact_zone_entered'] else 'NO'}",
            (22, 245), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 255, 180), 1
        )
    else:
        cv2.putText(
            frame, "LAST STROKE: waiting for first completed stroke",
            (22, 225), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (220, 220, 220), 1
        )

    cv2.putText(
        frame, f"TOTAL COMPLETED MOVEMENT CYCLES: {total_hits}",
        (22, 270), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 255, 255), 1
    )

    # Webcam microphone status and audio-triggered events.
    cv2.putText(frame, f"AUDIO PEAK: {latest_audio_peak:.3f}  RMS: {latest_audio_rms:.3f}",
                (22, 300), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 220, 100), 1)
    cv2.putText(frame, f"AUDIO IMPACT-LIKE EVENTS: {audio_impact_count}",
                (22, 325), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 200, 255), 1)

    # Recent per-hand height consistency (coefficient of variation).
    # This is a simple measurement, not a musical-quality judgment.
    consistency_y = 350
    for hand in ("RIGHT", "LEFT"):
        heights = [float(item["stroke_height_px"]) for item in recent_strokes
                   if item["hand"] == hand]
        if len(heights) >= 2:
            mean_height = float(np.mean(heights))
            std_height = float(np.std(heights))
            cv_percent = (std_height / mean_height * 100.0) if mean_height else 0.0
            label = f"{hand} RECENT HEIGHT: avg {mean_height:.0f}px | variation {cv_percent:.1f}%"
        elif len(heights) == 1:
            label = f"{hand} RECENT HEIGHT: need more strokes"
        else:
            label = f"{hand} RECENT HEIGHT: no data yet"
        cv2.putText(frame, label, (22, consistency_y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.38, sticks[hand]["color"], 1)
        consistency_y += 22

    # Rudiment practice panel. Use number keys 1-4 to choose a pattern.
    rudiment = get_rudiment(selected_rudiment_key())
    cv2.putText(frame, "RUDIMENT PRACTICE", (22, 415),
                cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 255, 255), 1)
    cv2.putText(frame, f"Selected: {rudiment.name}", (22, 438),
                cv2.FONT_HERSHEY_SIMPLEX, 0.43, (0, 255, 255), 1)
    cv2.putText(frame, f"Sticking: {rudiment.sticking}", (22, 460),
                cv2.FONT_HERSHEY_SIMPLEX, 0.40, (255, 255, 255), 1)
    mode = "RUNNING" if practice_active else "STOPPED"
    cv2.putText(frame, f"{mode} | BPM: {practice_bpm:g} | Correct: {practice_correct} | Miss: {practice_incorrect}",
                (22, 482), cv2.FONT_HERSHEY_SIMPLEX, 0.36,
                (0, 255, 0) if practice_active else (200, 200, 200), 1)
    next_step = (practice_expected_events[practice_event_index]
                 if practice_active and practice_event_index < len(practice_expected_events)
                 else None)
    next_text = (f"NEXT: {next_step.hand} {next_step.label}"
                 if next_step else "NEXT: --")
    cv2.putText(frame, next_text, (22, 505), cv2.FONT_HERSHEY_SIMPLEX,
                0.38, (0, 255, 255), 1)

    # Display stroke counters
    cv2.putText(
        frame,
        f"RIGHT STROKES: {sticks['RIGHT']['stroke_count']}",
        (22, 155),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        (0, 255, 255),
        1
    )

    cv2.putText(
        frame,
        f"LEFT STROKES: {sticks['LEFT']['stroke_count']}",
        (185, 155),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        (255, 150, 0),
        1
    )


# ==========================================
# 9. WEBCAM MICROPHONE / AUDIO IMPACT DETECTION
# ==========================================

def choose_audio_input_device():
    """List available microphone inputs so the webcam mic can be selected."""
    devices = sd.query_devices()
    input_devices = []

    print("\nAvailable microphone inputs:")
    for index, device in enumerate(devices):
        if device["max_input_channels"] > 0:
            input_devices.append(index)
            marker = " (system default)" if index == sd.default.device[0] else ""
            print(f"  {index}: {device['name']}{marker}")

    if not input_devices:
        raise RuntimeError("No microphone input devices were found.")

    default_input = sd.default.device[0]
    if default_input not in input_devices:
        default_input = input_devices[0]

    print("\nChoose the input whose name corresponds to your WEBCAM microphone.")
    print("Enter its number, or press Enter to use the system default.")
    choice = input(f"Microphone device [{default_input}]: ").strip()

    if not choice:
        selected = default_input
    else:
        try:
            selected = int(choice)
        except ValueError:
            raise ValueError("Please enter a valid microphone device number.")

        if selected not in input_devices:
            raise ValueError("That device is not an available microphone input.")

    selected_info = sd.query_devices(selected)
    print(f"Using microphone: {selected_info['name']}")
    return selected, selected_info


def audio_callback(indata, frames, time_info, status):
    """Runs on the audio thread; keep processing lightweight."""
    global latest_audio_peak, latest_audio_rms, last_audio_event_time

    samples = indata[:, 0]
    peak = float(np.max(np.abs(samples)))
    rms = float(np.sqrt(np.mean(np.square(samples))))

    latest_audio_peak = peak
    latest_audio_rms = rms
    now = time.perf_counter()

    if (peak >= AUDIO_PEAK_THRESHOLD and rms >= AUDIO_RMS_THRESHOLD
            and now - last_audio_event_time >= AUDIO_REFRACTORY_SECONDS):
        last_audio_event_time = now
        audio_events.put({
            "timestamp": datetime.now().isoformat(timespec="milliseconds"),
            "perf_counter": now, "peak": peak, "rms": rms
        })


def save_audio_event(event):
    fields = ["timestamp", "peak_amplitude", "rms_amplitude"]
    exists = os.path.exists(AUDIO_CSV_FILE)
    with open(AUDIO_CSV_FILE, "a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        if not exists:
            writer.writeheader()
        writer.writerow({
            "timestamp": event["timestamp"],
            "peak_amplitude": round(event["peak"], 5),
            "rms_amplitude": round(event["rms"], 5)
        })


def start_audio_input():
    """Start the selected webcam microphone in a background audio stream."""
    device_index, device_info = choose_audio_input_device()
    sample_rate = int(device_info.get("default_samplerate") or AUDIO_SAMPLE_RATE)
    stream = sd.InputStream(
        device=device_index, channels=1, samplerate=sample_rate,
        blocksize=AUDIO_BLOCK_SIZE, dtype="float32", callback=audio_callback
    )
    stream.start()
    print(f"Audio listening started at {sample_rate} Hz. "
          f"Thresholds: peak={AUDIO_PEAK_THRESHOLD}, RMS={AUDIO_RMS_THRESHOLD}")
    return stream


def process_audio_events():
    """Move audio events from the callback queue into the main camera thread."""
    global audio_impact_count
    while True:
        try:
            event = audio_events.get_nowait()
        except queue.Empty:
            break
        audio_impact_count += 1
        save_audio_event(event)
        print(f"Audio impact-like transient #{audio_impact_count} | "
              f"peak={event['peak']:.3f} | RMS={event['rms']:.3f}")


# ==========================================
# 9. MAIN PROGRAM
# ==========================================

cv2.setMouseCallback(WINDOW_NAME, handle_calibration_mouse)

try:
    audio_stream = start_audio_input()
except Exception as error:
    print("\nCould not start microphone input:", error)
    print("Install sounddevice and verify Windows microphone permissions.")
    camera.release()
    cv2.destroyAllWindows()
    raise

while True:

    success, frame = camera.read()

    if not success:
        break

    process_audio_events()

    hsv = cv2.cvtColor(
        frame,
        cv2.COLOR_BGR2HSV
    )

    detected = {}

    # Detect both sticks
    for label, data in sticks.items():

        detected[label] = track_stick(
            frame,
            hsv,
            label,
            data
        )

    # Draw calibration guidance in the live camera image.
    if contact_calibration_active:
        prompts = [
            "LEFT edge",
            "TOP edge",
            "RIGHT edge",
            "BOTTOM edge"
        ]
        next_prompt = prompts[min(len(contact_calibration_points), 3)]

        cv2.rectangle(frame, (10, 215), (min(frame.shape[1] - 10, 430), 265), (25, 25, 25), -1)
        cv2.putText(
            frame,
            f"DRUMHEAD CALIBRATION: click {next_prompt}",
            (20, 245),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (0, 255, 255),
            2
        )

        for point in contact_calibration_points:
            cv2.circle(frame, point, 8, (0, 255, 0), -1)

        if len(contact_calibration_points) == 4:
            finish_contact_calibration()

    # Draw ruler calibration guidance and selected points.
    if ruler_calibration_active:
        next_point = "first end" if len(ruler_calibration_points) == 0 else "second end"
        cv2.rectangle(frame, (10, 270), (min(frame.shape[1] - 10, 520), 320), (25, 25, 25), -1)
        cv2.putText(frame, f"RULER: click {next_point} of a 6-inch segment",
                    (20, 300), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 2)
        for point in ruler_calibration_points:
            cv2.circle(frame, point, 8, (0, 255, 255), -1)
        if len(ruler_calibration_points) == 2:
            finish_ruler_calibration()

    # Draw calibration status and selected points.
    if contact_ellipse is not None:
        (cx, cy), (rx, ry), _ = contact_ellipse
        cv2.ellipse(
            frame,
            (int(cx), int(cy)),
            (int(rx), int(ry)),
            0, 0, 360,
            (0, 255, 0),
            2
        )
        cv2.putText(
            frame, "DRUMHEAD ZONE", (int(cx - rx), int(cy - ry - 8)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 0), 2
        )

    # Draw dashboard
    draw_dashboard(
        frame,
        detected
    )

    # Resize proportionally
    display_frame = cv2.resize(
        frame,
        (display_width, display_height),
        interpolation=cv2.INTER_AREA
    )

    cv2.imshow(
        WINDOW_NAME,
        display_frame
    )

    key = cv2.waitKey(1) & 0xFF

    # Rudiment selection and practice controls.
    if key in (ord("1"), ord("2"), ord("3"), ord("4")):
        select_rudiment(int(chr(key)) - 1)

    if key == 32:  # SPACE
        if practice_active:
            stop_practice_session()
        else:
            start_practice_session()

    if key in (ord("+"), ord("=")):
        practice_bpm = min(240.0, practice_bpm + 5.0)
        if not practice_active:
            practice_last_result = f"Tempo set to {practice_bpm:g} BPM."

    if key in (ord("-"), ord("_")):
        practice_bpm = max(30.0, practice_bpm - 5.0)
        if not practice_active:
            practice_last_result = f"Tempo set to {practice_bpm:g} BPM."

    # Reset measurements and stroke counts
    if key == ord("r"):

        for data in sticks.values():

            data["highest"] = None
            data["lowest"] = None
            data["current_y"] = None
            data["previous_y"] = None
            data["potential_hit"] = False
            data["last_position"] = None
            data["missed_frames"] = 0
            data["positions"].clear()

            data["stroke_count"] = 0
            data["stroke_phase"] = "waiting"
            data["stroke_top"] = None
            data["stroke_bottom"] = None
            data["stroke_start_time"] = None
            data["stroke_bottom_time"] = None
            data["stroke_start_x"] = None
            data["stroke_bottom_x"] = None
            data["stroke_contact"] = False

            data["trail"].clear()

        recent_strokes.clear()
        stop_practice_session()
        practice_correct = 0
        practice_incorrect = 0
        practice_event_index = 0
        total_hits = 0
        audio_impact_count = 0
        while not audio_events.empty():
            try:
                audio_events.get_nowait()
            except queue.Empty:
                break
        print("Measurements and on-screen counters reset! CSV history is preserved.")

    # Ruler calibration is temporarily disabled so this version
    # never opens a second OpenCV window.

    # Start or cancel 6-inch ruler calibration.
    if key == ord("i"):
        ruler_calibration_active = not ruler_calibration_active
        ruler_calibration_points = []
        if ruler_calibration_active:
            contact_calibration_active = False
            contact_calibration_points = []
            print("Ruler calibration: place a ruler in the same plane as the stick movement; click both ends of an exact 6-inch segment.")
        else:
            print("Ruler calibration cancelled.")

    # Start or cancel drumhead contact-zone calibration.
    if key == ord("d"):
        if contact_calibration_active:
            contact_calibration_active = False
            contact_calibration_points = []
            print("Drumhead calibration cancelled.")
        else:
            contact_calibration_active = True
            ruler_calibration_active = False
            ruler_calibration_points = []
            contact_calibration_points = []
            print("Calibration started. Click LEFT, TOP, RIGHT, then BOTTOM edge of the drumhead.")

    # Escape cancels active drumhead calibration.
    if key == 27:
        if contact_calibration_active:
            contact_calibration_active = False
            contact_calibration_points = []
            print("Drumhead calibration cancelled.")
        if ruler_calibration_active:
            ruler_calibration_active = False
            ruler_calibration_points = []
            print("Ruler calibration cancelled.")

    # Quit
    if key == ord("q"):

        break


# ==========================================
# 10. CLEANUP
# ==========================================

if audio_stream is not None:
    audio_stream.stop()
    audio_stream.close()

camera.release()

cv2.destroyAllWindows()

print("AI Drum Coach stopped.")
print("Note: rudiment feedback currently compares detected RIGHT/LEFT movement order; it does not yet verify hit timing, accents, or flam grace-note quality.")
