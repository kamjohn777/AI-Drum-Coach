
import cv2
import numpy as np

print("AI Drum Coach starting...")

# Open the default camera
camera = cv2.VideoCapture(0)

if not camera.isOpened():
    print("Could not access camera.")
    exit()

print("Camera connected! Press Q to quit.")

while True:
    success, frame = camera.read()

    if not success:
        print("Could not read camera frame.")
        break

    cv2.imshow("AI Drum Coach - Live Camera", frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

camera.release()
cv2.destroyAllWindows()
