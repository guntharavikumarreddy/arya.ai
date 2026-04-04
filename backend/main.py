from fastapi import FastAPI, UploadFile, File, Request, HTTPException
from pydantic import BaseModel
from backend.database import engine, SessionLocal
from backend.models import Base, Chat, User 
from fastapi.middleware.cors import CORSMiddleware
from passlib.context import CryptContext 
import PyPDF2
from PIL import Image
import pytesseract
import io
import os
import requests  
from groq import Groq  
from dotenv import load_dotenv 

# 🔥 LOAD ENVIRONMENT VARIABLES
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
print("API KEY:", "FOUND" if GROQ_API_KEY else "MISSING")
AV_API_KEY = os.environ.get("ALPHA_VANTAGE_API_KEY")
print("AV API KEY:", "FOUND" if AV_API_KEY else "MISSING")

# 🔥 PASSWORD HASHING
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=12)

app = FastAPI()

# Create tables if they don't exist
@app.on_event("startup")
def startup_event():
    try:
        Base.metadata.create_all(bind=engine)
        print("DB initialized")
    except Exception as e:
        print("DB error:", e)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- REQUEST MODELS ---
class UserAuth(BaseModel):
    username: str
    password: str

class ChatRequest(BaseModel):
    message: str
    user_id: int | str | None = None  
    fileName: str | None = None

class ProfileUpdate(BaseModel):
    full_name: str | None = None
    email: str | None = None
    bio: str | None = None
    profile_image: str | None = None

# Global variable for file text
file_context = ""

# --- FINANCIAL TOOLS ---
def get_live_stock_price(symbol: str):
    url = f'https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol={symbol}&apikey={AV_API_KEY}'
    try:
        response = requests.get(url).json()
        if "Global Quote" in response and "05. price" in response["Global Quote"]:
            return response["Global Quote"]["05. price"]
    except:
        return None
    return None

def get_financial_news(symbol: str):
    url = f'https://www.alphavantage.co/query?function=NEWS_SENTIMENT&tickers={symbol}&limit=5&apikey={AV_API_KEY}'
    try:
        response = requests.get(url).json()
        articles = response.get("feed", [])
        news_summary = ""
        for art in articles[:3]: 
            title = art.get("title")
            sentiment = art.get("overall_sentiment_label")
            news_summary += f"- {title} (Sentiment: {sentiment})\n"
        return news_summary if news_summary else "No recent news found."
    except:
        return "News service currently unavailable."

# --- STOCK GRAPH DATA ---
@app.get("/stock-data/{symbol}")
async def get_stock_data(symbol: str):
    url = f'https://www.alphavantage.co/query?function=TIME_SERIES_DAILY&symbol={symbol}&apikey={AV_API_KEY}'
    try:
        response = requests.get(url).json()
        time_series = response.get("Time Series (Daily)", {})
        if not time_series:
            return {"error": "No data found"}
        
        dates = list(time_series.keys())[:30] 
        prices = [float(time_series[date]["4. close"]) for date in dates]
        
        return {
            "symbol": symbol.upper(),
            "dates": dates[::-1], 
            "prices": prices[::-1]
        }
    except Exception as e:
        print(f"Graph Data Error: {e}")
        raise HTTPException(status_code=500, detail="Could not fetch graph data")

@app.get("/")
def home():
    return {"message": "Arya Backend is Online"}

# --- SIGNUP ---
@app.post("/signup")
async def signup(user: UserAuth):
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.username == user.username).first()
        if existing:
            raise HTTPException(status_code=400, detail="Username already exists")
        
        hashed_pwd = pwd_context.hash(user.password)
        new_user = User(username=user.username, password_hash=hashed_pwd)
        db.add(new_user)
        db.commit()
        return {"message": "Account created successfully"}
    except HTTPException as e:
        raise e
    except Exception as e:
        print(f"Signup Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()

# --- LOGIN ---
@app.post("/login")
async def login(user: UserAuth):
    db = SessionLocal()
    try:
        db_user = db.query(User).filter(User.username == user.username).first()
        if not db_user or not pwd_context.verify(user.password, db_user.password_hash):
            raise HTTPException(status_code=401, detail="Invalid username or password")
        
        return {"message": "Login successful", "user_id": db_user.id}
    except HTTPException as e:
        raise e
    except Exception as e:
        print(f"Login Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()

# --- PROFILE ---
@app.get("/profile/{user_id}")
async def get_profile(user_id: int):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        return {
            "full_name": user.full_name or "",
            "email": user.email or "",
            "bio": user.bio or "",
            "profile_image": user.profile_image or ""
        }
    finally:
        db.close()

@app.post("/profile/update/{user_id}")
async def update_profile(user_id: int, profile: ProfileUpdate):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        user.full_name = profile.full_name
        user.email = profile.email
        user.bio = profile.bio
        if profile.profile_image:
            user.profile_image = profile.profile_image
            
        db.commit()
        return {"message": "Profile updated successfully"}
    finally:
        db.close()

# --- FILE UPLOAD ---
@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    global file_context
    content = ""
    try:
        if file.filename.endswith(".pdf"):
            pdf_reader = PyPDF2.PdfReader(file.file)
            for page in pdf_reader.pages:
                text = page.extract_text()
                if text:
                    content += text + "\n"
        elif file.filename.lower().endswith((".png", ".jpg", ".jpeg")):
            image_bytes = await file.read()
            image = Image.open(io.BytesIO(image_bytes))
            content = pytesseract.image_to_string(image)
        else:
            return {"message": "Unsupported file type"}

        file_context = content.strip()[:10000]
        return {"message": "File processed successfully"}
    except Exception as e:
        print(f"Upload Error: {e}")
        return {"message": f"Error: {str(e)}"}

# --- CHAT ---
@app.post("/chat")
async def chat(req: ChatRequest):
    global file_context
    db = SessionLocal()
    try:
        if not GROQ_API_KEY:
            raise HTTPException(status_code=500, detail="GROQ API KEY NOT SET")

        u_id = None
        if req.user_id:
            try:
                u_id = int(req.user_id)
            except ValueError:
                u_id = None

        # 🔥 REQUIRED CHANGE: MEMORY
        history_text = ""
        if u_id:
            past_chats = (
                db.query(Chat)
                .filter(Chat.user_id == u_id)
                .order_by(Chat.id.desc())
                .limit(5)
                .all()
            )
            past_chats.reverse()

            for chat in past_chats:
                role = "User" if chat.role == "user" else "AI"
                history_text += f"{role}: {chat.message}\n"

        market_updates = ""
        found_symbols = []
        words = req.message.upper().split()

        for word in words:
            clean_word = word.replace("$", "").strip(".,!?")
            if (word.startswith("$") or (clean_word.isupper() and 1 <= len(clean_word) <= 5)):
                price = get_live_stock_price(clean_word)
                if price:
                    news = get_financial_news(clean_word)
                    found_symbols.append(clean_word)
                    market_updates += f"\n--- LIVE DATA: {clean_word} ---\nPrice: ${price}\nRecent News:\n{news}\n"

        context_str = f"File Context: {file_context}" if file_context else "No active file."

        # 🔥 REQUIRED CHANGE: PROMPT
        full_prompt = f"""
You are Arya, a sharp and brutally honest financial AI assistant.

Rules:
- Give clear, practical answers
- Avoid generic advice
- Use real data when available
- Call out risky or bad decisions
- Be concise but insightful

Conversation History:
{history_text if history_text else "No prior conversation."}

File Context:
{context_str}

Live Market Data:
{market_updates if market_updates else "No live data available."}

User Question:
{req.message}
"""

        client = Groq(api_key=GROQ_API_KEY)
        response = client.chat.completions.create(
            messages=[{"role": "user", "content": full_prompt}],
            model="llama-3.3-70b-versatile",
        )

        reply = response.choices[0].message.content

        if u_id:
            db.add(Chat(role="user", message=req.message, user_id=u_id))
            db.add(Chat(role="ai", message=reply, user_id=u_id))
            db.commit()

        return {"reply": reply, "symbols": found_symbols}

    except Exception as e:
        print(f"Chat Error: {e}")
        return {"reply": "Arya encountered an error. Check logs."}
    finally:
        db.close()

# --- HISTORY ---
@app.get("/history/{user_id}")
async def get_history(user_id: int):
    db = SessionLocal()
    try:
        chats_data = db.query(Chat).filter(Chat.user_id == user_id).all()
        return [{"role": c.role, "message": c.message} for c in chats_data]
    except Exception as e:
        print(f"History Error: {e}")
        return []
    finally:
        db.close()