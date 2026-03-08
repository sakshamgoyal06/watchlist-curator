"""WhatsApp webhook routes for Twilio integration."""

import logging
from fastapi import APIRouter, Request, Form, HTTPException, Header
from fastapi.responses import PlainTextResponse
from typing import Optional
import asyncio

from services.twilio_service import get_twilio_service
from agents.orchestrator import MovieRecommendationOrchestrator
from app.config import get_settings
from db.sqlite import get_db, DatabaseOperations

logger = logging.getLogger(__name__)
router = APIRouter()
settings = get_settings()


@router.post("/whatsapp")
async def whatsapp_webhook(
    request: Request,
    Body: str = Form(...),
    From: str = Form(...),
    ProfileName: Optional[str] = Form(None),
    MessageSid: Optional[str] = Form(None),
    NumMedia: Optional[str] = Form("0"),
    x_twilio_signature: Optional[str] = Header(None)
):
    """Handle incoming WhatsApp messages from Twilio webhook."""
    
    logger.info(f"Received WhatsApp message from {From}: {Body}")
    
    try:
        twilio_service = get_twilio_service()
        
        # Extract user information
        webhook_data = await request.form()
        user_info = twilio_service.extract_user_info(dict(webhook_data))
        
        if not user_info.get('from_whatsapp'):
            logger.warning(f"Non-WhatsApp message received: {From}")
            return PlainTextResponse("Message not from WhatsApp", status_code=200)
        
        # Validate request (optional in sandbox mode)
        if settings.webhook_url and x_twilio_signature:
            full_url = str(request.url)
            is_valid = twilio_service.validate_request(
                full_url,
                dict(webhook_data),
                x_twilio_signature
            )
            if not is_valid:
                logger.warning("Invalid Twilio signature")
                # In production, you might want to return 403 here
                # For development/sandbox, we'll continue
        
        # Handle media messages
        media_items = twilio_service.handle_media_messages(dict(webhook_data))
        if media_items:
            _log_chat_message(
                user_id=user_info['phone_number'],
                direction="inbound",
                message_text=user_info.get('message_body', ''),
                message_sid=user_info.get('message_sid'),
                metadata={"media_items": media_items, "profile_name": user_info.get("user_name")},
            )
            # For now, we'll just acknowledge media messages
            response_text = "I can see you sent media! For now, I only handle text messages about movie recommendations. Try asking me 'I want a funny movie' or 'Add Inception to my watchlist'! 🎬"
            await send_async_response(user_info['phone_number'], response_text)
            return PlainTextResponse("Media message acknowledged", status_code=200)
        
        # Process the message with the orchestrator
        if user_info['message_body'].strip():
            _log_chat_message(
                user_id=user_info['phone_number'],
                direction="inbound",
                message_text=user_info['message_body'],
                message_sid=user_info.get('message_sid'),
                metadata={
                    "from": From,
                    "profile_name": user_info.get("user_name"),
                    "num_media": NumMedia,
                },
            )
            # Run orchestrator in background
            asyncio.create_task(
                process_message_async(
                    user_info['phone_number'],
                    user_info['message_body'],
                    user_info.get('user_name', '')
                )
            )
        
        # Return immediate response to Twilio
        return PlainTextResponse("Message received", status_code=200)
        
    except Exception as e:
        logger.error(f"Error processing WhatsApp webhook: {e}")
        return HTTPException(status_code=500, detail="Internal server error")


async def process_message_async(user_phone: str, message_body: str, user_name: str = ""):
    """Process message asynchronously with the agent orchestrator."""
    
    try:
        logger.info(f"Processing message from {user_phone}: {message_body}")
        
        # Initialize orchestrator
        orchestrator = MovieRecommendationOrchestrator()
        
        # Process message
        response = await orchestrator.process_user_message(
            user_id=user_phone,
            message=message_body,
            user_name=user_name
        )
        
        # Send response back to user
        await send_async_response(user_phone, response)
        _log_chat_message(
            user_id=user_phone,
            direction="outbound",
            message_text=response,
            metadata={"source": "orchestrator_response"},
        )
        
        logger.info(f"Successfully processed and responded to {user_phone}")
        
    except Exception as e:
        logger.error(f"Error in async message processing: {e}")
        # Send error message to user
        error_message = "Sorry, I'm having trouble processing your request right now. Please try again in a moment! 🤔"
        await send_async_response(user_phone, error_message)
        _log_chat_message(
            user_id=user_phone,
            direction="outbound",
            message_text=error_message,
            metadata={"source": "orchestrator_error"},
        )


async def send_async_response(user_phone: str, message: str):
    """Send response message asynchronously."""
    
    try:
        twilio_service = get_twilio_service()
        
        # Add WhatsApp prefix if not present
        if not user_phone.startswith('whatsapp:'):
            user_phone = f'whatsapp:{user_phone}'
        
        # Handle long messages by splitting them
        success = twilio_service.send_long_message(user_phone, message)
        
        if success:
            logger.info(f"Response sent successfully to {user_phone}")
        else:
            logger.error(f"Failed to send response to {user_phone}")
            
    except Exception as e:
        logger.error(f"Error sending async response: {e}")


@router.get("/whatsapp")
async def whatsapp_webhook_get():
    """Handle GET requests to WhatsApp webhook (for verification)."""
    return {
        "message": "WhatsApp webhook is active",
        "service": "Movie Recommendation Agent"
    }


@router.post("/test-message")
async def test_message(
    phone_number: str,
    message: str
):
    """Test endpoint for sending WhatsApp messages (development only)."""
    
    if not settings.debug:
        raise HTTPException(status_code=404, detail="Not found")
    
    try:
        twilio_service = get_twilio_service()
        
        success = twilio_service.send_long_message(phone_number, message)
        
        if success:
            return {"status": "success", "message": "Test message sent"}
        else:
            return {"status": "error", "message": "Failed to send test message"}
            
    except Exception as e:
        logger.error(f"Error in test message: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/webhook-status")
async def webhook_status():
    """Get webhook status information."""
    return {
        "status": "active",
        "webhook_url": settings.webhook_url,
        "service": settings.app_name,
        "version": "1.0.0"
    }


@router.get("/chat-transcripts/{user_id}")
async def chat_transcripts(user_id: str, limit: int = 20):
    """Debug endpoint to inspect recent transcript entries for a user."""
    if not settings.debug:
        raise HTTPException(status_code=404, detail="Not found")
    db = get_db()
    try:
        db_ops = DatabaseOperations(db)
        rows = db_ops.get_recent_chat_transcripts(user_id=user_id, limit=max(1, min(limit, 200)))
        return {
            "user_id": user_id,
            "count": len(rows),
            "items": [
                {
                    "id": row.id,
                    "direction": row.direction,
                    "channel": row.channel,
                    "message_sid": row.message_sid,
                    "message_text": row.message_text,
                    "metadata_json": row.metadata_json,
                    "created_at": str(row.created_at),
                }
                for row in rows
            ],
        }
    finally:
        db.close()


def _log_chat_message(
    user_id: str,
    direction: str,
    message_text: str,
    message_sid: Optional[str] = None,
    metadata: Optional[dict] = None,
):
    """Persist full chat transcript entries for debugging and analytics."""
    try:
        db = get_db()
        try:
            db_ops = DatabaseOperations(db)
            db_ops.log_chat_transcript(
                user_id=user_id,
                direction=direction,
                message_text=message_text,
                message_sid=message_sid,
                metadata=metadata,
            )
        finally:
            db.close()
    except Exception as exc:
        logger.warning("Failed to persist chat transcript: %s", exc)