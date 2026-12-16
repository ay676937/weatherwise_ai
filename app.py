from flask import (
    Flask, render_template, request, jsonify, session, redirect, url_for
)
import requests
import re
import sqlite3
import os
from functools import wraps
from urllib.parse import quote_plus
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "weatherwise-mini-project-secret-2026")
TIMEOUT = 12
DB_PATH = os.path.join(os.path.dirname(__file__), "users.db")

PROFESSIONS = {
    "general": {"label": "General", "activity": "general", "blurb": "Everyday weather guidance"},
    "student": {"label": "Student", "activity": "general", "blurb": "Commute, classes and outdoor study tips"},
    "farmer": {"label": "Farmer / Agriculture", "activity": "farming", "blurb": "Field work and rainfall awareness"},
    "traveler": {"label": "Traveler", "activity": "travel", "blurb": "Trip-friendly packing and road conditions"},
    "athlete": {"label": "Athlete / Sports", "activity": "sports", "blurb": "Training conditions and intensity advice"},
    "office": {"label": "Office worker", "activity": "general", "blurb": "Commute comfort and air quality focus"},
}

WEATHER_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Depositing rime fog",
    51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
    56: "Light freezing drizzle", 57: "Dense freezing drizzle",
    61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    66: "Light freezing rain", 67: "Heavy freezing rain",
    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow",
    77: "Snow grains", 80: "Slight rain showers", 81: "Moderate rain showers",
    82: "Violent rain showers", 85: "Slight snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail",
}

INDIAN_STATE_CAPITALS = {
    "uttar pradesh": "Lucknow", "up": "Lucknow",
    "jharkhand": "Ranchi",
    "madhya pradesh": "Bhopal", "mp": "Bhopal",
    "west bengal": "Kolkata", "wb": "Kolkata", "bengal": "Kolkata",
    "tamil nadu": "Chennai", "tn": "Chennai",
    "maharashtra": "Mumbai", "mh": "Mumbai",
    "karnataka": "Bengaluru", "ka": "Bengaluru",
    "gujarat": "Gandhinagar", "gj": "Gandhinagar",
    "rajasthan": "Jaipur", "rj": "Jaipur",
    "bihar": "Patna", "br": "Patna",
    "odisha": "Bhubaneswar", "orissa": "Bhubaneswar", "od": "Bhubaneswar",
    "kerala": "Thiruvananthapuram", "kl": "Thiruvananthapuram",
    "punjab": "Chandigarh", "pb": "Chandigarh",
    "haryana": "Chandigarh", "hr": "Chandigarh",
    "assam": "Dispur", "as": "Dispur",
    "telangana": "Hyderabad", "ts": "Hyderabad",
    "chhattisgarh": "Raipur", "cg": "Raipur",
    "uttarakhand": "Dehradun", "uk": "Dehradun", "uttaranchal": "Dehradun",
    "himachal pradesh": "Shimla", "hp": "Shimla",
    "goa": "Panaji", "ga": "Panaji",
    "andhra pradesh": "Visakhapatnam", "ap": "Visakhapatnam",
    "delhi": "New Delhi", "nct of delhi": "New Delhi", "new delhi": "New Delhi",
    "jammu and kashmir": "Srinagar", "j&k": "Srinagar", "jk": "Srinagar",
    "ladakh": "Leh", "meghalaya": "Shillong", "manipur": "Imphal",
    "mizoram": "Aizawl", "nagaland": "Kohima", "tripura": "Agartala",
    "sikkim": "Gangtok", "arunachal pradesh": "Itanagar",
    "andaman and nicobar": "Port Blair", "andaman": "Port Blair",
    "puducherry": "Puducherry", "pondicherry": "Puducherry", "chandigarh": "Chandigarh",
}


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            profession TEXT DEFAULT 'general',
            home_city TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()
    conn.close()


def login_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        # Allow registered users or guest sessions
        if "user_id" not in session and not session.get("is_guest"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapped


def is_logged_in():
    return bool(session.get("user_id") or session.get("is_guest"))


def weather_description(code):
    if code is None:
        return "Weather information unavailable"
    return WEATHER_CODES.get(code, "Weather information unavailable")


def normalize_query(q: str) -> str:
    return re.sub(r"\s+", " ", q.strip().lower())


def resolve_indian_state(city: str):
    key = normalize_query(city)
    key = re.sub(r"\s+(state|india|ut|union territory)$", "", key).strip()
    return INDIAN_STATE_CAPITALS.get(key)


def score_place(place: dict, query: str) -> float:
    score = 0.0
    name = (place.get("name") or "").lower()
    admin1 = (place.get("admin1") or "").lower()
    feature = place.get("feature_code") or ""
    pop = place.get("population") or 0
    country = place.get("country_code") or ""
    q = normalize_query(query)
    if name == q:
        score += 100
    elif name.startswith(q) or q in name:
        score += 40
    if feature in ("PPLC", "PPLA", "ADM1"):
        score += 50
    elif feature.startswith("PPL"):
        score += 15
    elif feature.startswith("ADM"):
        score += 30
    if pop:
        score += min(40, pop ** 0.3)
    if country == "IN":
        score += 25
    if admin1 and (admin1 == q or q in admin1 or admin1 in q):
        score += 35
    return score


def geocode_city(city: str):
    original = city.strip()
    if not original:
        return None
    capital = resolve_indian_state(original)
    search_name = capital if capital else original
    params = {
        "name": f"{search_name}, India" if capital else search_name,
        "count": 10,
        "language": "en",
        "format": "json",
    }
    response = requests.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params=params,
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    results = response.json().get("results") or []
    if not results and capital:
        response = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": search_name, "count": 10, "language": "en", "format": "json"},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        results = response.json().get("results") or []
    if not results:
        return None
    ranked = sorted(results, key=lambda p: score_place(p, original), reverse=True)
    place = ranked[0]
    display_name = place["name"]
    if capital:
        display_name = original.title() if original.lower() != capital.lower() else place["name"]
    return {
        "name": display_name,
        "country": place.get("country", ""),
        "admin1": place.get("admin1", ""),
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "timezone": place.get("timezone", "auto"),
        "resolved_from": capital if capital else None,
        "resolved_city": place["name"] if capital else None,
    }


def reverse_geocode(lat: float, lon: float):
    place = {
        "name": "Your location",
        "country": "",
        "admin1": "",
        "latitude": lat,
        "longitude": lon,
        "timezone": "auto",
        "resolved_from": None,
        "resolved_city": None,
    }
    try:
        r = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": lat, "lon": lon, "format": "json", "zoom": 12, "addressdetails": 1},
            headers={"User-Agent": "WeatherWise-MiniProject/2.0 (academic use)"},
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        data = r.json()
        addr = data.get("address") or {}
        name = (
            addr.get("city") or addr.get("town") or addr.get("village")
            or addr.get("suburb") or addr.get("county") or data.get("name") or "Your location"
        )
        place["name"] = name
        place["admin1"] = addr.get("state") or addr.get("region") or ""
        place["country"] = addr.get("country") or ""
    except Exception:
        place["name"] = f"Your location ({lat:.2f}, {lon:.2f})"
    return place


def aqi_label_us(aqi):
    if aqi is None:
        return "Unknown", "unknown"
    if aqi <= 50:
        return "Good", "good"
    if aqi <= 100:
        return "Moderate", "moderate"
    if aqi <= 150:
        return "Unhealthy for sensitive groups", "unhealthy-sensitive"
    if aqi <= 200:
        return "Unhealthy", "unhealthy"
    if aqi <= 300:
        return "Very unhealthy", "very-unhealthy"
    return "Hazardous", "hazardous"


def fetch_air_quality(lat: float, lon: float) -> dict:
    try:
        r = requests.get(
            "https://air-quality-api.open-meteo.com/v1/air-quality",
            params={"latitude": lat, "longitude": lon, "current": "pm2_5,pm10,us_aqi,european_aqi"},
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        cur = r.json().get("current") or {}
        us_aqi = cur.get("us_aqi")
        label, level = aqi_label_us(us_aqi)
        return {
            "us_aqi": us_aqi,
            "european_aqi": cur.get("european_aqi"),
            "pm2_5": cur.get("pm2_5"),
            "pm10": cur.get("pm10"),
            "label": label,
            "level": level,
        }
    except Exception:
        return {
            "us_aqi": None, "european_aqi": None, "pm2_5": None, "pm10": None,
            "label": "Unavailable", "level": "unknown",
        }


def generate_alerts(current: dict, daily: list, aqi: dict) -> list:
    alerts = []
    desc = (current.get("description") or "").lower()
    temp = current.get("temperature")
    feels = current.get("feels_like")
    wind = current.get("wind_speed") or 0
    precip = current.get("precipitation") or 0
    t = feels if feels is not None else temp
    today_rain = daily[0].get("rain_chance") or 0 if daily else 0
    max_rain_3d = 0
    heavy_rain_days = 0
    if daily:
        for d in daily[:3]:
            rc = d.get("rain_chance") or 0
            max_rain_3d = max(max_rain_3d, rc)
            if rc >= 70:
                heavy_rain_days += 1

    if "violent rain" in desc or "heavy rain" in desc or precip >= 10:
        alerts.append({"type": "flood", "severity": "high", "title": "Heavy rain / flood risk",
                       "message": "Avoid low-lying areas and flooded roads. Follow local advisories.", "icon": "🌊"})
    elif heavy_rain_days >= 2 or max_rain_3d >= 80 or today_rain >= 75:
        alerts.append({"type": "flood", "severity": "medium", "title": "Elevated flood risk",
                       "message": "High rain chance over several days. Waterlogging possible.", "icon": "🌧️"})
    elif today_rain >= 50 or "rain" in desc:
        alerts.append({"type": "rain", "severity": "low", "title": "Rain likely",
                       "message": "Carry an umbrella. Light flooding possible in poor drainage areas.", "icon": "☔"})
    if "thunder" in desc or "hail" in desc:
        alerts.append({"type": "storm", "severity": "high", "title": "Thunderstorm warning",
                       "message": "Seek sturdy shelter. Avoid open fields and tall trees.", "icon": "⛈️"})
    if t is not None and t >= 42:
        alerts.append({"type": "heat", "severity": "high", "title": "Extreme heat",
                       "message": "Limit outdoor exposure. Drink water often.", "icon": "🔥"})
    elif t is not None and t >= 38:
        alerts.append({"type": "heat", "severity": "medium", "title": "Heat advisory",
                       "message": "Avoid peak sun hours. Wear light clothing.", "icon": "🥵"})
    if wind >= 50:
        alerts.append({"type": "wind", "severity": "high", "title": "Strong winds",
                       "message": "Secure loose items. Be careful near trees.", "icon": "💨"})
    us_aqi = aqi.get("us_aqi")
    if us_aqi is not None and us_aqi >= 151:
        severity = "high" if us_aqi >= 201 else "medium"
        alerts.append({"type": "aqi", "severity": severity, "title": "Poor air quality",
                       "message": f"US AQI {us_aqi}. Limit outdoor exertion if sensitive.", "icon": "😷"})
    if "fog" in desc:
        alerts.append({"type": "fog", "severity": "medium", "title": "Low visibility",
                       "message": "Drive carefully with lights on.", "icon": "🌁"})
    return alerts


def generate_news_links(place: dict) -> list:
    name = place.get("name") or "weather"
    admin1 = place.get("admin1") or ""
    location = place.get("resolved_from") or name
    query_base = f"{name} {admin1}".strip() if admin1 else location
    queries = [
        ("Flood & rain news", f"{query_base} flood OR flooding OR waterlogging"),
        ("Weather updates", f"{query_base} weather OR rain OR storm"),
        ("Disaster / alert news", f"{query_base} (IMD OR weather alert OR cyclone OR heatwave)"),
    ]
    return [{"title": t, "url": f"https://news.google.com/search?q={quote_plus(q)}&hl=en-IN&gl=IN&ceid=IN:en", "query": q}
            for t, q in queries]


def generate_outfit_and_activity(current: dict, daily: list, activity_pref: str = "general", profession: str = "general") -> dict:
    temp = current.get("temperature")
    feels = current.get("feels_like")
    humidity = current.get("humidity")
    wind = current.get("wind_speed")
    precip = current.get("precipitation") or 0
    desc = (current.get("description") or "").lower()
    rain_chance = daily[0].get("rain_chance") or 0 if daily else 0
    t = feels if feels is not None else temp
    if t is None:
        return {"outfit": "Dress for the weather.", "activity": "Check the hourly forecast.", "emoji": "🌤️"}

    if t >= 35:
        outfit, emoji = "Very light cotton, hat, sunglasses, carry water.", "🥵"
    elif t >= 28:
        outfit, emoji = "Breathable cotton, light pants or shorts, sunscreen.", "☀️"
    elif t >= 22:
        outfit, emoji = "Comfortable day clothes; light layer for evening.", "😊"
    elif t >= 15:
        outfit, emoji = "Long sleeves, light sweater or hoodie.", "🧥"
    elif t >= 8:
        outfit, emoji = "Warm jacket, sweater, long pants.", "🧣"
    else:
        outfit, emoji = "Heavy coat, layers, gloves if needed.", "🥶"

    if "thunder" in desc or rain_chance >= 70 or precip >= 2:
        outfit += " Carry waterproof jacket or umbrella."
        emoji = "⛈️"
    elif "rain" in desc or rain_chance >= 40:
        outfit += " Keep a compact umbrella handy."
        emoji = "🌧️"
    if humidity and humidity >= 80 and t and t >= 26:
        outfit += " Prefer moisture-wicking fabric."
    if wind and wind >= 30:
        outfit += " Windbreaker recommended."

    activity = "Pleasant for light outdoor activity."
    if "thunder" in desc or rain_chance >= 70:
        activity = "Prefer indoor plans today."
    elif rain_chance >= 40 or "rain" in desc:
        activity = "Short outdoor plans OK with rain gear."
    elif t is not None and t >= 38:
        activity = "Limit outdoor time in peak heat; stay hydrated."
    elif t is not None and 18 <= t <= 28 and rain_chance < 30:
        activity = "Great day for a walk, park or outdoor café."

    pref = (activity_pref or PROFESSIONS.get(profession, {}).get("activity") or "general").lower()
    if pref == "sports":
        if rain_chance >= 40 or "rain" in desc or "thunder" in desc:
            activity = "Outdoor sports not ideal — indoor training recommended."
        elif t is not None and 15 <= t <= 30:
            activity = "Good conditions for running, cycling or outdoor sports."
        else:
            activity = "Adjust training intensity for temperature; warm up well."
    elif pref == "travel":
        if rain_chance >= 50 or "thunder" in desc:
            activity = "Travel with rain gear; expect possible delays."
        elif t is not None and t >= 38:
            activity = "Very hot for travel — prefer early/late movement, carry water."
        else:
            activity = "Reasonable day for travel; check hourly rain before long trips."
    elif pref == "farming":
        if rain_chance >= 60 or precip >= 2:
            activity = "Useful rain possible — avoid spraying; check drainage."
        elif t is not None and t >= 40:
            activity = "Extreme heat — limit field work to early morning / evening."
        else:
            activity = "Plan field work in cooler hours; watch the hourly forecast."

    if profession == "student" and rain_chance >= 40:
        activity += " Carry bag cover for books/laptop."
    if profession == "office" and aqi_note_needed(current):
        pass

    return {"outfit": outfit, "activity": activity, "emoji": emoji}


def aqi_note_needed(current):
    return False


def fetch_weather(place: dict, forecast_days: int = 7, activity_pref: str = "general", profession: str = "general"):
    response = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "timezone": place.get("timezone", "auto"),
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,weather_code,wind_speed_10m",
            "hourly": "temperature_2m,precipitation_probability,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,precipitation_probability_max",
            "forecast_days": max(1, min(int(forecast_days), 7)),
        },
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    data = response.json()
    current = data.get("current", {})
    hourly = data.get("hourly", {})
    daily = data.get("daily", {})

    current_weather = {
        "time": current.get("time"),
        "temperature": current.get("temperature_2m"),
        "feels_like": current.get("apparent_temperature"),
        "humidity": current.get("relative_humidity_2m"),
        "wind_speed": current.get("wind_speed_10m"),
        "precipitation": current.get("precipitation"),
        "description": weather_description(current.get("weather_code")),
        "is_day": current.get("is_day", 1),
        "weather_code": current.get("weather_code"),
    }

    times = hourly.get("time", [])
    temps = hourly.get("temperature_2m") or []
    probs = hourly.get("precipitation_probability") or []
    codes = hourly.get("weather_code") or []
    hourly_items = []
    for i, time in enumerate(times[:24]):
        hourly_items.append({
            "time": time,
            "temperature": temps[i] if i < len(temps) else None,
            "precipitation_probability": probs[i] if i < len(probs) else None,
            "description": weather_description(codes[i] if i < len(codes) else None),
        })

    dates = daily.get("time", [])
    maxs = daily.get("temperature_2m_max") or []
    mins = daily.get("temperature_2m_min") or []
    codes = daily.get("weather_code") or []
    rains = daily.get("precipitation_probability_max") or []
    sunrises = daily.get("sunrise") or []
    sunsets = daily.get("sunset") or []
    daily_items = []
    for i, date in enumerate(dates):
        daily_items.append({
            "date": date,
            "max": maxs[i] if i < len(maxs) else None,
            "min": mins[i] if i < len(mins) else None,
            "description": weather_description(codes[i] if i < len(codes) else None),
            "rain_chance": rains[i] if i < len(rains) else None,
            "sunrise": sunrises[i] if i < len(sunrises) else None,
            "sunset": sunsets[i] if i < len(sunsets) else None,
        })

    aqi = fetch_air_quality(place["latitude"], place["longitude"])
    tips = generate_outfit_and_activity(current_weather, daily_items, activity_pref, profession)
    alerts = generate_alerts(current_weather, daily_items, aqi)
    news = generate_news_links(place)

    return {
        "location": place,
        "current": current_weather,
        "hourly": hourly_items,
        "daily": daily_items,
        "timezone": data.get("timezone", place.get("timezone", "auto")),
        "tips": tips,
        "aqi": aqi,
        "alerts": alerts,
        "news": news,
        "profession": profession,
    }


# ---------- Auth routes ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if is_logged_in():
        return redirect(url_for("index"))
    error = None
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        conn.close()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["profession"] = user["profession"] or "general"
            session["home_city"] = user["home_city"] or ""
            session["is_guest"] = False
            return redirect(url_for("index"))
        error = "Invalid username or password."
    return render_template("login.html", mode="login", error=error, professions=PROFESSIONS)


@app.route("/register", methods=["GET", "POST"])
def register():
    if is_logged_in():
        return redirect(url_for("index"))
    error = None
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        profession = request.form.get("profession") or "general"
        home_city = (request.form.get("home_city") or "").strip()
        if profession not in PROFESSIONS:
            profession = "general"
        if len(username) < 3:
            error = "Username must be at least 3 characters."
        elif len(password) < 4:
            error = "Password must be at least 4 characters."
        else:
            try:
                conn = get_db()
                conn.execute(
                    "INSERT INTO users (username, password_hash, profession, home_city) VALUES (?, ?, ?, ?)",
                    (username, generate_password_hash(password), profession, home_city),
                )
                conn.commit()
                user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
                conn.close()
                session.clear()
                session["user_id"] = user["id"]
                session["username"] = user["username"]
                session["profession"] = user["profession"]
                session["home_city"] = user["home_city"] or ""
                session["is_guest"] = False
                return redirect(url_for("index"))
            except sqlite3.IntegrityError:
                error = "Username already taken. Choose another."
    return render_template("login.html", mode="register", error=error, professions=PROFESSIONS)


@app.route("/guest", methods=["GET", "POST"])
def guest_login():
    """Enter the app without creating an account."""
    if is_logged_in() and not session.get("is_guest"):
        return redirect(url_for("index"))
    session.clear()
    session["is_guest"] = True
    session["user_id"] = None
    session["username"] = "Guest"
    session["profession"] = "general"
    session["home_city"] = ""
    return redirect(url_for("index"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/api/profile", methods=["GET", "POST"])
@login_required
def profile_api():
    if request.method == "GET":
        return jsonify({
            "username": session.get("username"),
            "profession": session.get("profession", "general"),
            "home_city": session.get("home_city", ""),
            "professions": {k: v["label"] for k, v in PROFESSIONS.items()},
        })
    data = request.get_json(silent=True) or {}
    profession = data.get("profession") or session.get("profession") or "general"
    home_city = (data.get("home_city") or "").strip()
    if profession not in PROFESSIONS:
        profession = "general"
    # Guests: save only in session (no database row)
    if session.get("is_guest") or not session.get("user_id"):
        session["profession"] = profession
        session["home_city"] = home_city
        return jsonify({"ok": True, "profession": profession, "home_city": home_city, "guest": True})
    conn = get_db()
    conn.execute(
        "UPDATE users SET profession = ?, home_city = ? WHERE id = ?",
        (profession, home_city, session["user_id"]),
    )
    conn.commit()
    conn.close()
    session["profession"] = profession
    session["home_city"] = home_city
    return jsonify({"ok": True, "profession": profession, "home_city": home_city, "guest": False})


@app.route("/")
@login_required
def index():
    return render_template(
        "index.html",
        username=session.get("username") or "Guest",
        profession=session.get("profession", "general"),
        home_city=session.get("home_city", ""),
        professions=PROFESSIONS,
        is_guest=bool(session.get("is_guest")),
    )


@app.route("/api/weather")
@login_required
def weather_api():
    city = request.args.get("city", "").strip()
    lat = request.args.get("lat")
    lon = request.args.get("lon")
    forecast_days = request.args.get("days", "7")
    activity_pref = request.args.get("activity", "").strip().lower()
    profession = session.get("profession") or "general"
    if not activity_pref:
        activity_pref = PROFESSIONS.get(profession, {}).get("activity", "general")
    if activity_pref not in ("general", "sports", "travel", "farming"):
        activity_pref = "general"
    try:
        forecast_days = max(3, min(int(forecast_days), 7))
    except ValueError:
        forecast_days = 7

    try:
        if lat is not None and lon is not None:
            try:
                lat_f, lon_f = float(lat), float(lon)
            except ValueError:
                return jsonify({"error": "Invalid coordinates."}), 400
            place = reverse_geocode(lat_f, lon_f)
        elif city:
            place = geocode_city(city)
            if not place:
                return jsonify({"error": f'Could not find "{city}". Try another city or state name.'}), 404
        else:
            return jsonify({"error": "Enter a city/state or use Near me."}), 400
        return jsonify(fetch_weather(place, forecast_days, activity_pref, profession))
    except requests.RequestException:
        return jsonify({"error": "Could not reach weather service. Check internet and try again."}), 502
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Unexpected weather data. Try again later."}), 502


init_db()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
