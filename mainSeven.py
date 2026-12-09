
import cv2
import numpy as np
from collections import deque

# Start camera
camera = cv2.VideoCapture(0)

if not camera.isOpened():
    print("Camera not found!")
    exit()

# Detection settings
MIN_AREA = 100
kernel = np.ones((5, 5), np.uint8)

# Color thresholds
YELLOW_LOWER = np.array([20, 70, 70])
YELLOW_UPPER = np.array([40, 255, 255])

BLUE_LOWER = np.array([95, 120, 70])
BLUE_UPPER = np.array([135, 255, 255])

# Independent data for each stick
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
        hsv,
        data["lower"],
        data["upper"]
    )

    # Reduce color noise
    mask = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, kernel
    )

    mask = cv2.morphologyEx(
        mask, cv2.MORPH_CLOSE, kernel
    )

    contours, _ = cv2.findContours(
        mask,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    # Filter small objects
    valid = [
        contour for contour in contours
        if cv2.contourArea(contour) > MIN_AREA
    ]

    if not valid:
        data["current_y"] = None
        return False

    # Find largest matching object for this color
    largest = max(
        valid,
        key=cv2.contourArea
    )

    moments = cv2.moments(largest)

    if moments["m00"] == 0:
        return False

    x = int(moments["m10"] / moments["m00"])
    y = int(moments["m01"] / moments["m00"])

    # Update measurements
    if data["highest"] is None:
        data["highest"] = y
        data["lowest"] = y
    else:
        data["highest"] = min(data["highest"], y)
        data["lowest"] = max(data["lowest"], y)

    data["current_y"] = y

    # Store recent positions
    data["trail"].append((x, y))

    # Draw tracking marker
    cv2.circle(
        frame,
        (x, y),
        10,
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

    # Draw stick label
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


while True:

    success, frame = camera.read()

    if not success:
        break

    hsv = cv2.cvtColor(
        frame,
        cv2.COLOR_BGR2HSV
    )

    # Track both sticks independently
    detected = {}

    for label, data in sticks.items():
        detected[label] = track_stick(
            frame, hsv, label, data
        )

    # Measurement dashboard
    cv2.rectangle(
        frame,
        (10, 10),
        (430, 225),
        (30, 30, 30),
        -1
    )

    cv2.putText(
        frame,
        "AI DRUM COACH - STICK TRACKING",
        (20, 38),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (255, 255, 255),
        2
    )

    # Display each stick's measurements
    for label, start_y in [
        ("RIGHT", 85),
        ("LEFT", 160)
    ]:

        data = sticks[label]
        color = data["color"]

        cv2.putText(
            frame,
            f"{label} STICK",
            (20, start_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            color,
            2
        )

        if detected[label]:

            movement_range = (
                data["lowest"] - data["highest"]
            )

            cv2.putText(
                frame,
                f"Current Y: {data['current_y']}",
                (175, start_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (255, 255, 255),
                1
            )

            cv2.putText(
                frame,
                f"Range: {movement_range} px",
                (175, start_y + 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (0, 255, 0),
                1
            )

        else:
            cv2.putText(
                frame,
                "NOT DETECTED",
                (175, start_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (0, 0, 255),
                1
            )

    cv2.putText(
        frame,
        "Press R to reset | Q to quit",
        (20, 210),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        (255, 255, 255),
        1
    )

    cv2.imshow(
        "AI Drum Coach - Two Stick Tracking",
        frame
    )

    key = cv2.waitKey(1) & 0xFF

    # Reset measurements
    if key == ord("r"):

        for data in sticks.values():
            data["highest"] = None
            data["lowest"] = None
            data["current_y"] = None
            data["trail"].clear()

        print("Stick measurements reset!")

    # Exit
    if key == ord("q"):
        break


camera.release()
cv2.destroyAllWindows()
