
import cv2
import numpy as np

camera = cv2.VideoCapture(0)

if not camera.isOpened():
    print("Camera not found!")
    exit()

while True:
    success, frame = camera.read()

    if not success:
        break

    # Convert camera image to HSV color space
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    # Yellow color range
    yellow_lower = np.array([20, 100, 100])
    yellow_upper = np.array([35, 255, 255])

    # Blue color range
    blue_lower = np.array([90, 100, 100])
    blue_upper = np.array([130, 255, 255])

    # Detect yellow and blue
    yellow_mask = cv2.inRange(hsv, yellow_lower, yellow_upper)
    blue_mask = cv2.inRange(hsv, blue_lower, blue_upper)

    # Find colored areas
    yellow_objects, _ = cv2.findContours(
        yellow_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )

    blue_objects, _ = cv2.findContours(
        blue_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )

    # Draw tracking circles
    for obj in yellow_objects:
        if cv2.contourArea(obj) > 30:
            x, y, w, h = cv2.boundingRect(obj)
            cv2.circle(frame, (x + w // 2, y + h // 2), 12, (0, 255, 255), 3)
            cv2.putText(frame, "RIGHT", (x, y - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)

    for obj in blue_objects:
        if cv2.contourArea(obj) > 30:
            x, y, w, h = cv2.boundingRect(obj)
            cv2.circle(frame, (x + w // 2, y + h // 2), 12, (255, 0, 0), 3)
            cv2.putText(frame, "LEFT", (x, y - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 0), 2)

    cv2.imshow("AI Drum Coach - Color Tracking", frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

camera.release()
cv2.destroyAllWindows()
