# app.py
import os
from flask import Flask, render_template, send_from_directory, session, redirect,jsonify,current_app
from dotenv import load_dotenv

load_dotenv()

# Import DB + migrations from your models.py
# models.py must define `db` and (optionally) `migrate`
try:
    from models import db, migrate
except Exception as e:
    # If models can't be imported, raise a clear error
    raise RuntimeError("Failed to import models (db, migrate) from models.py: " + str(e))

def create_app():
    app = Flask(__name__, static_folder='static', template_folder='templates')

    # Basic config (fallbacks provided)
    app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'sqlite:///parker.db')
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret')  # change for production
    app.config['UPLOAD_FOLDER'] = os.path.abspath(os.getenv('UPLOAD_FOLDER', 'uploads'))
    app.config['ENV'] = os.getenv('FLASK_ENV', 'development')

    # Ensure upload folder exists
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    # Initialize DB and migrations
    db.init_app(app)
    try:
        # migrate may not exist in some setups — fail gracefully if so
        migrate.init_app(app, db)
    except Exception:
        app.logger.info("Flask-Migrate not configured or init failed; continuing without it.")

    # Register blueprints (defensive imports so server still starts even if one blueprint fails)
    # 1) auth blueprint from routes.auth (if present)
    try:
        from routes.auth import auth_bp
        app.register_blueprint(auth_bp, url_prefix='/auth')
    except Exception:
        app.logger.info("routes.auth import failed or not present; skipping.")

    # 2) parking blueprint
    try:
        from routes.parking import parking_bp
        app.register_blueprint(parking_bp, url_prefix='/parking')
    except Exception:
        app.logger.info("routes.parking import failed or not present; skipping.")

    # 3) booking blueprint
    try:
        from routes.booking import booking_bp
        app.register_blueprint(booking_bp, url_prefix='/booking')
    except Exception:
        app.logger.info("routes.booking import failed or not present; skipping.")

    # 4) payment blueprint
    try:
        from routes.payment import payment_bp
        app.register_blueprint(payment_bp, url_prefix='/payment')
    except Exception:
        app.logger.info("routes.payment import failed or not present; skipping.")

    # 5) rent route (legacy route in some setups)
    try:
        # Some projects defined a simple route function in routes/rent.py
        from routes.rent import rent_bp
        app.register_blueprint(rent_bp)
    except Exception:
        # If not present, it's fine — the template route below will still work
        app.logger.info("routes.rent import failed or not present; skipping.")

    # ===== Register minimal auth blueprint (min_auth) so /signup and /login exist =====
    # This file must exist: routes/min_auth.py and define min_auth_bp
    try:
        from routes.min_auth import min_auth_bp
        # register with no prefix so endpoints are /signup, /login, /auth/...
        app.register_blueprint(min_auth_bp)
    except Exception as e:
        app.logger.error("Failed to register routes.min_auth: %s", e)

    # Static/uploads serving route
    @app.route('/uploads/<path:filename>')
    def uploaded_file(filename):
        return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

    # Debug helper to show routes (temporary; remove in production)
    @app.route('/debug-routes')
    def debug_routes():
        return "<br>".join(sorted([r.rule for r in app.url_map.iter_rules()]))
    
    





    # Home route: require login (if not authenticated redirect to /login)
    @app.route('/')
    def index():
        if not session.get('user_id'):
            return redirect('/login')
        maps_key = os.getenv('GOOGLE_MAPS_API_KEY', '')
        return render_template('index.html', maps_key=maps_key)

    # Find & Rent pages (render templates)
    @app.route('/find')
    def find():
        maps_key = os.getenv('GOOGLE_MAPS_API_KEY', '')
        return render_template('find.html', maps_key=maps_key)

    @app.route('/rent')
    def rent():
        maps_key = os.getenv('GOOGLE_MAPS_API_KEY', '')
        return render_template('rent.html', maps_key=maps_key)


       # Serve booking UI where user selects hours and confirms (renders booking.html)
    @app.route('/booking/<spot_id>')
    def booking_page(spot_id):
        # booking.html reads spot info from sessionStorage or fetches /parking/<spot_id>
        return render_template('booking.html')

    # Serve the scanner/payment page (renders pay_scan.html)
    @app.route('/pay_scan')
    def pay_scan_page():
        return render_template('pay_scan.html')

        # ---- My Bookings page (UI) ----
    @app.route('/my-bookings')
    def my_bookings_page():
        if not session.get('user_id'):
            return redirect('/login')
        return render_template('my_bookings.html')


    

    # ---- API: return current user's bookings as JSON ----
    from sqlalchemy import text
    import json as _json

    @app.route('/api/my-bookings')
    def api_my_bookings():
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({'error': 'not authenticated'}), 401

        # Try to read bookings joined with parking_spots (tolerant to missing columns)
        try:
            sql = text("""
                SELECT
                    b.id AS booking_id,
                    b.parking_id AS spot_id,
                    b.start_time,
                    b.expected_end_time,
                    b.actual_end_time,
                    b.cost,
                    b.status,
                    ps.title AS spot_title,
                    ps.address AS spot_address,
                    ps.images AS spot_images
                FROM bookings b
                LEFT JOIN parking_spots ps ON b.parking_id = ps.id
                WHERE b.user_id = :uid
                ORDER BY b.start_time DESC
            """)
            rows = db.session.execute(sql, {"uid": user_id}).fetchall()
        except Exception as e:
            current_app.logger.warning("api_my_bookings SQL failed: %s", e)
            return jsonify({'error': 'failed to query bookings'}), 500

        out = []
        for r in rows:
            # r may be a Row object; access by column name if available
                     # Convert SQLAlchemy Row -> dict in a robust way across versions
            try:
                # modern SQLAlchemy Row provides a _mapping attribute
                row = dict(r._mapping)
            except Exception:
                try:
                    # older versions may have .items()
                    row = dict(r.items())
                except Exception:
                    try:
                        # fallback: use keys() and positional values
                        row = dict(zip(list(r.keys()), list(r)))
                    except Exception:
                        row = {}

            # images might be stored as JSON string; attempt parse
            images = row.get('spot_images') or row.get('images') or None
            imgs = []
            if images:
                try:
                    imgs = _json.loads(images) if isinstance(images, str) else list(images)
                except Exception:
                    # fallback: if string looks like filename, put into list
                    try:
                        imgs = [images]
                    except:
                        imgs = []
            out.append({
                'booking_id': row.get('booking_id'),
                'spot_id': row.get('spot_id'),
                'spot_title': row.get('spot_title') or row.get('title'),
                'spot_address': row.get('spot_address') or row.get('address'),
                'images': imgs,
                'start_time': str(row.get('start_time')) if row.get('start_time') is not None else None,
                'expected_end_time': str(row.get('expected_end_time')) if row.get('expected_end_time') is not None else None,
                'actual_end_time': str(row.get('actual_end_time')) if row.get('actual_end_time') is not None else None,
                'cost': float(row.get('cost')) if row.get('cost') is not None else None,
                'status': row.get('status') or 'unknown'
            })

        return jsonify({'ok': True, 'bookings': out, 'count': len(out)}), 200

      
    # Minimal endpoint to expose current user to frontend
    @app.route('/user/me')
    def user_me():
        from flask import session
        try:
            uid = session.get('user_id')
            if not uid:
                return jsonify({'error': 'not authenticated'}), 401
            # import lazily to avoid circular imports
            from models import User
            u = User.query.get(uid)
            if not u:
                return jsonify({'error': 'no user'}), 404
            return jsonify({'user': {'id': u.id, 'name': u.name, 'email': u.email, 'phone': u.phone}}), 200
        except Exception as e:
            current_app.logger.exception("user_me failed")
            return jsonify({'error': 'server error'}), 500






            # ---- Create Booking ----
    @app.route('/booking', methods=['POST'])
    def api_create_booking():
        """
        Create booking and mark the parking spot as booked (availability = expected_end_time)
        """
        from flask import request
        import uuid, random, smtplib, os
        from datetime import datetime, timedelta
        from sqlalchemy import text
        from email.message import EmailMessage
        # import models inside function to avoid circular import at module load
        from models import ParkingSpot, User

        # --- auth check
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({'error': 'not authenticated'}), 401

        # --- read input
        data = request.get_json() or {}
        spot_id = data.get('spot_id')
        hours = int(data.get('hours') or 0)
        unit_price = float(data.get('unit_price') or 0)
        total = hours * unit_price

        # --- compute times
        start_dt = datetime.utcnow()
        start_time = start_dt
        end_dt = start_dt + timedelta(hours=max(1, hours))
        end_time = end_dt
        booking_id = str(uuid.uuid4())

        # --- DB insert/update wrapped and handled cleanly
        try:
            insert_sql = text("""
                INSERT INTO bookings (id, user_id, parking_id, start_time, expected_end_time, cost, status)
                VALUES (:id, :user_id, :spot_id, :start_time, :end_time, :cost, 'active')
            """)
            db.session.execute(insert_sql, {
                'id': booking_id,
                'user_id': user_id,
                'spot_id': spot_id,
                'start_time': start_time.isoformat(sep=' '),
                'end_time': end_time.isoformat(sep=' '),
                'cost': total
            })

            update_sql = text("""
                UPDATE parking_spots SET availability = :avail WHERE id = :spot_id
            """)
            db.session.execute(update_sql, {'avail': end_time.isoformat(sep=' '), 'spot_id': spot_id})
            db.session.commit()

        except Exception as e:
            current_app.logger.exception("Booking insert/update failed")
            db.session.rollback()
            return jsonify({'error': 'db insert failed', 'detail': str(e)}), 500

              # ----------------- Owner lookup, OTP generation & email notify (REPLACEMENT) -----------------
        try:
            # local imports
            from models import ParkingSpot, User
            import random, smtplib
            from email.message import EmailMessage

            # generate 6-digit OTP
            otp = f"{random.randint(0, 999999):06d}"

            # ensure bookings.end_otp exists (best-effort)
            try:
                db.session.execute(text("ALTER TABLE bookings ADD COLUMN end_otp TEXT"))
                db.session.commit()
            except Exception:
                db.session.rollback()

            # save OTP to this booking (best-effort)
            try:
                db.session.execute(text("UPDATE bookings SET end_otp = :otp WHERE id = :bid"),
                                   {'otp': otp, 'bid': booking_id})
                db.session.commit()
            except Exception:
                db.session.rollback()

            # 1) Primary lookup: use parking_spots.owner_id (guaranteed source)
            owner_email = None
            spot = ParkingSpot.query.get(spot_id)
            if spot and spot.owner_id:
                owner = User.query.get(spot.owner_id)
                if owner and getattr(owner, 'email', None):
                    owner_email = owner.email

            # 2) Fallback: if no owner email found, use DEFAULT_OWNER_EMAIL from .env (optional)
            DEFAULT_OWNER = os.getenv('DEFAULT_OWNER_EMAIL') or None
            if not owner_email and DEFAULT_OWNER:
                # ensure default user exists
                default_user = User.query.filter_by(email=DEFAULT_OWNER).first()
                if not default_user:
                    default_user = User(id=str(uuid.uuid4()), name="Default Owner", email=DEFAULT_OWNER)
                    db.session.add(default_user)
                    db.session.commit()
                # attach default owner to spot so future bookings have owner info
                if spot:
                    spot.owner_id = default_user.id
                    db.session.commit()
                owner_email = DEFAULT_OWNER
                current_app.logger.info("Attached DEFAULT_OWNER_EMAIL to spot %s and will send email to %s", spot_id, DEFAULT_OWNER)

            # 3) If still no owner_email -> return helpful error so DB can be fixed
            if not owner_email:
                msg = f"No owner email found for spot {spot_id}. Set DEFAULT_OWNER_EMAIL or attach a user to the spot."
                current_app.logger.warning(msg)
                return jsonify({'error': 'owner_email_missing', 'detail': msg}), 500

            # Build email content
            subject = "🚗 Parker — Your parking spot was booked"
            html_body = f"""
            <html>
              <body style="font-family: Arial, sans-serif; background:#f6f7fb; padding:24px;">
                <div style="max-width:680px;margin:auto;background:#fff;padding:22px;border-radius:10px;box-shadow:0 6px 22px rgba(15,23,42,0.06);">
                  <h2 style="color:#0f172a;">Your parking spot has been booked!</h2>
                  <p>Hello, your parking spot <b>{(spot.title if spot else spot_id)}</b> has just been booked.</p>
                  <table style="width:100%;margin-top:12px;border-collapse:collapse;font-size:14px;color:#374151">
                    <tr><td><b>Booking ID:</b></td><td>{booking_id}</td></tr>
                    <tr><td><b>Start Time:</b></td><td>{start_time.isoformat(sep=' ')}</td></tr>
                    <tr><td><b>Expected End:</b></td><td>{end_time.isoformat(sep=' ')}</td></tr>
                    <tr><td><b>Estimated Cost:</b></td><td>₹{total:.2f}</td></tr>
                  </table>
                  <div style="margin-top:20px;padding:12px;background:#f1f5f9;border-left:4px solid #0f172a;">
                    <p style="margin:0;">Your OTP to finish this session:</p>
                    <h2 style="margin:6px 0;color:#0f172a;">{otp}</h2>
                    <p style="margin:0;font-size:13px;color:#6b7280;">Use this OTP to confirm checkout after the session ends.</p>
                  </div>
                  <p style="margin-top:20px;color:#374151;">— Parker Parking Assistant</p>
                </div>
              </body>
            </html>
            """
            plain_body = f"""Your parking spot has been booked.

Booking ID: {booking_id}
Start Time: {start_time.isoformat(sep=' ')}
Expected End: {end_time.isoformat(sep=' ')}
Estimated Cost: ₹{total:.2f}

Your OTP to finish this session: {otp}
"""

            # Send via SMTP from .env
            smtp_host = os.getenv('SMTP_HOST', '')
            smtp_user = os.getenv('SMTP_USER', '')
            smtp_pass = os.getenv('SMTP_PASS', '')
            smtp_port = int(os.getenv('SMTP_PORT', '587') or 587)
            email_from = os.getenv('EMAIL_FROM', smtp_user or 'no-reply@example.com')

            if smtp_host and smtp_user and smtp_pass:
                try:
                    msg = EmailMessage()
                    msg['Subject'] = subject
                    msg['From'] = email_from
                    msg['To'] = owner_email
                    msg.set_content(plain_body)
                    msg.add_alternative(html_body, subtype='html')

                    with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as s:
                        s.starttls()
                        s.login(smtp_user, smtp_pass)
                        s.send_message(msg)

                    current_app.logger.info("Booking email sent to owner: %s", owner_email)
                except Exception as e_send:
                    current_app.logger.exception("Failed to send booking email")
                    current_app.logger.warning("Email send error; OTP logged for manual follow-up: %s", otp)
            else:
                current_app.logger.warning("SMTP not configured; OTP logged: %s", otp)

        except Exception as e_outer:
            current_app.logger.exception("Owner notify flow failed: %s", e_outer)



    # ---- End Booking ----
    @app.route('/booking/end', methods=['POST'])
    def api_end_booking():
        from flask import request
        from datetime import datetime
        from sqlalchemy import text

        data = request.get_json() or {}
        booking_id = data.get('booking_id')
        if not booking_id:
            return jsonify({'error': 'missing booking_id'}), 400

        now = datetime.utcnow()

        update_booking_sql = text("""
            UPDATE bookings
            SET actual_end_time = :now, status = 'completed'
            WHERE id = :bid
        """)
        db.session.execute(update_booking_sql, {'now': now.isoformat(sep=' '), 'bid': booking_id})

        clear_sql = text("""
            UPDATE parking_spots SET availability = NULL
            WHERE id = (SELECT parking_id FROM bookings WHERE id = :bid)
        """)
        db.session.execute(clear_sql, {'bid': booking_id})
        db.session.commit()

        return jsonify({'ok': True}), 200
      


            # ----- Verify OTP page (GET) -----
    @app.route('/booking/verify/<booking_id>', methods=['GET'])
    def booking_verify_page(booking_id):
        # show the OTP entry page for a booking
        # require login (renter should be logged in to end)
        if not session.get('user_id'):
            return redirect('/login')
        return render_template('verify_otp.html', booking_id=booking_id)

    # ----- Verify OTP endpoint (POST) -----
    @app.route('/booking/verify', methods=['POST'])
    def booking_verify_post():
        """
        POST payload (form): booking_id, otp
        Behavior:
           - checks session user (renter must be logged in to verify)
           - verifies otp matches bookings.end_otp
           - calculates final cost (round up to hours based on start_time)
           - updates bookings: actual_end_time, cost, status='completed'
           - clears parking_spots.availability
           - redirects to home with a success info (or renders verify page with error)
        """
        from flask import request, current_app, flash
        from datetime import datetime
        from sqlalchemy import text

        user_id = session.get('user_id')
        if not user_id:
            return redirect('/login')

        booking_id = request.form.get('booking_id')
        otp = (request.form.get('otp') or '').strip()

        if not booking_id or not otp:
            return render_template('verify_otp.html', booking_id=booking_id, error="Booking ID and OTP are required.")

        try:
            # fetch booking row (use SQL to avoid model mismatch)
            sql = text("SELECT id, user_id, parking_id, start_time, expected_end_time, end_otp FROM bookings WHERE id=:bid")
            row = db.session.execute(sql, {'bid': booking_id}).fetchone()
            if not row:
                return render_template('verify_otp.html', booking_id=booking_id, error="Booking not found.")

            # convert to mapping safely
            try:
                r = dict(row._mapping)
            except Exception:
                try:
                    r = dict(row.items())
                except Exception:
                    r = {}

            stored_otp = r.get('end_otp')
            booking_user = r.get('user_id')
            parking_id = r.get('parking_id')
            start_time_raw = r.get('start_time')

            # OTP must match
            if not stored_otp or str(stored_otp).strip() != str(otp):
                return render_template('verify_otp.html', booking_id=booking_id, error="Invalid OTP. Please try again.")

            # Authorization: only the booking user (renter) or owner should be allowed
            # If current session user is neither booking_user nor owner_id, reject
            allowed = False
            if str(user_id) == str(booking_user):
                allowed = True
            else:
                # check owner_id
                try:
                    owner_row = db.session.execute(text("SELECT owner_id FROM parking_spots WHERE id=:pid"), {'pid': parking_id}).fetchone()
                    owner_id = None
                    if owner_row:
                        try:
                            owner_id = dict(owner_row._mapping).get('owner_id')
                        except Exception:
                            owner_id = dict(owner_row.items()).get('owner_id')
                    if str(user_id) == str(owner_id):
                        allowed = True
                except Exception:
                    allowed = False

            if not allowed:
                return render_template('verify_otp.html', booking_id=booking_id, error="Not authorized to end this booking.")

            # compute final cost:
            price_hour = 0.0
            try:
                p_row = db.session.execute(text("SELECT price_hour FROM parking_spots WHERE id=:pid"), {'pid': parking_id}).fetchone()
                if p_row:
                    try:
                        price_hour = float(dict(p_row._mapping).get('price_hour') or 0)
                    except Exception:
                        try:
                            price_hour = float(p_row[0] or 0)
                        except Exception:
                            price_hour = 0.0
            except Exception:
                price_hour = 0.0

            # parse start_time safely
            try:
                # DB stores as text like "2025-10-15 06:58:16.971504" or ISO; try fromisoformat first
                st = None
                if isinstance(start_time_raw, str):
                    try:
                        st = datetime.fromisoformat(start_time_raw)
                    except Exception:
                        try:
                            # fallback for sqlite default format
                            st = datetime.strptime(start_time_raw.split('.')[0], "%Y-%m-%d %H:%M:%S")
                        except Exception:
                            st = datetime.utcnow()
                elif hasattr(start_time_raw, 'isoformat'):
                    st = start_time_raw
                else:
                    st = datetime.utcnow()
            except Exception:
                st = datetime.utcnow()

            now = datetime.utcnow()
            elapsed_hours = max(1, int(((now - st).total_seconds() + 3599) // 3600))
            final_cost = round(price_hour * elapsed_hours, 2)

            # update booking and clear spot availability
            update_booking_sql = text("""
                UPDATE bookings
                SET actual_end_time = :actual_end, cost = :cost, status = 'completed'
                WHERE id = :bid
            """)
            db.session.execute(update_booking_sql, {'actual_end': now.isoformat(sep=' '), 'cost': final_cost, 'bid': booking_id})

            clear_spot_sql = text("""
                UPDATE parking_spots
                SET availability = NULL
                WHERE id = :pid
            """)
            db.session.execute(clear_spot_sql, {'pid': parking_id})

            db.session.commit()

            # redirect to home with an info message (use a query param for simple UX)
            return redirect('/?ended=1')

        except Exception as e:
            current_app.logger.exception("booking_verify_post failed")
            db.session.rollback()
            return render_template('verify_otp.html', booking_id=booking_id, error="Failed to verify OTP. Try again.")


           # ---- Profile page (UI) ----
    @app.route('/profile')
    def profile_page():
        # require login - redirect to /login if not authenticated
        if not session.get('user_id'):
            return redirect('/login')
        # render the profile template (your JS will fetch /user/me etc.)
        return render_template('profile.html')


    return app



# Create and run the app
app = create_app()

if __name__ == '__main__':
    # DEBUG True for local development only
    app.run(debug=True) 
     