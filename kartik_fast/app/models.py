from sqlalchemy import Column, String, Text, DateTime
from sqlalchemy.orm import declarative_base
from datetime import datetime

Base = declarative_base()

class Message(Base):
    __tablename__ = "messages"

    message_id = Column(String, primary_key=True, index=True)
    from_ = Column(String, index=True)
    to = Column(String, index=True)
    ts = Column(DateTime)
    text = Column(Text)
    received_at = Column(DateTime, default=datetime.utcnow)
