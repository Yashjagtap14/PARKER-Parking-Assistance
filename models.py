from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from datetime import datetime
import uuid
from sqlalchemy.dialects.postgresql import JSON

db = SQLAlchemy()
migrate = Migrate()

def gen_uuid():
    return str(uuid.uuid4())

class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.String, primary_key=True, default=gen_uuid)
    name = db.Column(db.String(120))
    email = db.Column(db.String(120), unique=True, nullable=False)
    phone = db.Column(db.String(30))
    password_hash = db.Column(db.String(200))
    role = db.Column(db.String(20), default='customer')
    payment_method = db.Column(JSON)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ParkingSpot(db.Model):
    __tablename__ = 'parking_spots'
    id = db.Column(db.String, primary_key=True, default=gen_uuid)
    owner_id = db.Column(db.String, db.ForeignKey('users.id'), nullable=True)
    owner_name = db.Column(db.String(120), nullable=True)   # ✅ added
    owner_email = db.Column(db.String(200), nullable=True)  # ✅ added
    title = db.Column(db.String(200))
    images = db.Column(db.Text)  # JSON list stored as text
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    price_hour = db.Column(db.Numeric(10, 2))
    availability = db.Column(db.Text)  # JSON stored as text
    address = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Booking(db.Model):
    __tablename__ = 'bookings'
    id = db.Column(db.String, primary_key=True, default=gen_uuid)
    user_id = db.Column(db.String, db.ForeignKey('users.id'))
    parking_id = db.Column(db.String, db.ForeignKey('parking_spots.id'))
    start_time = db.Column(db.DateTime)
    expected_end_time = db.Column(db.DateTime)
    actual_end_time = db.Column(db.DateTime)
    cost = db.Column(db.Numeric(10, 2))
    status = db.Column(db.String(30))
    checkout_photo = db.Column(db.String(500))
