
import cv2
import numpy as np
import tkinter as tk
from collections import deque


# Get laptop screen dimensions
root = tk.Tk()
root.withdraw()

screen_width = root.winfo_screenwidth()
screen_height = root.winfo_screenheight()

root.destroy()

# Open camera
camera = cv2.VideoCapture(0)

if not camera.isOpened():
    print("Camera not found!")
    exit()

MIN_AREA = 100
kernel = np.ones((5, 5), np.uint8)

# Color thresholds
YELLOW_LOWER = np.array([20, 70, 70])
YELLOW_UPPER = np.array([40, 255, 255])

BLUE_LOWER = np.array([95, 120, 70])
BLUE_UPPER = np.array([135, 255, 255])

WINDOW_NAME = "AI Drum Coach"

# Create a resizable camera window
cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)

sticks = {
    "RIGHT": {
        "color": (0, 255, 255),
        "lower": YELLOW_LOWER,
        "upper": YELLOW_UPPER,
        "trail": deque(maxlen=30),
        "highest": None,
        "lowest": None,
        "current_y": None
    },
    "LEFT": {
        "color": (255, 0, 0),
        "lower": BLUE_LOWER,
        "upper": BLUE_UPPER,
        "trail": deque(maxlen=30),
        "highest": None,
        "lowest": None,
        "current_y": None
    }
}


def track_stick(frame, hsv, label, data):

    mask = cv2.inRange(
        hsv, data["lower"], data["upper"]
    )

    mask = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, kernel
    )

    mask = cv2.morphologyEx(
        mask, cv2.MORPH_CLOSE, kernel
    )

    contours, _ = cv2.findContours(
        mask, cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    valid = [
        c for c in contours
        if cv2.contourArea(c) > MIN_AREA
    ]

    if not valid:
        data["current_y"] = None
        return False

    largest = max(valid, key=cv2.contourArea)
    moments = cv2.moments(largest)

    if moments["m00"] == 0:
        return False

    x = int(moments["m10"] / moments["m00"])
    y = int(moments["m01"] / moments["m00"])

    if data["highest"] is None:
        data["highest"] = y
        data["lowest"] = y
    else:
        data["highest"] = min(data["highest"], y)
        data["lowest"] = max(data["lowest"], y)

    data["current_y"] = y
    data["trail"].append((x, y))

    cv2.circle(frame, (x, y), 9, data["color"], -1)

    for i in range(1, len(data["trail"])):
        cv2.line(
            frame,
            data["trail"][i - 1],
            data["trail"][i],
            data["color"],
            2
        )

    cv2.putText(
        frame, label,
        (x + 12, y),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6, data["color"], 2
    )

    return True


def draw_dashboard(frame, detected):

    # Compact dashboard dimensions
    panel_width = 290
    panel_height = 125

    # Slightly transparent background
    overlay = frame.copy()

    cv2.rectangle(
        overlay,
        (10, 10),
        (panel_width, panel_height),
        (25, 25, 25),
        -1
    )

    cv2.addWeighted(
        overlay, 0.78, frame, 0.22, 0, frame
    )

    cv2.putText(
        frame,
        "AI DRUM COACH",
        (22, 33),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55, (255, 255, 255), 2
    )

    # Right and left stick status
    positions = [
        ("RIGHT", 65),
        ("LEFT", 95)
    ]

    for label, y_pos in positions:

        data = sticks[label]
        color = data["color"]

        cv2.putText(
            frame,
            label,
            (22, y_pos),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45, color, 2
        )

        if detected[label]:

            movement_range = (
                data["lowest"] - data["highest"]
            )

            status = (
                f"Y: {data['current_y']}  "
                f"Range: {movement_range}px"
            )

            status_color = (255, 255, 255)

        else:
            status = "Not detected"
            status_color = (0, 0, 255)

        cv2.putText(
            frame,
            status,
            (110, y_pos),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4, status_color, 1
        )

    cv2.putText(
        frame,
        "R: Reset  |  Q: Quit",
        (22, 115),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.35, (200, 200, 200), 1
    )


# Read initial camera dimensions
success, test_frame = camera.read()

if not success:
    print("Could not read camera!")
    camera.release()
    cv2.destroyAllWindows()
    exit()

frame_height, frame_width = test_frame.shape[:2]

# Use 75% of available screen space
max_width = int(screen_width * 0.75)
max_height = int(screen_height * 0.75)

# Preserve camera aspect ratio
scale = min(
    max_width / frame_width,
    max_height / frame_height
)

display_width = int(frame_width * scale)
display_height = int(frame_height * scale)

cv2.resizeWindow(
    WINDOW_NAME,
    display_width,
    display_height
)

while True:

    success, frame = camera.read()

    if not success:
        break

    hsv = cv2.cvtColor(
        frame, cv2.COLOR_BGR2HSV
    )

    detected = {}

    for label, data in sticks.items():

        detected[label] = track_stick(
            frame, hsv, label, data
        )

    # Add compact dashboard
    draw_dashboard(frame, detected)

    # Resize camera image proportionally
    display_frame = cv2.resize(
        frame,
        (display_width, display_height),
        interpolation=cv2.INTER_AREA
    )

    cv2.imshow(WINDOW_NAME, display_frame)

    key = cv2.waitKey(1) & 0xFF

    if key == ord("r"):

        for data in sticks.values():
            data["highest"] = None
            data["lowest"] = None
            data["current_y"] = None
            data["trail"].clear()

        print("Measurements reset!")

    if key == ord("q"):
        break

camera.release()
cv2.destroyAllWindows()
