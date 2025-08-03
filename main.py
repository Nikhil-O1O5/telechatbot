from dotenv import load_dotenv
import os
from groq import Groq
import sys
import logging
from aiogram import Bot, Dispatcher, types, executor
from aiogram.types import ParseMode
from collections import defaultdict
from datetime import datetime, timedelta

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
MAX_CONTEXT_MESSAGES = 20
CONTEXT_TIMEOUT_HOURS = 2

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ConversationManager:
    def __init__(self):
        self.conversations = defaultdict(list)
        self.last_activity = defaultdict(datetime)
        
    def add_message(self, chat_id: int, role: str, content: str):
        current_time = datetime.now()
        
        if (chat_id in self.last_activity and 
            current_time - self.last_activity[chat_id] > timedelta(hours=CONTEXT_TIMEOUT_HOURS)):
            self.clear_conversation(chat_id)
        
        self.conversations[chat_id].append({
            "role": role,
            "content": content,
            "timestamp": current_time
        })
        
        if len(self.conversations[chat_id]) > MAX_CONTEXT_MESSAGES:
            self.conversations[chat_id] = self.conversations[chat_id][-MAX_CONTEXT_MESSAGES:]
        
        self.last_activity[chat_id] = current_time
    
    def get_messages(self, chat_id: int):
        messages = []
        
        messages.append({
            "role": "system",
            "content": "You are a helpful AI assistant. Maintain context from previous messages in this conversation."
        })
        
        for msg in self.conversations[chat_id]:
            messages.append({
                "role": msg["role"],
                "content": msg["content"]
            })
        
        return messages
    
    def clear_conversation(self, chat_id: int):
        if chat_id in self.conversations:
            del self.conversations[chat_id]
        if chat_id in self.last_activity:
            del self.last_activity[chat_id]
        logger.info(f"Cleared conversation for chat {chat_id}")
    
    def get_conversation_stats(self, chat_id: int):
        if chat_id not in self.conversations:
            return "No conversation history."
        
        total_messages = len(self.conversations[chat_id])
        last_activity = self.last_activity.get(chat_id, datetime.min)
        time_since_last = datetime.now() - last_activity
        
        return f"📊 **Conversation Stats:**\n" \
               f"• Messages in context: {total_messages}/{MAX_CONTEXT_MESSAGES}\n" \
               f"• Last activity: {time_since_last.seconds // 60} minutes ago\n" \
               f"• Auto-clear timeout: {CONTEXT_TIMEOUT_HOURS} hours"

conversation_manager = ConversationManager()
model_name = "llama-3.3-70b-versatile"
bot = Bot(token=TELEGRAM_BOT_TOKEN)
dp = Dispatcher(bot)

try:
    groq_client = Groq(api_key=GROQ_API_KEY)
    logger.info("Groq client initialized successfully")
except Exception as e:
    logger.error(f"Failed to initialize Groq client: {e}")
    sys.exit(1)

@dp.message_handler(commands=['start'])
async def start_command(message: types.Message):
    welcome_text = """
🤖 **Welcome to the Enhanced AI Chatbot!**

I'm powered by Groq's Llama model and I can maintain context throughout our conversation.

**Available Commands:**
• `/help` - Show available commands
• `/clear` - Clear conversation history
• `/stats` - Show conversation statistics
• `/info` - Show bot information

Just send me any message to start chatting! 💬
    """
    await message.answer(welcome_text, parse_mode=ParseMode.MARKDOWN)

@dp.message_handler(commands=['help'])
async def help_command(message: types.Message):
    help_text = """
🆘 **Bot Commands Help**

**Basic Commands:**
• `/start` - Welcome message and bot introduction
• `/help` - Show this help message
• `/clear` - Clear conversation history and start fresh
• `/stats` - Show conversation statistics
• `/info` - Show bot and model information

**Features:**
✅ Maintains conversation context
✅ Auto-clears old conversations (after 2 hours)
✅ Limits context to last 20 messages for performance
✅ Error handling and logging

**Tips:**
• The bot remembers your previous messages
• Use `/clear` if you want to start a new topic
• Context automatically clears after 2 hours of inactivity
    """
    await message.answer(help_text, parse_mode=ParseMode.MARKDOWN)

@dp.message_handler(commands=['clear'])
async def clear_command(message: types.Message):
    conversation_manager.clear_conversation(message.chat.id)
    await message.answer(
        "🧹 **Context Cleared!**\n\nPast conversation history has been cleared. "
        "We can start fresh now!", 
        parse_mode=ParseMode.MARKDOWN
    )

@dp.message_handler(commands=['stats'])
async def stats_command(message: types.Message):
    stats = conversation_manager.get_conversation_stats(message.chat.id)
    await message.answer(stats, parse_mode=ParseMode.MARKDOWN)

@dp.message_handler(commands=['info'])
async def info_command(message: types.Message):
    info_text = f"""
ℹ️ **Bot Information**

**Model:** {model_name}
**API Provider:** Groq
**Context Limit:** {MAX_CONTEXT_MESSAGES} messages
**Auto-clear:** {CONTEXT_TIMEOUT_HOURS} hours
**Framework:** aiogram + Python

**Features:**
• Conversation context management
• Automatic context cleanup
• Error handling and recovery
• User-specific conversations
• Performance optimized
    """
    await message.answer(info_text, parse_mode=ParseMode.MARKDOWN)

@dp.message_handler(content_types=['text'])
async def handle_message(message: types.Message):
    chat_id = message.chat.id
    user_message = message.text
    
    try:
        conversation_manager.add_message(chat_id, "user", user_message)
        
        await bot.send_chat_action(chat_id, types.ChatActions.TYPING)
        
        messages = conversation_manager.get_messages(chat_id)
        
        response = groq_client.chat.completions.create(
            model=model_name,
            messages=messages,
            max_tokens=1000,
            temperature=0.7,
            top_p=0.9,
            stream=False
        )
        
        bot_response = response.choices[0].message.content
        
        conversation_manager.add_message(chat_id, "assistant", bot_response)
        
        await message.answer(bot_response)
        
        logger.info(f"Processed message for chat {chat_id}")
        
    except Exception as e:
        error_message = f"❌ **Error occurred:** {str(e)}\n\nPlease try again or use /clear to reset the conversation."
        await message.answer(error_message, parse_mode=ParseMode.MARKDOWN)
        logger.error(f"Error processing message for chat {chat_id}: {e}")

@dp.errors_handler()
async def errors_handler(update, exception):
    logger.error(f"Update {update} caused error {exception}")
    return True

def main():
    if not GROQ_API_KEY:
        logger.error("GROQ_API_KEY environment variable is not set!")
        sys.exit(1)
    
    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN environment variable is not set!")
        sys.exit(1)
    
    logger.info("Starting Enhanced Telegram Bot...")
    logger.info(f"Using model: {model_name}")
    logger.info(f"Context limit: {MAX_CONTEXT_MESSAGES} messages")
    logger.info(f"Auto-clear timeout: {CONTEXT_TIMEOUT_HOURS} hours")
    
    try:
        executor.start_polling(dp, skip_updates=True)
    except Exception as e:
        logger.error(f"Failed to start bot: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()