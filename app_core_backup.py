from flask import Flask, render_template, request, jsonify
import requests
import re
from urllib.parse import quote_plus

app = Flask(__name__)
TIMEOUT = 12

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
    "ladakh": "Leh",
    "meghalaya": "Shillong", "manipur": "Imphal", "mizoram": "Aizawl",
    "nagaland": "Kohima", "tripura": "Agartala", "sikkim": "Gangtok",
    "arunachal pradesh": "Itanagar",
    "andaman and nicobar": "Port Blair", "andaman": "Port Blair",
    "puducherry": "Puducherry", "pondicherry": "Puducherry",
    "chandigarh": "Chandigarh", "lakshadweep": "Kavaratti",
}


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
    """Resolve coordinates to a place name using OpenStreetMap Nominatim."""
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
            params={
                "lat": lat,
                "lon": lon,
                "format": "json",
                "zoom": 12,
                "addressdetails": 1,
            },
            headers={"User-Agent": "WeatherWise-MiniProject/1.0 (academic use)"},
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        data = r.json()
        addr = data.get("address") or {}
        name = (
            addr.get("city")
            or addr.get("town")
            or addr.get("village")
            or addr.get("suburb")
            or addr.get("county")
            or data.get("name")
            or "Your location"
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
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "pm2_5,pm10,us_aqi,european_aqi",
            },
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
            "us_aqi": None,
            "european_aqi": None,
            "pm2_5": None,
            "pm10": None,
            "label": "Unavailable",
            "level": "unknown",
        }


def generate_alerts(current: dict, daily: list, aqi: dict) -> list:
    """Detect flood risk, storms, heat, wind, poor air quality, etc."""
    alerts = []
    desc = (current.get("description") or "").lower()
    temp = current.get("temperature")
    feels = current.get("feels_like")
    wind = current.get("wind_speed") or 0
    precip = current.get("precipitation") or 0
    t = feels if feels is not None else temp

    today_rain = 0
    max_rain_3d = 0
    heavy_rain_days = 0
    if daily:
        today_rain = daily[0].get("rain_chance") or 0
        for d in daily[:3]:
            rc = d.get("rain_chance") or 0
            max_rain_3d = max(max_rain_3d, rc)
            if rc >= 70:
                heavy_rain_days += 1

    # Flood / heavy rain risk
    if "violent rain" in desc or "heavy rain" in desc or precip >= 10:
        alerts.append({
            "type": "flood",
            "severity": "high",
            "title": "Heavy rain / flood risk",
            "message": "Intense rainfall expected. Avoid low-lying areas, underpasses, and flooded roads. Follow local advisories.",
            "icon": "🌊",
        })
    elif heavy_rain_days >= 2 or max_rain_3d >= 80 or today_rain >= 75:
        alerts.append({
            "type": "flood",
            "severity": "medium",
            "title": "Elevated flood risk",
            "message": "Several days of high rain chance. Waterlogging and local flooding possible in vulnerable areas.",
            "icon": "🌧️",
        })
    elif today_rain >= 50 or "rain" in desc:
        alerts.append({
            "type": "rain",
            "severity": "low",
            "title": "Rain likely",
            "message": "Carry an umbrella. Light flooding possible in poorly drained spots during heavy showers.",
            "icon": "☔",
        })

    # Thunderstorm
    if "thunder" in desc or "hail" in desc:
        alerts.append({
            "type": "storm",
            "severity": "high",
            "title": "Thunderstorm warning",
            "message": "Seek sturdy shelter. Avoid open fields, tall trees, and metal objects. Unplug sensitive electronics if lightning is close.",
            "icon": "⛈️",
        })

    # Heat
    if t is not None and t >= 42:
        alerts.append({
            "type": "heat",
            "severity": "high",
            "title": "Extreme heat",
            "message": "Dangerous heat levels. Stay indoors during peak hours, drink water often, and check on vulnerable people.",
            "icon": "🔥",
        })
    elif t is not None and t >= 38:
        alerts.append({
            "type": "heat",
            "severity": "medium",
            "title": "Heat advisory",
            "message": "High temperatures. Limit outdoor activity 11 am–4 pm, wear light clothing, and stay hydrated.",
            "icon": "🥵",
        })

    # Wind
    if wind >= 50:
        alerts.append({
            "type": "wind",
            "severity": "high",
            "title": "Strong winds",
            "message": "Secure loose outdoor items. Be careful near trees and temporary structures.",
            "icon": "💨",
        })
    elif wind >= 35:
        alerts.append({
            "type": "wind",
            "severity": "medium",
            "title": "Windy conditions",
            "message": "Gusty winds possible. Hold onto umbrellas and be cautious on two-wheelers.",
            "icon": "🌬️",
        })

    # Air quality
    us_aqi = aqi.get("us_aqi")
    if us_aqi is not None:
        if us_aqi >= 201:
            alerts.append({
                "type": "aqi",
                "severity": "high",
                "title": "Very poor air quality",
                "message": f"US AQI {us_aqi}. Limit outdoor activity, especially for children, elderly, and those with lung/heart conditions. Consider a mask.",
                "icon": "😷",
            })
        elif us_aqi >= 151:
            alerts.append({
                "type": "aqi",
                "severity": "medium",
                "title": "Unhealthy air quality",
                "message": f"US AQI {us_aqi}. Sensitive groups should reduce prolonged outdoor exertion.",
                "icon": "🌫️",
            })

    # Fog
    if "fog" in desc:
        alerts.append({
            "type": "fog",
            "severity": "medium",
            "title": "Fog / low visibility",
            "message": "Drive slowly with headlights on. Allow extra time for travel.",
            "icon": "🌁",
        })

    # Cold
    if t is not None and t <= 2:
        alerts.append({
            "type": "cold",
            "severity": "medium",
            "title": "Cold conditions",
            "message": "Dress in warm layers. Watch for icy patches if surfaces are wet.",
            "icon": "🥶",
        })

    return alerts


def generate_news_links(place: dict) -> list:
    """Build useful news search links (no API key required)."""
    name = place.get("name") or "weather"
    admin1 = place.get("admin1") or ""
    country = place.get("country") or ""

    # Prefer city; fall back to state/region
    location = name
    if place.get("resolved_from"):
        location = place["resolved_from"]
    if admin1 and admin1.lower() not in location.lower():
        query_base = f"{name} {admin1}"
    else:
        query_base = location

    queries = [
        ("Flood & rain news", f"{query_base} flood OR flooding OR waterlogging"),
        ("Weather updates", f"{query_base} weather OR rain OR storm"),
        ("Disaster / alert news", f"{query_base} (IMD OR weather alert OR cyclone OR heatwave)"),
    ]

    links = []
    for title, q in queries:
        encoded = quote_plus(q)
        links.append({
            "title": title,
            "url": f"https://news.google.com/search?q={encoded}&hl=en-IN&gl=IN&ceid=IN:en",
            "query": q,
        })
    return links


def generate_outfit_and_activity(current: dict, daily: list, activity_pref: str = "general") -> dict:
    temp = current.get("temperature")
    feels = current.get("feels_like")
    humidity = current.get("humidity")
    wind = current.get("wind_speed")
    precip = current.get("precipitation") or 0
    desc = (current.get("description") or "").lower()
    rain_chance = daily[0].get("rain_chance") or 0 if daily else 0

    t = feels if feels is not None else temp
    if t is None:
        return {
            "outfit": "Dress for the weather and check a local forecast.",
            "activity": "Stay flexible and keep an eye on the sky.",
            "emoji": "🌤️",
        }

    if t >= 35:
        outfit = "Very light cotton / linen, shorts, sandals, sun hat, sunglasses, and carry water."
        emoji = "🥵"
    elif t >= 28:
        outfit = "Breathable cotton or linen, t-shirt, light pants or shorts, sunscreen, and a cap."
        emoji = "☀️"
    elif t >= 22:
        outfit = "Comfortable day clothes — light shirt or kurta, optional light jacket for evening."
        emoji = "😊"
    elif t >= 15:
        outfit = "Long sleeves, light sweater or hoodie, and closed shoes."
        emoji = "🧥"
    elif t >= 8:
        outfit = "Warm jacket, sweater, long pants, and a light scarf."
        emoji = "🧣"
    else:
        outfit = "Heavy coat, warm layers, gloves, and a beanie. Stay dry."
        emoji = "🥶"

    if "thunder" in desc or rain_chance >= 70 or precip >= 2:
        outfit += " Carry a waterproof jacket or umbrella — rain is likely."
        emoji = "⛈️"
    elif "rain" in desc or "drizzle" in desc or rain_chance >= 40:
        outfit += " Keep a compact umbrella handy."
        emoji = "🌧️"
    elif "snow" in desc:
        outfit = "Waterproof boots, warm coat, gloves, and layers. Watch for slippery paths."
        emoji = "❄️"
    elif "fog" in desc:
        outfit += " Visibility is low — wear bright or reflective clothing if outside."
        emoji = "🌫️"

    if humidity and humidity >= 80 and t and t >= 26:
        outfit += " High humidity will make it feel sticky — choose moisture-wicking fabric."
    if wind and wind >= 30:
        outfit += " It is windy — secure loose items and consider a windbreaker."

    if "thunder" in desc or rain_chance >= 70:
        activity = "Indoor day: café, museum, board games, or a good movie. Avoid open fields."
    elif "heavy rain" in desc or precip >= 5:
        activity = "Stay indoors or plan covered activities. Roads may be slippery."
    elif "rain" in desc or rain_chance >= 40:
        activity = "Short outdoor plans are fine with an umbrella. Keep a backup indoor option."
    elif "snow" in desc:
        activity = "Great for a short snow walk if paths are safe; otherwise cozy indoor time."
    elif t is not None and t >= 38:
        activity = "Limit outdoor time. Stay hydrated, seek shade, and avoid peak sun (11–15)."
    elif t is not None and 18 <= t <= 28 and rain_chance < 30:
        activity = "Perfect for a walk, park, cycling, or outdoor café. Enjoy the day!"
    elif t is not None and t < 10:
        activity = "Good for a brisk walk if dressed warmly, or indoor sports / reading by a window."
    else:
        activity = "Pleasant conditions for light outdoor activity. Check the hourly forecast before long trips."

    # Adjust tip by user-selected activity preference
    pref = (activity_pref or "general").lower()
    if pref == "sports":
        if rain_chance >= 40 or "rain" in desc or "thunder" in desc:
            activity = "Outdoor sports not ideal — try indoor training or gym today."
        elif t is not None and 15 <= t <= 30:
            activity = "Good conditions for running, cycling or outdoor sports. Stay hydrated."
        else:
            activity = "Adjust intensity for the temperature; warm up well if it is cold."
    elif pref == "travel":
        if rain_chance >= 50 or "thunder" in desc:
            activity = "Travel with umbrella/raincoat; expect possible delays on roads."
        elif t is not None and t >= 38:
            activity = "Very hot for travel — prefer early morning or evening movement, carry water."
        else:
            activity = "Reasonable day for local travel; check hourly rain before long trips."
    elif pref == "farming":
        if rain_chance >= 60 or precip >= 2:
            activity = "Useful rain for crops possible — avoid spraying; check field drainage."
        elif t is not None and t >= 40:
            activity = "Extreme heat — limit field work to early morning / late evening."
        else:
            activity = "Plan field work around the cooler hours; watch the hourly forecast."

    return {"outfit": outfit, "activity": activity, "emoji": emoji}


def fetch_weather(place: dict, forecast_days: int = 7, activity_pref: str = "general"):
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

    hourly_items = []
    times = hourly.get("time", [])
    temps = hourly.get("temperature_2m") or []
    probs = hourly.get("precipitation_probability") or []
    codes = hourly.get("weather_code") or []
    for i, time in enumerate(times[:24]):
        hourly_items.append({
            "time": time,
            "temperature": temps[i] if i < len(temps) else None,
            "precipitation_probability": probs[i] if i < len(probs) else None,
            "description": weather_description(codes[i] if i < len(codes) else None),
        })

    daily_items = []
    dates = daily.get("time", [])
    maxs = daily.get("temperature_2m_max") or []
    mins = daily.get("temperature_2m_min") or []
    codes = daily.get("weather_code") or []
    rains = daily.get("precipitation_probability_max") or []
    sunrises = daily.get("sunrise") or []
    sunsets = daily.get("sunset") or []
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
    tips = generate_outfit_and_activity(current_weather, daily_items, activity_pref)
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
    }


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/weather")
def weather_api():
    city = request.args.get("city", "").strip()
    lat = request.args.get("lat")
    lon = request.args.get("lon")
    forecast_days = request.args.get("days", "7")
    activity_pref = request.args.get("activity", "general").strip().lower() or "general"
    if activity_pref not in ("general", "sports", "travel", "farming"):
        activity_pref = "general"
    try:
        forecast_days = int(forecast_days)
    except ValueError:
        forecast_days = 7
    forecast_days = max(3, min(forecast_days, 7))

    try:
        if lat is not None and lon is not None:
            try:
                lat_f = float(lat)
                lon_f = float(lon)
            except ValueError:
                return jsonify({"error": "Invalid coordinates."}), 400
            place = reverse_geocode(lat_f, lon_f)
        elif city:
            place = geocode_city(city)
            if not place:
                return jsonify({
                    "error": f'Could not find "{city}". Try a city name (e.g. Lucknow) or a full state name.'
                }), 404
        else:
            return jsonify({"error": "Please enter a city/state or allow location access."}), 400

        return jsonify(fetch_weather(place, forecast_days=forecast_days, activity_pref=activity_pref))
    except requests.RequestException:
        return jsonify({
            "error": "Could not reach the weather service. Check your internet connection and try again."
        }), 502
    except (KeyError, TypeError, ValueError):
        return jsonify({
            "error": "The weather service returned unexpected data. Please try again later."
        }), 502


if __name__ == "__main__":
    app.run(debug=True, port=5000)
