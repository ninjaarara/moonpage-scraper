# Moonpage Novel Scraper API

REST API untuk scraping novel dari **moonpage.top** menggunakan Playwright + CDP session. Deploy ke **Render** (free tier support Playwright).

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Health check |
| POST | `/scrape` | Scrape full novel (chapters + content) |
| POST | `/scrape/chapters` | Hanya daftar chapter (lebih cepat) |
| POST | `/scrape/chapter/{content_id}/{chapter_id}` | Scrape satu chapter |

## Request Format

```json
POST /scrape
{
  "contentId": "D27KCYROlSbJjJHO",
  "pId": "460765910682624000"
}
```

## Response Format

```json
{
  "contentId": "D27KCYROlSbJjJHO",
  "pId": "460765910682624000",
  "totalChapters": 150,
  "chapters": [
    {
      "chapterNumber": 1,
      "chapterName": "Chapter 1",
      "chapterId": "xxx",
      "isFree": true,
      "price": 0,
      "cdnUrl": "https://cdn.xxx/chapter.txt",
      "contentLength": 3245,
      "contentPreview": "First 500 chars..."
    }
  ]
}
```

## Deploy ke Render

1. Push repo ke GitHub
2. Di Render dashboard: **New > Web Service** > connect repo
3. Render auto-detect `render.yaml` — klik **Deploy**
4. Tunggu build (install Playwright + Chromium ~3-5 menit)
5. API live di `https://your-app.onrender.com`

## Local Development

```bash
pip install -r requirements.txt
playwright install chromium
python main.py
# Server jalan di http://localhost:8000
# Docs: http://localhost:8000/docs
```

## Catatan

- **Free tier Render**: spin-down setelah 15 menit idle, cold start ~30-60s
- Scrape full novel butuh ~30-60s tergantung jumlah chapter
- Gunakan endpoint `/scrape/chapters` dulu untuk cek daftar, lalu `/scrape/chapter/{id}` per chapter jika perlu konten full
- Rate limit: moonpage.top bisa block IP kalau terlalu agresif

## Struktur

```
.
├── main.py          # FastAPI app
├── scraper.py       # Playwright + CDP scraper
├── requirements.txt
├── render.yaml      # Render config
└── .gitignore
```