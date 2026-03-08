"""Twilio service for WhatsApp message handling."""

import logging
from typing import Optional
from twilio.rest import Client
from twilio.twiml.messaging_response import MessagingResponse
from twilio.request_validator import RequestValidator

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class TwilioService:
    """Service for handling Twilio WhatsApp integration."""
    
    def __init__(self):
        self.client = Client(
            settings.twilio_account_sid,
            settings.twilio_auth_token
        )
        self.validator = RequestValidator(settings.twilio_auth_token)
        self.from_number = settings.twilio_phone_number
    
    def validate_request(self, url: str, params: dict, signature: str) -> bool:
        """Validate that the request is actually from Twilio."""
        try:
            return self.validator.validate(url, params, signature)
        except Exception as e:
            logger.error(f"Error validating Twilio request: {e}")
            return False
    
    def send_message(self, to_number: str, message_body: str) -> bool:
        """Send a WhatsApp message to a user."""
        try:
            # Ensure the 'to' number is in WhatsApp format
            if not to_number.startswith('whatsapp:'):
                to_number = f'whatsapp:{to_number}'
            
            message = self.client.messages.create(
                body=message_body,
                from_=self.from_number,
                to=to_number
            )
            
            logger.info(f"Message sent successfully: {message.sid}")
            return True
            
        except Exception as e:
            logger.error(f"Error sending WhatsApp message: {e}")
            return False
    
    def create_twiml_response(self, message_body: str) -> str:
        """Create a TwiML response for immediate reply."""
        try:
            response = MessagingResponse()
            response.message(message_body)
            return str(response)
        except Exception as e:
            logger.error(f"Error creating TwiML response: {e}")
            return ""
    
    def extract_user_info(self, webhook_data: dict) -> dict:
        """Extract user information from Twilio webhook data."""
        try:
            user_info = {
                'phone_number': webhook_data.get('From', '').replace('whatsapp:', ''),
                'user_name': webhook_data.get('ProfileName', ''),
                'message_body': webhook_data.get('Body', ''),
                'message_sid': webhook_data.get('MessageSid', ''),
                'account_sid': webhook_data.get('AccountSid', ''),
                'from_whatsapp': webhook_data.get('From', '').startswith('whatsapp:')
            }
            return user_info
        except Exception as e:
            logger.error(f"Error extracting user info: {e}")
            return {}
    
    def handle_media_messages(self, webhook_data: dict) -> Optional[list]:
        """Handle incoming media messages (images, documents, etc.)."""
        try:
            num_media = int(webhook_data.get('NumMedia', 0))
            if num_media == 0:
                return None
            
            media_items = []
            for i in range(num_media):
                media_url = webhook_data.get(f'MediaUrl{i}')
                media_type = webhook_data.get(f'MediaContentType{i}')
                
                if media_url:
                    media_items.append({
                        'url': media_url,
                        'content_type': media_type,
                        'index': i
                    })
            
            return media_items if media_items else None
            
        except Exception as e:
            logger.error(f"Error handling media messages: {e}")
            return None
    
    def format_long_message(self, message: str, max_length: int = 1500) -> list:
        """Split long messages into chunks for WhatsApp limits."""
        if len(message) <= max_length:
            return [message]
        
        chunks = []
        current_chunk = ""
        
        # Split by lines first to maintain formatting
        lines = message.split('\n')
        
        for line in lines:
            # If adding this line would exceed the limit
            if len(current_chunk) + len(line) + 1 > max_length:
                if current_chunk:
                    chunks.append(current_chunk.strip())
                    current_chunk = line + '\n'
                else:
                    # Single line is too long, split it by words
                    words = line.split(' ')
                    for word in words:
                        if len(current_chunk) + len(word) + 1 > max_length:
                            if current_chunk:
                                chunks.append(current_chunk.strip())
                                current_chunk = word + ' '
                            else:
                                # Single word is too long, truncate it
                                chunks.append(word[:max_length-3] + '...')
                                current_chunk = ""
                        else:
                            current_chunk += word + ' '
            else:
                current_chunk += line + '\n'
        
        if current_chunk.strip():
            chunks.append(current_chunk.strip())
        
        return chunks
    
    def send_long_message(self, to_number: str, message: str) -> bool:
        """Send a potentially long message, splitting if necessary."""
        try:
            chunks = self.format_long_message(message)
            
            for i, chunk in enumerate(chunks):
                if len(chunks) > 1:
                    # Add part indicator for multi-part messages
                    part_info = f"\n\n📄 Part {i+1}/{len(chunks)}" if i > 0 else f"📄 Part {i+1}/{len(chunks)}\n\n"
                    chunk_with_info = part_info + chunk if i > 0 else chunk + part_info
                else:
                    chunk_with_info = chunk
                
                success = self.send_message(to_number, chunk_with_info)
                if not success:
                    logger.error(f"Failed to send message part {i+1}/{len(chunks)}")
                    return False
            
            return True
            
        except Exception as e:
            logger.error(f"Error sending long message: {e}")
            return False


# Global service instance
twilio_service = TwilioService()


def get_twilio_service() -> TwilioService:
    """Get Twilio service instance."""
    return twilio_service