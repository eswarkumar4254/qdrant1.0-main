from fastapi import FastAPI, Query, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import os
import time

# Imports from project modules
from qdrant_db.storage import CollegeDB
from scraper.sources import find_college_url
from scraper.scraper import CollegeScraper
# from scraper import run_scraper, run_scraper_with_groq # Removed broken import 

app = FastAPI(
    title="College Semantic Intelligence API",
    description="AI powered college information extractor with Groq enhancement",
    version="2.1"
)

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def home():
    return FileResponse('static/index.html')

@app.get("/api/college-data")
async def get_college_data(
    name: str = Query(..., description="Name of the college e.g. DTU"),
    force: bool = Query(False, description="Force rescrape even if data exists")
):
    print(f"API Request: Get data for '{name}' (Force: {force})")
    
    # 1. Resolve Canonical Name & URL
    # We resolve first to ensure we check the DB for the correct entity
    # e.g. "SPPU" -> "Pune University (SPPU)"
    url, canonical_name = find_college_url(name)
    target_name = canonical_name if canonical_name else name
    
    if canonical_name and canonical_name.lower() != name.lower():
        print(f"🔄 API: Resolved '{name}' -> '{target_name}'")

    # 2. Check Database (if not forced)
    db = CollegeDB()
    if not force:
        existing_data = db.search_college(target_name)
        if existing_data:
            print("✅ Returning cached data from Qdrant")
            return {"status": "success", "source": "kdb", "data": existing_data}

    # 3. Scrape
    print("🌍 Initiating Scrape Sequence...")
    
    if not url:
        return {"status": "error", "message": f"Could not find an official website or alias for '{target_name}'"}

    try:
        scraper = CollegeScraper()
        # Scrape data using TARGET NAME so it's stored under the canonical ID
        scraped_data = scraper.scrape(target_name, url=url)
        
        # 3. Save to DB
        success = db.save_college(scraped_data)
        
        if success:
            return {"status": "success", "source": "scraped", "data": scraped_data}
        else:
            return {"status": "error", "message": "Scraped successfully but failed to save to DB", "data": scraped_data}
            
    except Exception as e:
        return {"status": "error", "message": str(e)}

# Existing endpoints (preserved for compatibility) - REMOVED BROKEN ENDPOINTS
# The previous endpoints relied on 'run_scraper' which is not present in the codebase.
# We are only keeping the new confirmed working endpoint.
