# V.E.R.I.T.A.S Backend - Image Analysis Only

Backend for deepfake image detection.

## Setup

1. Create virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Copy environment file:
```bash
cp .env.example .env
```

4. Copy remaining model files from genai-media-verifier:
```bash
# Copy these files from D:\genai-media-verifier\backend\models\ to D:\Veritas\backend\models\:
# - face_analyzer.py
# - frequency_analyzer.py  
# - metadata_analyzer.py
# - progress_tracker.py
```

5. Run the server:
```bash
python main.py
```

Server will start on http://localhost:8000

## API Endpoints

- `GET /` - API info
- `GET /health` - Health check
- `POST /analyze/image` - Quick image analysis
- `POST /analyze/image/comprehensive` - Comprehensive image analysis
- `GET /analyze/progress` - SSE progress updates

## Frontend Connection

Make sure frontend's `.env.local` has:
```
NEXT_PUBLIC_API_URL=http://localhost:8000
```
