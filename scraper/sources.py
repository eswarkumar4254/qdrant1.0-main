import requests
from bs4 import BeautifulSoup
import re

import json
import os
from difflib import get_close_matches

# Check for universities.json first (user preference), then data.json
DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "universities.json")
if not os.path.exists(DATA_FILE):
    DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data.json")

def load_college_data():
    """Loads college data from JSON file."""
    if not os.path.exists(DATA_FILE):
        return []
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"⚠️ Error loading data.json: {e}")
        return []

def find_college_url(college_name):
    """
    Looking for URL with advanced Alias/Abbreviation support.
    Returns: (url, canonical_name)
    """
    print(f"🔎 Looking for URL for: {college_name}")
    
    # 1. Load Data
    colleges = load_college_data()
    
    # 2. Build Lookup Maps
    # Value format: (url, original_name)
    name_map = {}
    alias_map = {}
    
    for c in colleges:
        # Prefer "name" (universities.json) or "university_name" (data.json)
        original_name = c.get("name") or c.get("university_name")
        if original_name:
            url = get_url_from_data(c)
            # We map even if URL is missing, we might want the canonical Name? 
            # But the requirement implies we need URL to scrape. 
            # For now, let's keep requiring URL, or return None url but valid Name.
            if not url: continue
            
            # Standardize
            clean_name = original_name.lower().strip()
            name_map[clean_name] = (url, original_name)
            
            # Extract Abbreviation from parenthesis e.g. "University (ABBR)"
            if "(" in original_name and ")" in original_name:
                import re
                match = re.search(r'\((.*?)\)', original_name)
                if match:
                    abbrev = match.group(1).lower().strip()
                    alias_map[abbrev] = (url, original_name)
            
            # Manual Common Aliases (Heuristic)
            if "indian institute of technology" in clean_name:
                city = clean_name.replace("indian institute of technology", "").strip()
                alias_map[f"iit {city}"] = (url, original_name)
                alias_map[f"iit{city}"] = (url, original_name)
            
            if "national institute of technology" in clean_name:
                city = clean_name.replace("national institute of technology", "").strip()
                alias_map[f"nit {city}"] = (url, original_name)
                alias_map[f"nit{city}"] = (url, original_name)

    # 3. Search Logic
    query = college_name.lower().strip()
    
    # A. Direct Match
    if query in name_map:
        url, name = name_map[query]
        print(f"✅ Exact match found: {query} -> {name}")
        return url, name
        
    if query in alias_map:
        url, name = alias_map[query]
        print(f"✅ Alias/Abbreviation match found: {query.upper()} -> {name}")
        return url, name
        
    # B. Fuzzy Match (Aliases)
    best_alias_match = get_close_matches(query, list(alias_map.keys()), n=1, cutoff=0.8)
    if best_alias_match:
        match_key = best_alias_match[0]
        url, name = alias_map[match_key]
        print(f"⚡ Fuzzy Alias match: '{query}' -> '{match_key.upper()}' ({name})")
        return url, name

    # C. Fuzzy Match (Full Names)
    possible_names = list(name_map.keys())
    matches = get_close_matches(query, possible_names, n=1, cutoff=0.6)
    
    if matches:
        best_match_key = matches[0]
        url, name = name_map[best_match_key]
        print(f"⚡ Fuzzy Name match in local JSON: '{best_match_key}'")
        return url, name
        
    # D. Substring Match (Last Resort)
    for key, (url, name) in name_map.items():
        if query in key and len(query) > 4:
            print(f"⚡ Substring match: '{query}' in '{key}'")
            return url, name

    # E. Token Overlap Match (Robust Partial Search)
    query_tokens = set(clean_text_tokens(query))
    if not query_tokens: return None, None

    best_overlap_score = 0
    best_overlap_res = (None, None)

    for key, (url, name) in name_map.items():
        name_tokens = set(clean_text_tokens(key))
        intersection = query_tokens.intersection(name_tokens)
        
        if len(query_tokens) > 0:
            score = len(intersection) / len(query_tokens)
            if key.startswith(query.split()[0]):
                score += 0.1
            
            if score > 0.6 and score > best_overlap_score:
                best_overlap_score = score
                best_overlap_res = (url, name)
    
    if best_overlap_res[0]:
        print(f"⚡ Token overlap match: '{query}' -> '{best_overlap_res[1]}'")
        return best_overlap_res

    print("⚠️ Not found in local JSON.")
    return None, None

def clean_text_tokens(text):
    """Helper to tokenize and ignore common stop words"""
    stop_words = {"of", "the", "and", "in", "for", "university", "institute", "college", "technology", "science"}
    tokens = text.lower().replace(",", "").replace(".", "").split()
    return [t for t in tokens if t not in stop_words and len(t) > 2]

def get_url_from_data(college_data):
    return college_data.get("website") or \
           college_data.get("contact_info", {}).get("website") or \
           college_data.get("college_url")

def find_info_sources(college_name):
    """
    Finds informational links (Wikipedia, Shiksha, etc.) for missing data.
    """
    print(f"🔎 Searching for extra info sources for: {college_name}")
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        }
        query = f"{college_name} wikipedia shiksha careers360"
        url = f"https://html.duckduckgo.com/html/?q={query}"
        
        response = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(response.text, 'html.parser')
        
        results = []
        for link in soup.find_all('a', class_='result__a'):
            href = link['href']
            # We explicitly WANT these "secondary" sources now
            if any(x in href for x in ['wikipedia.org', 'shiksha.com', 'careers360.com', 'collegedekho.com', 'collegedunia.com']):
                results.append(href)
                if len(results) >= 3: # Increased limit to 3 to catch more variety
                    break
        
        return results

        return results
    except Exception as e:
        print(f"⚠️ Secondary search failed: {e}")
        return []

def find_specific_sources(college_name, topic):
    """
    Finds detailed sources for specific topics like 'placements' or 'fees'.
    """
    print(f"🔎 Searching for {topic} details for: {college_name}")
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        }
        # Targeted query
        query = f"{college_name} {topic} stats data"
        url = f"https://html.duckduckgo.com/html/?q={query}"
        
        response = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(response.text, 'html.parser')
        
        results = []
        for link in soup.find_all('a', class_='result__a'):
            href = link['href']
            # Accept reputable education sites or news
            if any(x in href for x in ['shiksha.com', 'careers360.com', 'collegedunia.com', 'timesofindia', 'hindustantimes', 'iirf.in']):
                results.append(href)
                if len(results) >= 2: 
                    break
        return results

    except Exception as e:
        print(f"⚠️ Targeted {topic} search failed: {e}")
        return []
