"""Detect faces or hands on CPU using the specified local detection weights."""

import argparse
from contextlib import redirect_stdout
from io import BytesIO
import json
import os
from pathlib import Path
import sys

from PIL import Image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weights", type=Path)
    parser.add_argument("confidence", type=float)
    args = parser.parse_args()
    os.environ["YOLO_AUTOINSTALL"] = "False"
    with redirect_stdout(sys.stderr):
        from ultralytics import YOLO

        detector = YOLO(str(args.weights))
        with Image.open(BytesIO(sys.stdin.buffer.read())) as image:
            result = detector.predict(image.convert("RGB"), conf=args.confidence, device="cpu", verbose=False)[0]
        boxes = result.boxes.xyxy.tolist()
    print(json.dumps(boxes))


if __name__ == "__main__":
    main()
