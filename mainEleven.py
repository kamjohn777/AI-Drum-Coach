
import cv2
import numpy as np
from collections import deque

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
print("Controls: D = calibrate drumhead zone | R = reset | Q = quit")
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

YELLOW_LOWER = np.array([18, 50, 50])
YELLOW_UPPER = np.array([42, 255, 255])

BLUE_LOWER = np.array([95, 120, 70])
BLUE_UPPER = np.array([135, 255, 255])

# Camera ruler calibration is currently disabled; keep the dashboard safe.
pixels_per_inch = None

# Stroke detection settings
MIN_STROKE_DISTANCE = 40
MIN_REBOUND_DISTANCE = 15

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
    global contact_calibration_points

    if event != cv2.EVENT_LBUTTONDOWN or not contact_calibration_active:
        return

    # Convert mouse coordinates from the resized window to camera-frame pixels.
    frame_x = int(x / display_scale)
    frame_y = int(y / display_scale)

    if len(contact_calibration_points) < 4:
        contact_calibration_points.append((frame_x, frame_y))
        print(
            f"Calibration click {len(contact_calibration_points)}/4 registered."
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
    global contact_calibration_points

    if event == cv2.EVENT_LBUTTONDOWN and contact_calibration_active:
        # Mouse coordinates are in the resized display window.
        # Convert them back to the original camera-frame coordinates.
        frame_x = int(x / display_scale)
        frame_y = int(y / display_scale)

        if len(contact_calibration_points) < 4:
            contact_calibration_points.append((frame_x, frame_y))
            print(
                f"Calibration point {len(contact_calibration_points)}/4 "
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
        "highest": None,
        "lowest": None,
        "current_y": None,
        "previous_y": None,
        "potential_hit": False,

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
        "previous_y": None,
        "potential_hit": False,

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

    # Check whether the marker is moving downward into the
    # calibrated drumhead image region.
    previous_y = data["previous_y"]
    moving_downward = previous_y is not None and y > previous_y
    inside_zone = is_inside_contact_zone(x, y)

    data["potential_hit"] = moving_downward and inside_zone
    data["previous_y"] = y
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
    panel_height = 205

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

cv2.setMouseCallback(WINDOW_NAME, handle_calibration_mouse)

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

    # Reset measurements and stroke counts
    if key == ord("r"):

        for data in sticks.values():

            data["highest"] = None
            data["lowest"] = None
            data["current_y"] = None
            data["previous_y"] = None
            data["potential_hit"] = False

            data["stroke_count"] = 0
            data["stroke_phase"] = "waiting"
            data["stroke_top"] = None
            data["stroke_bottom"] = None

            data["trail"].clear()

        print("Measurements and stroke counts reset!")

    # Ruler calibration is temporarily disabled so this version
    # never opens a second OpenCV window.

    # Start or cancel drumhead contact-zone calibration.
    if key == ord("d"):
        if contact_calibration_active:
            contact_calibration_active = False
            contact_calibration_points = []
            print("Drumhead calibration cancelled.")
        else:
            contact_calibration_active = True
            contact_calibration_points = []
            print("Calibration started. Click LEFT, TOP, RIGHT, then BOTTOM edge of the drumhead.")

    # Escape cancels active drumhead calibration.
    if key == 27 and contact_calibration_active:
        contact_calibration_active = False
        contact_calibration_points = []
        print("Drumhead calibration cancelled.")

    # Quit
    if key == ord("q"):

        break


# ==========================================
# 10. CLEANUP
# ==========================================

camera.release()

cv2.destroyAllWindows()

print("AI Drum Coach stopped.")
