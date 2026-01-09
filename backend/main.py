from services.report_generator import generate_report, generate_comprehensive_report
from services.comprehensive_analyzer import analyze_image_comprehensive
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
import os
import shutil
import asyncio
import json
from queue import Queue
import time
from concurrent.futures import ThreadPoolExecutor

from utils.image_utils import preprocess_image
from models.deepfake_detector import predict_image
from models.progress_tracker import get_progress_tracker, reset_progress_tracker
import config


app = FastAPI(title="Deepfake Detection API - Image Only", version="1.0")

# Thread pool for running heavy analysis without blocking SSE
executor = ThreadPoolExecutor(max_workers=2)

# Enable CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

UPLOAD_DIR = config.UPLOAD_DIR
os.makedirs(UPLOAD_DIR, exist_ok=True)


def validate_file(file: UploadFile, allowed_extensions: set):
    """Validate file type and size"""
    file_ext = os.path.splitext(file.filename)[1].lower()
    
    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type. Allowed: {', '.join(allowed_extensions)}"
        )
    
    return True


@app.get("/")
async def root():
    """API root endpoint"""
    return {
        "message": "Deepfake Detection API - Image Only",
        "version": "1.0",
        "endpoints": {
            "health": "/health",
            "quick_image_analysis": "/analyze/image",
            "comprehensive_image_analysis": "/analyze/image/comprehensive"
        }
    }


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "features": {
            "neural_ensemble": config.NEURAL_ENSEMBLE_ENABLED,
            "frequency_analysis": config.FREQUENCY_ANALYSIS_ENABLED,
            "face_analysis": config.FACE_ANALYSIS_ENABLED,
            "metadata_analysis": config.METADATA_ANALYSIS_ENABLED
        }
    }


@app.post("/analyze/image")
async def analyze_image(file: UploadFile = File(...)):
    """
    Quick image analysis using single neural network.
    Faster but less comprehensive than /analyze/image/comprehensive
    """
    try:
        validate_file(file, config.ALLOWED_IMAGE_EXTENSIONS)
        
        path = os.path.join(UPLOAD_DIR, file.filename)
        
        with open(path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        image = preprocess_image(path)
        fake_prob = predict_image(image)
        
        if fake_prob > config.RISK_THRESHOLDS['high']:
            risk = "High"
        elif fake_prob > config.RISK_THRESHOLDS['medium']:
            risk = "Medium"
        else:
            risk = "Low"
        
        report = generate_report(
            media_type="image",
            fake_probability=fake_prob,
            risk_level=risk
        )
        
        # Cleanup
        try:
            os.remove(path)
        except:
            pass
        
        return {
            "fake_probability": round(fake_prob, 2),
            "risk_level": risk,
            "report": report,
            "analysis_type": "quick"
        }
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")


@app.post("/analyze/image/comprehensive")
async def analyze_image_comprehensive_endpoint(file: UploadFile = File(...)):
    """
    Comprehensive image analysis using all detection methods:
    - Neural network ensemble (multiple models)
    - Frequency domain analysis (FFT/DCT)
    - Facial analysis (landmarks, symmetry, texture)
    - Metadata forensics (EXIF, ELA)
    
    Slower but more accurate and robust.
    """
    try:
        validate_file(file, config.ALLOWED_IMAGE_EXTENSIONS)
        
        # Reset progress tracker for new analysis
        reset_progress_tracker()
        tracker = get_progress_tracker()
        
        path = os.path.join(UPLOAD_DIR, file.filename)
        
        with open(path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        tracker.update("File uploaded successfully")
        
        # Run comprehensive analysis in background thread to not block SSE
        loop = asyncio.get_event_loop()
        results = await loop.run_in_executor(
            executor,
            analyze_image_comprehensive,
            path
        )
        
        # Check for errors
        if results is None or 'error' in results:
            error_msg = results.get('error', 'Analysis failed') if results else 'Analysis returned no results'
            raise HTTPException(status_code=500, detail=error_msg)
        
        # Generate detailed report
        report = generate_comprehensive_report(results)
        
        # Cleanup
        try:
            os.remove(path)
        except:
            pass
        
        # Build response with safe defaults
        response = {
            "final_score": round(results.get('final_score', 0.5), 3),
            "risk_level": results.get('risk_level', 'Unknown'),
            "confidence": round(results.get('confidence', 0.0), 3),
            "analysis_type": "comprehensive",
            "report": report
        }
        
        # Add detailed breakdown if enabled
        if config.ENABLE_DETAILED_BREAKDOWN:
            response["analysis_breakdown"] = {
                "neural_network": results.get('neural_network'),
                "frequency_domain": results.get('frequency_domain'),
                "facial_analysis": results.get('facial_analysis'),
                "metadata_forensics": results.get('metadata_forensics')
            }
        
        tracker.update("Complete!")
        
        return response
    
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Comprehensive analysis failed: {str(e)}")


@app.get("/analyze/progress")
async def get_analysis_progress():
    """
    Server-Sent Events endpoint for real-time progress updates
    """
    async def event_generator():
        tracker = get_progress_tracker()
        message_queue = Queue()
        last_heartbeat = time.time()
        
        def callback(message):
            try:
                message_queue.put(message)
            except Exception as e:
                print(f"Callback error: {e}")
        
        tracker.add_callback(callback)
        
        try:
            while True:
                try:
                    # Check for new messages with timeout
                    if not message_queue.empty():
                        message = message_queue.get_nowait()
                        data = json.dumps({'message': message})
                        yield f"data: {data}\n\n"
                        last_heartbeat = time.time()
                    else:
                        # Send heartbeat every 15 seconds to keep connection alive
                        current_time = time.time()
                        if current_time - last_heartbeat > 15:
                            yield f": heartbeat\n\n"
                            last_heartbeat = current_time
                        
                        # Small sleep to prevent CPU spinning
                        await asyncio.sleep(0.1)
                        
                except Exception as e:
                    print(f"SSE error: {e}")
                    await asyncio.sleep(0.1)
                    
        except (asyncio.CancelledError, GeneratorExit) as e:
            # Client disconnected - clean up gracefully
            print(f"SSE connection closed: {type(e).__name__}")
        finally:
            # Always try to remove callback on exit
            try:
                if callback in tracker.callbacks:
                    tracker.callbacks.remove(callback)
            except Exception as e:
                print(f"Cleanup error: {e}")
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "Access-Control-Allow-Origin": "*",
        }
    )


@app.on_event("startup")
async def startup_event():
    """Initialize models on startup"""
    print("Initializing deepfake detection system (Image Only)...")
    print(f"Device: {config.MODEL_CONFIG['device']}")
    print(f"Features enabled:")
    print(f"  - Neural Ensemble: {config.NEURAL_ENSEMBLE_ENABLED}")
    print(f"  - Frequency Analysis: {config.FREQUENCY_ANALYSIS_ENABLED}")
    print(f"  - Face Analysis: {config.FACE_ANALYSIS_ENABLED}")
    print(f"  - Metadata Analysis: {config.METADATA_ANALYSIS_ENABLED}")
    
    # Preload models
    if config.NEURAL_ENSEMBLE_ENABLED:
        from models.ensemble_detector import get_ensemble_detector
        get_ensemble_detector()
    
    if config.FACE_ANALYSIS_ENABLED:
        from models.face_analyzer import get_face_analyzer
        get_face_analyzer()
    
    print("\nSystem ready!")


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    host = os.getenv("HOST", "0.0.0.0")
    uvicorn.run(app, host=host, port=port)
