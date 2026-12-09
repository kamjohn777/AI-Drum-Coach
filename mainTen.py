
import cv2
import numpy as np
import tkinter as tk
from tkinter import simpledialog
from collections import deque

# ==========================================
# 1. LAPTOP SCREEN CONFIGURATION
# ==========================================

root = tk.Tk()
root.withdraw()

screen_width = root.winfo_screenwidth()
screen_height = root.winfo_screenheight()

root.destroy()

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

YELLOW_LOWER = np.array([18, 50, 50])
YELLOW_UPPER = np.array([42, 255, 255])

BLUE_LOWER = np.array([95, 120, 70])
BLUE_UPPER = np.array([135, 255, 255])

# Stroke detection settings
MIN_STROKE_DISTANCE = 40
MIN_REBOUND_DISTANCE = 15

# ==========================================
# 4. CAMERA CALIBRATION
# ==========================================

pixels_per_inch = None


def calibrate_camera(frame):

    global pixels_per_inch

    points = []

    calibration_window = "Ruler Calibration"

    def select_points(event, x, y, flags, param):

        if event == cv2.EVENT_LBUTTONDOWN:
            if len(points) < 2:
                points.append((x, y))

    cv2.namedWindow(calibration_window)

    cv2.setMouseCallback(
        calibration_window,
        select_points
    )

    while len(points) < 2:

        display = frame.copy()

        cv2.putText(
            display,
            "Click ruler START, then END",
            (20, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 255, 255),
            2
        )

        for point in points:

            cv2.circle(
                display,
                point,
                7,
                (0, 255, 0),
                -1
            )

        if len(points) == 1:

            cv2.line(
                display,
                points[0],
                points[0],
                (0, 255, 0),
                2
            )

        cv2.imshow(calibration_window, display)

        key = cv2.waitKey(20) & 0xFF

        if key == ord("q") or key == 27:
            cv2.destroyWindow(calibration_window)
            return

    # Calculate pixel distance
    pixel_distance = abs(
        points[1][1] - points[0][1]
    )

    if pixel_distance == 0:
        print("Invalid calibration points!")
        cv2.destroyWindow(calibration_window)
        return

    # Ask for actual ruler distance
    root = tk.Tk()
    root.withdraw()

    inches = simpledialog.askfloat(
        "Camera Calibration",
        "Enter the actual distance between your two ruler points (inches):",
        minvalue=0.01,
        parent=root
    )

    root.destroy()

    if inches is not None:

        pixels_per_inch = pixel_distance / inches

        print(
            f"Calibration complete: "
            f"{pixels_per_inch:.2f} pixels per inch"
        )

    cv2.destroyWindow(calibration_window)


# ==========================================
# 5. STICK TRACKING DATA
# ==========================================

sticks = {

    "RIGHT": {
        "color": (0, 255, 255),
        "lower": YELLOW_LOWER,
        "upper": YELLOW_UPPER,
        "trail": deque(maxlen=30),
        "highest": None,
        "lowest": None,
        "current_y": None,

        # Stroke detection data
        "stroke_count": 0,
        "stroke_phase": "waiting",
        "stroke_top": None,
        "stroke_bottom": None
    },

    "LEFT": {
        "color": (255, 0, 0),
        "lower": BLUE_LOWER,
        "upper": BLUE_UPPER,
        "trail": deque(maxlen=30),
        "highest": None,
        "lowest": None,
        "current_y": None,

        # Stroke detection data
        "stroke_count": 0,
        "stroke_phase": "waiting",
        "stroke_top": None,
        "stroke_bottom": None
    }
}


# ==========================================
# 6. STROKE DETECTION
# ==========================================

def detect_stroke(data, y):

    # Initialize starting position
    if data["stroke_top"] is None:

        data["stroke_top"] = y
        return

    # Waiting for the stick to move downward
    if data["stroke_phase"] == "waiting":

        data["stroke_top"] = min(
            data["stroke_top"],
            y
        )

        downward_distance = (
            y - data["stroke_top"]
        )

        if downward_distance >= MIN_STROKE_DISTANCE:

            data["stroke_phase"] = "descending"
            data["stroke_bottom"] = y

    # Stick is moving downward
    elif data["stroke_phase"] == "descending":

        data["stroke_bottom"] = max(
            data["stroke_bottom"],
            y
        )

        rebound_distance = (
            data["stroke_bottom"] - y
        )

        if rebound_distance >= MIN_REBOUND_DISTANCE:

            data["stroke_count"] += 1

            print(
                f"Stroke detected! Total: "
                f"{data['stroke_count']}"
            )

            # Reset for the next stroke
            data["stroke_phase"] = "waiting"
            data["stroke_top"] = y
            data["stroke_bottom"] = None


# ==========================================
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

        return False

    # Find largest object matching this color
    largest = max(
        valid,
        key=cv2.contourArea
    )

    moments = cv2.moments(largest)

    if moments["m00"] == 0:
        return False

    x = int(
        moments["m10"] / moments["m00"]
    )

    y = int(
        moments["m01"] / moments["m00"]
    )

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

    data["current_y"] = y

    # Detect completed stick movement
    detect_stroke(data, y)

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
    panel_height = 175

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
        "Calibrated"
        if pixels_per_inch is not None
        else "Not calibrated"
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
# 9. MAIN PROGRAM
# ==========================================

while True:

    success, frame = camera.read()

    if not success:
        break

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

    # Reset measurements and stroke counts
    if key == ord("r"):

        for data in sticks.values():

            data["highest"] = None
            data["lowest"] = None
            data["current_y"] = None

            data["stroke_count"] = 0
            data["stroke_phase"] = "waiting"
            data["stroke_top"] = None
            data["stroke_bottom"] = None

            data["trail"].clear()

        print("Measurements and stroke counts reset!")

    # Calibrate camera
    if key == ord("c"):

        calibrate_camera(frame)

    # Quit
    if key == ord("q"):

        break


# ==========================================
# 10. CLEANUP
# ==========================================

camera.release()

cv2.destroyAllWindows()

print("AI Drum Coach stopped.")
