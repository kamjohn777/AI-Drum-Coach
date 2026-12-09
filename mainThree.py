
import cv2
import numpy as np

camera = cv2.VideoCapture(0)

if not camera.isOpened():
    print("Camera not found!")
    exit()

# Clean up small detection noise
kernel = np.ones((5, 5), np.uint8)

def track_color(frame, hsv, lower, upper, label, color):
    mask = cv2.inRange(hsv, lower, upper)

    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(
        mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )

    # Find the largest matching object
    if contours:
        largest = max(contours, key=cv2.contourArea)
        area = cv2.contourArea(largest)

        if area > 100:
            moments = cv2.moments(largest)

            if moments["m00"] != 0:
                x = int(moments["m10"] / moments["m00"])
                y = int(moments["m01"] / moments["m00"])

                cv2.circle(frame, (x, y), 12, color, -1)
                cv2.putText(
                    frame, label, (x + 15, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2
                )

                return x, y

    return None


while True:
    success, frame = camera.read()

    if not success:
        break

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    yellow_lower = np.array([20, 100, 100])
    yellow_upper = np.array([35, 255, 255])

    blue_lower = np.array([90, 100, 100])
    blue_upper = np.array([130, 255, 255])

    right_stick = track_color(
        frame, hsv, yellow_lower, yellow_upper,
        "RIGHT", (0, 255, 255)
    )

    left_stick = track_color(
        frame, hsv, blue_lower, blue_upper,
        "LEFT", (255, 0, 0)
    )

    cv2.imshow("AI Drum Coach - Stick Tracking", frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

camera.release()
cv2.destroyAllWindows()
