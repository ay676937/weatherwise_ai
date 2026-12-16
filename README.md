# WeatherWise — Weather Dashboard

Responsive weather app with **alerts**, **news**, **air quality**, and smart tips.

## New features

### Weather Alerts (flood, storm, heat, etc.)
Automatically detects and shows:
- Heavy rain / flood risk
- Thunderstorms
- Extreme heat
- Strong wind
- Poor air quality
- Fog / cold

### Related News
One-click Google News searches for the location:
- Flood & rain news
- General weather updates
- Disaster / IMD alerts

### Also included
- Indian states fixed (Uttar Pradesh, Jharkhand, etc. resolve correctly)
- Air Quality (US AQI + PM2.5/PM10)
- °C / °F toggle
- “Near me” location button
- Recent searches
- Shareable URLs (`?city=Lucknow`)
- Smart outfit & activity tips

## Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000

## Stack
Flask · Open-Meteo (weather + air quality) · Google News search links
