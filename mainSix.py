
import cv2
import numpy as np

camera = cv2.VideoCapture(0)

while True:
    success, frame = camera.read()

    if not success:
        break

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    yellow_lower = np.array([20, 70, 70])
    yellow_upper = np.array([40, 255, 255])

    blue_lower = np.array([95, 120, 70])
    blue_upper = np.array([135, 255, 255])
    

    yellow_mask = cv2.inRange(
        hsv, yellow_lower, yellow_upper
    )

    blue_mask = cv2.inRange(
        hsv, blue_lower, blue_upper
    )

    cv2.imshow("Original Camera", frame)
    cv2.imshow("Yellow Detection", yellow_mask)
    cv2.imshow("Blue Detection", blue_mask)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

camera.release()
cv2.destroyAllWindows()
