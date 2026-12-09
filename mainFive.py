
import cv2
import numpy as np
from collections import deque

camera = cv2.VideoCapture(0)

if not camera.isOpened():
    print("Camera not found!")
    exit()

MIN_AREA = 100
kernel = np.ones((5, 5), np.uint8)

# Track recent movement
trails = {
    "RIGHT": deque(maxlen=30),
    "LEFT": deque(maxlen=30)
}

# Measurement data
measurements = {
    "RIGHT": {"highest": None, "lowest": None},
    "LEFT": {"highest": None, "lowest": None}
}

def track_stick(frame, hsv, lower, upper, label, color):

    mask = cv2.inRange(hsv, lower, upper)

    mask = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, kernel
    )
    mask = cv2.morphologyEx(
        mask, cv2.MORPH_CLOSE, kernel
    )

    contours, _ = cv2.findContours(
        mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )

    valid = [
        c for c in contours
        if cv2.contourArea(c) > MIN_AREA
    ]

    if not valid:
        return

    largest = max(valid, key=cv2.contourArea)
    moments = cv2.moments(largest)

    if moments["m00"] == 0:
        return

    x = int(moments["m10"] / moments["m00"])
    y = int(moments["m01"] / moments["m00"])

    # Update highest and lowest positions
    data = measurements[label]

    if data["highest"] is None:
        data["highest"] = y
        data["lowest"] = y
    else:
        data["highest"] = min(data["highest"], y)
        data["lowest"] = max(data["lowest"], y)

    # Save recent positions
    trails[label].append((x, y))

    # Draw current position
    cv2.circle(frame, (x, y), 10, color, -1)

    cv2.putText(
        frame, label,
        (x + 12, y),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6, color, 2
    )

    # Draw movement trail
    for i in range(1, len(trails[label])):
        cv2.line(
            frame,
            trails[label][i - 1],
            trails[label][i],
            color,
            2
        )

    # Calculate movement range
    movement_range = data["lowest"] - data["highest"]

    return {
        "x": x,
        "y": y,
        "highest": data["highest"],
        "lowest": data["lowest"],
        "range": movement_range
    }


while True:

    success, frame = camera.read()

    if not success:
        break

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    yellow_lower = np.array([20, 100, 100])
    yellow_upper = np.array([35, 255, 255])

    blue_lower = np.array([90, 100, 100])
    blue_upper = np.array([130, 255, 255])

    right = track_stick(
        frame, hsv, yellow_lower, yellow_upper,
        "RIGHT", (0, 255, 255)
    )

    left = track_stick(
        frame, hsv, blue_lower, blue_upper,
        "LEFT", (255, 0, 0)
    )

    # Display measurements
    cv2.rectangle(frame, (10, 10), (390, 190), (30, 30, 30), -1)

    cv2.putText(
        frame, "STICK HEIGHT MEASUREMENTS",
        (20, 35), cv2.FONT_HERSHEY_SIMPLEX,
        0.55, (255, 255, 255), 2
    )

    for label, y_position in [("RIGHT", 75), ("LEFT", 140)]:

        data = measurements[label]

        if data["highest"] is not None:

            movement_range = data["lowest"] - data["highest"]

            cv2.putText(
                frame,
                f"{label}: Current Y = {trails[label][-1][1]}",
                (20, y_position),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5, (255, 255, 255), 1
            )

            cv2.putText(
                frame,
                f"Range: {movement_range} pixels",
                (20, y_position + 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5, (0, 255, 0), 1
            )

    cv2.imshow("AI Drum Coach - Height Tracking", frame)

    key = cv2.waitKey(1) & 0xFF

    # Press R to reset measurements
    if key == ord("r"):
        for label in measurements:
            measurements[label] = {
                "highest": None,
                "lowest": None
            }
            trails[label].clear()

    # Press Q to quit
    if key == ord("q"):
        break

camera.release()
cv2.destroyAllWindows()
