
import cv2
import numpy as np

camera = cv2.VideoCapture(0)

if not camera.isOpened():
    print("Camera not found!")
    exit()

# Minimum size of a color detection
MIN_AREA = 100

# Clean up noise
kernel = np.ones((5, 5), np.uint8)

previous_positions = {
    "RIGHT": None,
    "LEFT": None
}

def track_stick(frame, hsv, lower, upper, label, color):

    mask = cv2.inRange(hsv, lower, upper)

    # Remove small patches and fill gaps
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(
        mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )

    valid = [
        c for c in contours
        if cv2.contourArea(c) > MIN_AREA
    ]

    if not valid:
        return None

    # Find largest matching region
    largest = max(valid, key=cv2.contourArea)

    moments = cv2.moments(largest)

    if moments["m00"] == 0:
        return None

    x = int(moments["m10"] / moments["m00"])
    y = int(moments["m01"] / moments["m00"])

    # Draw marker and coordinates
    cv2.circle(frame, (x, y), 10, color, -1)
    cv2.putText(
        frame, f"{label}: X={x} Y={y}",
        (20, 35 if label == "RIGHT" else 70),
        cv2.FONT_HERSHEY_SIMPLEX, 0.65, color, 2
    )

    # Compare with previous frame
    previous = previous_positions[label]

    if previous is not None:
        movement = y - previous[1]

        if movement < -3:
            direction = "UP"
        elif movement > 3:
            direction = "DOWN"
        else:
            direction = "STABLE"

        cv2.putText(
            frame, f"{label} Movement: {direction}",
            (20, 105 if label == "RIGHT" else 140),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2
        )

    previous_positions[label] = (x, y)

    return x, y


while True:

    success, frame = camera.read()

    if not success:
        break

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    # Yellow marker
    yellow_lower = np.array([20, 100, 100])
    yellow_upper = np.array([35, 255, 255])

    # Blue marker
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

    # Show camera center line
    height, width = frame.shape[:2]
    cv2.line(
        frame, (width // 2, 0),
        (width // 2, height), (255, 255, 255), 1
    )

    cv2.imshow("AI Drum Coach - Stick Tracking", frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

camera.release()
cv2.destroyAllWindows()
