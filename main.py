#!/usr/bin/env python3
"""
Moonpage Scraper REST API - FastAPI wrapper for Render deployment
"""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from scraper import MoonpageCDPScraper


class NovelRequest(BaseModel):
    contentId: str = Field(..., description="Content ID dari moonpage URL")
    pId: str = Field(..., description="pId dari moonpage URL")


class ChapterResponse(BaseModel):
    chapterNumber: int
    chapterName: str
    chapterId: str
    isFree: bool
    price: int
    cdnUrl: Optional[str] = None
    contentLength: int
    contentPreview: Optional[str] = None


class ScrapeResponse(BaseModel):
    contentId: str
    pId: str
    totalChapters: int
    chapters: list[ChapterResponse]


scraper_instance: Optional[MoonpageCDPScraper] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global scraper_instance
    print("[+] Starting scraper service...")
    yield
    if scraper_instance:
        await scraper_instance.close()
    print("[+] Scraper service stopped")


app = FastAPI(
    title="Moonpage Novel Scraper API",
    description="REST API untuk scraping novel dari moonpage.top via Playwright + CDP",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "moonpage-scraper"}


@app.post("/scrape", response_model=ScrapeResponse)
async def scrape_novel(request: NovelRequest):
    """
    Scrape full novel chapters dari moonpage.top
    
    - **contentId**: Contoh: D27KCYROlSbJjJHO
    - **pId**: Contoh: 460765910682624000
    """
    global scraper_instance
    
    scraper = MoonpageCDPScraper(headless=True)
    scraper_instance = scraper
    
    try:
        await scraper.launch()
        result = await scraper.scrape_novel(request.contentId, request.pId)
        
        if not result:
            raise HTTPException(status_code=502, detail="Gagal scraping novel")
        
        chapters = [
            ChapterResponse(
                chapterNumber=ch["chapterNumber"],
                chapterName=ch["chapterName"],
                chapterId=ch["chapterId"],
                isFree=ch["isFree"],
                price=ch["price"],
                cdnUrl=ch.get("cdnUrl"),
                contentLength=ch["contentLength"],
                contentPreview=ch.get("content")[:500] if ch.get("content") else None,
            )
            for ch in result["chapters"]
        ]
        
        return ScrapeResponse(
            contentId=result["contentId"],
            pId=result["pId"],
            totalChapters=result["totalChapters"],
            chapters=chapters,
        )
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await scraper.close()
        scraper_instance = None


@app.post("/scrape/chapters", response_model=list[ChapterResponse])
async def scrape_chapter_list(request: NovelRequest):
    """
    Hanya ambil daftar chapter (tanpa konten full) - lebih cepat
    """
    global scraper_instance
    
    scraper = MoonpageCDPScraper(headless=True)
    scraper_instance = scraper
    
    try:
        await scraper.launch()
        await scraper.navigate_to_reader(request.contentId, request.pId)
        await scraper.inject_extraction_script()
        await scraper.capture_jwt_from_network()
        
        api_result = await scraper.call_chapter_list_api(request.contentId, request.pId)
        if not api_result or api_result.get("code") != 0:
            raise HTTPException(status_code=502, detail="Gagal ambil chapter list")
        
        chapters = api_result["data"]["records"]
        result = []
        for ch in chapters:
            cdn_url = ch.get("bookChapterFreeFileUrl") or ch.get("bookChapterFileUrl")
            result.append(ChapterResponse(
                chapterNumber=ch["sequenceNo"],
                chapterName=ch["chapterName"],
                chapterId=ch["id"],
                isFree=ch["lockStatus"] == 1,
                price=ch["chapterPrice"],
                cdnUrl=cdn_url,
                contentLength=0,
                contentPreview=None,
            ))
        
        return result
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await scraper.close()
        scraper_instance = None


@app.post("/scrape/chapter/{content_id}/{chapter_id}")
async def scrape_single_chapter(
    content_id: str,
    chapter_id: str,
    p_id: str = Query(..., description="pId novel"),
):
    """
    Scrape satu chapter saja via CDN URL
    """
    global scraper_instance
    
    scraper = MoonpageCDPScraper(headless=True)
    scraper_instance = scraper
    
    try:
        await scraper.launch()
        await scraper.navigate_to_reader(content_id, p_id)
        await scraper.inject_extraction_script()
        await scraper.capture_jwt_from_network()
        
        api_result = await scraper.call_chapter_list_api(content_id, p_id)
        if not api_result or api_result.get("code") != 0:
            raise HTTPException(status_code=502, detail="Gagal ambil chapter list")
        
        chapter = next((c for c in api_result["data"]["records"] if c["id"] == chapter_id), None)
        if not chapter:
            raise HTTPException(status_code=404, detail="Chapter tidak ditemukan")
        
        cdn_url = chapter.get("bookChapterFreeFileUrl") or chapter.get("bookChapterFileUrl")
        if not cdn_url:
            raise HTTPException(status_code=404, detail="CDN URL tidak tersedia")
        
        content = await scraper.fetch_chapter_content(cdn_url)
        
        return {
            "chapterNumber": chapter["sequenceNo"],
            "chapterName": chapter["chapterName"],
            "chapterId": chapter["id"],
            "isFree": chapter["lockStatus"] == 1,
            "price": chapter["chapterPrice"],
            "cdnUrl": cdn_url,
            "content": content,
        }
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await scraper.close()
        scraper_instance = None


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)