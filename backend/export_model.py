"""
Export the trained PyTorch model to OpenVINO format for faster CPU inference.

Writes `trained_models/best_ppe_model_openvino_model/` next to the .pt file, which
`InferenceManager` picks up automatically. Runs during the Docker build; run it manually
(`python export_model.py`) after retraining the model when running the backend locally.
"""
from pathlib import Path

from ultralytics import YOLO

from settings import settings


def export_openvino(pt_path: Path) -> Path:
    """Export a YOLO .pt model to OpenVINO IR with a static input size of MODEL_IMG_SIZE."""
    output_dir = Path(YOLO(pt_path).export(format="openvino", imgsz=settings.MODEL_IMG_SIZE))
    if not any(output_dir.glob("*.xml")):
        raise RuntimeError(f"OpenVINO export did not produce a model in {output_dir}")
    return output_dir


if __name__ == "__main__":
    print(f"Exported: {export_openvino(settings.BASE_DIR / 'trained_models' / 'best_ppe_model.pt')}")
