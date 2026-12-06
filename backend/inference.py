import threading
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import torch
from ultralytics import YOLO

from logger import logger, Logger
from settings import Settings, settings


@dataclass
class DetectionResult:
    """Everything the /detect endpoint needs, produced by a single model pass."""
    detections: list[dict]
    violations: int  # "head" boxes: a person without a helmet
    compliances: int  # "helmet" boxes
    annotated_jpeg: bytes


class InferenceManager:
    """
    Manages the inference process using a pre-trained YOLO model.

    On CPU it prefers the OpenVINO export of the model (`<name>_openvino_model/` next to the .pt,
    created by `export_model.py`), which is ~3.5x faster than PyTorch for the same weights.
    """
    def __init__(self, model_path: str, settings: Settings, logger: Logger):
        self.model_path = Path(model_path)
        if not self.model_path.exists():
            logger.error(f"Model path {self.model_path} does not exist.")
            raise FileNotFoundError(f"Model path {self.model_path} does not exist.")

        self.settings = settings
        self.logger = logger
        self.device = self._detect_device()
        self.runtime_model_path = self._resolve_runtime_model()
        self.model = YOLO(self.runtime_model_path, task="detect")
        self.confidence_threshold = self.settings.CONFIDENCE_THRESHOLD
        self.iou_threshold = self.settings.IOU_THRESHOLD
        self.img_size = self.settings.MODEL_IMG_SIZE
        # A single model instance is shared by all requests (they run in FastAPI's threadpool).
        # YOLO models are not thread-safe, so predict() calls are serialized. Inference is
        # CPU-bound and already uses every core, so running it in parallel would not be faster.
        self._lock = threading.Lock()
        self.logger.info(f"Loaded model for inference: {self.runtime_model_path} (device: {self.device})")

    @property
    def classes(self) -> dict[int, str]:
        """Class id -> name. Read lazily: for exported models, reading names before the first
        predict() makes Ultralytics load the whole model a second time just to get them."""
        return self.model.names

    def _detect_device(self) -> str:
        """Detect if CUDA is available for inference."""
        return 'cuda' if torch.cuda.is_available() else 'cpu'

    def _resolve_runtime_model(self) -> Path:
        """Pick the fastest available model: OpenVINO on CPU, PyTorch on GPU or as a fallback."""
        if self.device == "cuda" or self.settings.INFERENCE_RUNTIME != "openvino":
            return self.model_path
        openvino_dir = self.model_path.with_name(f"{self.model_path.stem}_openvino_model")
        if openvino_dir.is_dir():
            return openvino_dir
        self.logger.warning(f"OpenVINO model not found at {openvino_dir}, falling back to slower "
                            f"PyTorch inference. Create it with: python export_model.py")
        return self.model_path

    def predict(self, image: np.ndarray):
        """Run inference on a BGR image array."""
        with self._lock:
            return self.model.predict(source=image,
                                      device=self.device,
                                      imgsz=self.img_size,
                                      conf=self.confidence_threshold,
                                      iou=self.iou_threshold,
                                      verbose=False)

    def warmup(self) -> None:
        """Run one dummy inference so the first real request doesn't pay the model setup cost."""
        start = time.perf_counter()
        self.predict(np.zeros((self.img_size, self.img_size, 3), dtype=np.uint8))
        self.logger.info(f"Model warm-up finished in {(time.perf_counter() - start) * 1000:.0f} ms")

    def detect(self, image_bytes: bytes) -> DetectionResult:
        """Decode an uploaded image, run one inference pass and return detections + annotated JPEG."""
        image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("Uploaded file could not be decoded as an image.")

        start = time.perf_counter()
        result = self.predict(image)[0]

        detections = []
        violations = 0
        compliances = 0
        boxes = result.boxes
        for cls_id, confidence, bbox in zip(boxes.cls.tolist(), boxes.conf.tolist(), boxes.xyxy.tolist()):
            class_name = result.names[int(cls_id)]
            detections.append({
                "class": class_name,
                "confidence": round(confidence, 2),
                "bbox": [round(coord) for coord in bbox]  # [x_min, y_min, x_max, y_max]
            })
            if class_name == "head":
                violations += 1
            elif class_name == "helmet":
                compliances += 1

        encoded, annotated_jpeg = cv2.imencode(".jpg", result.plot())
        if not encoded:
            raise RuntimeError("Failed to encode the annotated image.")

        self.logger.info(f"Detected {len(detections)} objects in {(time.perf_counter() - start) * 1000:.0f} ms")
        return DetectionResult(detections=detections,
                               violations=violations,
                               compliances=compliances,
                               annotated_jpeg=annotated_jpeg.tobytes())


inference_manager = InferenceManager(model_path=str(settings.BASE_DIR / "trained_models" / "best_ppe_model.pt"),
                                     settings=settings,
                                     logger=logger)


if __name__ == "__main__":
    test_image_path = settings.BASE_DIR / "uploads" / "test_img_2.jpeg"
    detection = inference_manager.detect(test_image_path.read_bytes())
    print(detection.detections, detection.violations, detection.compliances)
    print("Model classes: ", inference_manager.classes)
