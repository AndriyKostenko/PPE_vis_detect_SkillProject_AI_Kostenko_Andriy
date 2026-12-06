from contextlib import asynccontextmanager
from datetime import datetime

import uvicorn
from fastapi import FastAPI, Request, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from fastapi.exceptions import ResponseValidationError, RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from settings import settings
from routes.detect_routes import detect_router
from routes.report_routes import report_router
from inference import inference_manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Warm up the model before serving, so the first /detect request isn't slower than the rest."""
    await run_in_threadpool(inference_manager.warmup)
    yield


app = FastAPI(title="PPE Vision Detection App",
              version="0.0.1",
              lifespan=lifespan)


@app.get("/health", tags=["Health Check"])
async def health_check():
    """
    A simple health check endpoint to verify that the service is running.
    """
    return JSONResponse(
        content={
            "status": "ok",
            "timestamp": datetime.now().isoformat(),
            "service": "ppe-vision-detection"
        },
        status_code=200,
        headers={"Cache-Control": "no-cache"}
    )


def add_exception_handlers(app: FastAPI):
    """
    This function adds exception handlers to the FastAPI application.
    """

    @app.exception_handler(ValidationError)
    async def validation_exception_handler(request: Request, exc: ValidationError):
        """Custom exception handler for Pydantic validation errors"""
        return JSONResponse(
            status_code=422,
            content={
                "detail": "Validation error",
                "errors": [{"field": err["loc"][0], "message": err["msg"]} for err in exc.errors()],
                "timestamp": datetime.now().isoformat(),
                "path": request.url.path
            }
        )

    # Custom Exception handlers for Pydantic validation errors in request and response
    @app.exception_handler(ResponseValidationError)
    async def validation_response_exception_handler(request: Request, exc: ResponseValidationError):
        """Custom exception handler for response validation errors"""
        return JSONResponse(
            status_code=422,
            content={
                "detail": "Validation response error",
                "errors": [{"field": err["loc"][0], "message": err["msg"]} for err in exc.errors()],
                "timestamp": datetime.now().isoformat(),
                "path": request.url.path
            }
        )

    # Custom Exception handlers for Pydantic validation errors in request and response
    @app.exception_handler(RequestValidationError)
    async def validation_request_exception_handler(request: Request, exc: RequestValidationError):
        """Custom exception handler for request validation errors"""
        return JSONResponse(
            status_code=422,
            content={
                "detail": "Validation request error",
                "errors": [{"field": err["loc"][0], "message": err["msg"]} for err in exc.errors()],
                "timestamp": datetime.now().isoformat(),
                "path": request.url.path
            }
        )

# adding exception handlers to the app
add_exception_handlers(app)


# CORS or "Cross-Origin Resource Sharing" is a mechanism that
# allows restricted resources on a web page to be requested from another domain
# outside the domain from which the first resource was served.
# Since we will be running only locally, we will allow all origins.
# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=settings.CORS_ALLOWED_ORIGINS,
#     allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
#     allow_methods=settings.CORS_ALLOWED_METHODS,
#     allow_headers=settings.CORS_ALLOWED_HEADERS,
# )
#


# Temporary test code
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # Allow everything for a quick test
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# including all the routers to the app
app.include_router(detect_router, prefix="/api/v1")
app.include_router(report_router, prefix="/api/v1")

# Static files serving for PDF reports
app.mount("/pdf_reports", StaticFiles(directory="pdf_reports"), name="pdf_reports")



if __name__ == "__main__":
    uvicorn.run(app, host=settings.APP_HOST, port=settings.APP_PORT)
