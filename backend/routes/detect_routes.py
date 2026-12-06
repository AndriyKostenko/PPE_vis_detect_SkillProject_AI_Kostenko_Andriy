from uuid import uuid4
import base64

from fastapi import APIRouter, UploadFile, File, HTTPException, status
from fastapi.concurrency import run_in_threadpool

from schemas.detect_schemas import ImageUploadSchema, DetectionResponseSchema, DetectionSummarySchema
from inference import inference_manager

detect_router = APIRouter(tags=["PPE Detection endpoints"])


# TODO: create an ImageService class to handle image processing logic
# TODO: create a custom exceptions for clearbetter error handling
@detect_router.post("/detect",
                    status_code=status.HTTP_201_CREATED,
                    response_model=DetectionResponseSchema,
                    summary="Detect Personal Protective Equipment (PPE) in an uploaded image",
                    description="This endpoint accepts an image file upload and performs PPE detection on the image. Supported image formats are JPEG, PNG  with a maximum size of 2 MB.")
async def detect_ppe(file: UploadFile = File(...)):
    try:
        content = await file.read()

        #validating the image file
        ImageUploadSchema(
            filename=file.filename,
            content_type=file.content_type,
            size=len(content)
        )

        unique_filename = f"{uuid4()}_{file.filename}"

        # Inference is CPU-bound and blocking: run it in the threadpool so the event loop
        # keeps serving other requests (health checks, reports) while the model works.
        result = await run_in_threadpool(inference_manager.detect, content)

        return DetectionResponseSchema(
            image_id=unique_filename,
            detections=result.detections,
            summary=DetectionSummarySchema(
                helmet_count=result.compliances,
                no_helmet_count=result.violations
            ),
            annotated_image=base64.b64encode(result.annotated_jpeg).decode('utf-8')
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"An unexpected error occurred while processing the file: {str(e)}")
