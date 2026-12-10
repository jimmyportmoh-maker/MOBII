"""MOBII AI Crop Diagnosis: private, account-scoped image analysis and history."""
import os, json, uuid, base64, logging
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
import httpx
from .db import get_db
from .models import User, CropDiagnosis
from .security import current_user

router = APIRouter()
logger = logging.getLogger(__name__)
UPLOADS = Path(__file__).resolve().parent.parent / "private_uploads" / "crop_diagnosis"
UPLOADS.mkdir(parents=True, exist_ok=True)
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MIME_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}

def _record(row):
    try:
        analysis = json.loads(row.analysis_json or "{}")
    except (TypeError, ValueError):
        analysis = {}
    return {
        "id": row.id, "crop_name": row.crop_name, "location": row.location,
        "photo_url": f"/api/crop/history/{row.id}/photo",
        "analysis": analysis, "created_at": row.created_at.isoformat() if row.created_at else None,
    }

@router.post("/api/crop/diagnose")
async def diagnose_crop(
    file: UploadFile = File(...),
    crop_name: str = Form(""),
    location: str = Form(""),
    notes: str = Form(""),
    u: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(503, "AI crop diagnosis is not configured yet. Add OPENAI_API_KEY to the MOBII Render environment.")
    ext = Path(file.filename or "").suffix.lower()
    if ext not in MIME_TYPES:
        raise HTTPException(400, "Upload a JPG, PNG or WEBP crop photo.")
    image = await file.read(MAX_IMAGE_BYTES + 1)
    if not image:
        raise HTTPException(400, "The selected image is empty.")
    if len(image) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Crop photos must be 8 MB or smaller.")
    mime = MIME_TYPES[ext]
    data_url = f"data:{mime};base64,{base64.b64encode(image).decode('ascii')}"
    prompt = (
        "You are an agricultural crop-health assistant. Examine the uploaded plant photo and "
        "return JSON only with keys: plant_identification, visible_symptoms, likely_causes, "
        "confidence (low/medium/high), analysis, immediate_next_steps, longer_term_care, "
        "prevention, when_to_contact_an_agronomist, information_needed. "
        "Be evidence-led: distinguish visible observations from possible causes; never claim certainty "
        "from one photo. If image quality or evidence is insufficient, say so and request clearer "
        "photos or missing details. Give practical, locally adaptable and safety-conscious guidance. "
        "Do not prescribe pesticide products, concentrations, or application rates; advise following "
        "local label directions and consulting a qualified agricultural extension officer for chemical "
        "treatment. Consider crop name, location and grower notes if supplied. Keep each list concise. "
        f"Grower crop name: {crop_name[:120]}. Location: {location[:160]}. Notes: {notes[:1200]}."
    )
    model = os.getenv("MOBII_CROP_AI_MODEL", "gpt-4.1-mini")
    payload = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "Return valid JSON only. Never invent certainty or claim laboratory confirmation."},
            {"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": data_url, "detail": "high"}},
            ]},
        ],
    }
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            response = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
            )
        response.raise_for_status()
        body = response.json()
        raw = body["choices"][0]["message"]["content"]
        analysis = json.loads(raw)
        if not isinstance(analysis, dict):
            raise ValueError("AI response was not a JSON object")
    except httpx.TimeoutException:
        raise HTTPException(504, "Crop analysis took too long. Please try again.")
    except httpx.HTTPStatusError as exc:
        # Log only non-secret diagnostic metadata. Never log request headers, API keys,
        # uploaded images, or the full prompt.
        status_code = exc.response.status_code
        request_id = exc.response.headers.get("x-request-id", "")
        logger.warning(
            "Crop AI provider request failed: status=%s request_id=%s",
            status_code, request_id[:100],
        )
        if status_code == 401:
            raise HTTPException(503, "Crop diagnosis is not configured correctly. The OpenAI API key in Render may be invalid or expired. Ask the MOBII administrator to check OPENAI_API_KEY.")
        if status_code == 403:
            raise HTTPException(503, "The OpenAI account or API key does not have permission to use the crop diagnosis model. Check API project access and billing.")
        if status_code == 404:
            raise HTTPException(503, "The configured crop diagnosis model was not found. Check MOBII_CROP_AI_MODEL in Render.")
        if status_code == 429:
            raise HTTPException(503, "Crop analysis has reached an API usage or rate limit. Check OpenAI API usage, billing and limits, then try again.")
        if status_code == 400:
            raise HTTPException(400, "The AI service rejected this image or request. Try a smaller, clear JPG, PNG or WEBP photo.")
        raise HTTPException(502, "The AI analysis service returned an error. Check the MOBII Render logs for the crop AI provider status and request ID.")
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(502, "The AI returned an unreadable result. Please try another clear crop photo.")

    stored = f"{uuid.uuid4().hex}{ext}"
    path = UPLOADS / stored
    path.write_bytes(image)
    record = CropDiagnosis(
        user_id=u.id, crop_name=crop_name.strip()[:120], location=location.strip()[:160],
        photo_path=str(path), photo_filename=(file.filename or "crop-photo")[:255],
        analysis_json=json.dumps(analysis, ensure_ascii=False), status="completed",
    )
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        try: path.unlink(missing_ok=True)
        except OSError: pass
        raise HTTPException(500, "Your diagnosis could not be saved. Please try again.")
    return _record(record)

@router.get("/api/crop/history")
def crop_history(u: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(CropDiagnosis).filter_by(user_id=u.id).order_by(CropDiagnosis.created_at.desc()).limit(100).all()
    return [_record(row) for row in rows]

@router.get("/api/crop/history/{record_id}")
def crop_history_item(record_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.query(CropDiagnosis).filter_by(id=record_id, user_id=u.id).first()
    if not row:
        raise HTTPException(404, "Diagnosis not found.")
    return _record(row)

@router.get("/api/crop/history/{record_id}/photo")
def crop_history_photo(record_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.query(CropDiagnosis).filter_by(id=record_id, user_id=u.id).first()
    if not row or not row.photo_path or not os.path.isfile(row.photo_path):
        raise HTTPException(404, "Crop photo not found.")
    return FileResponse(row.photo_path, filename=row.photo_filename or "crop-photo")
