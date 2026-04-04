from sqlalchemy import Column, Integer, String, ForeignKey, Text
from sqlalchemy.orm import relationship
from backend.database import Base

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    password_hash = Column(String)
    
    # 🔥 New Profile Fields
    full_name = Column(String, nullable=True)
    email = Column(String, nullable=True)
    bio = Column(Text, nullable=True)
    profile_image = Column(Text, nullable=True) # Stores Base64 string of image

    # Relationship to link chats to this user
    chats = relationship("Chat", back_populates="owner")

class Chat(Base):
    __tablename__ = "chats"
    id = Column(Integer, primary_key=True, index=True)
    role = Column(String)  # "user" or "ai"
    message = Column(String)
    # Link to the User table
    user_id = Column(Integer, ForeignKey("users.id"))
    owner = relationship("User", back_populates="chats")