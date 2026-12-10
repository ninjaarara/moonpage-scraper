#!/usr/bin/env python3
"""
Headless Chrome + CDP + Script Injection untuk scraping moonpage.top
Menggunakan Playwright dengan CDP session untuk inject script dan extract JWT/cookies
"""

import asyncio
import json
import re
from urllib.parse import urlparse, parse_qs
from playwright.async_api import async_playwright


class MoonpageCDPScraper:
    def __init__(self, headless=True):
        self.headless = headless
        self.browser = None
        self.context = None
        self.page = None
        self.cdp_session = None
        self.jwt_token = None
        self.cookies = {}
        self.custom_headers = {}
        self.captured_request_headers = {}

    async def launch(self):
        """Launch Chrome dengan CDP enabled"""
        self.playwright = await async_playwright().start()
        
        self.browser = await self.playwright.chromium.launch(
            headless=self.headless,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--disable-dev-shm-usage',
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-web-security',
                '--disable-features=IsolateOrigins,site-per-process',
                '--ignore-certificate-errors',
                '--ignore-ssl-errors',
                '--allow-insecure-localhost',
            ]
        )
        
        self.context = await self.browser.new_context(
            user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            viewport={'width': 1280, 'height': 720},
            locale='en-US',
            timezone_id='Asia/Jakarta',
            ignore_https_errors=True,
        )
        
        self.page = await self.context.new_page()
        
        # Create CDP session
        self.cdp_session = await self.context.new_cdp_session(self.page)
        
        # Enable Network domain untuk capture request
        await self.cdp_session.send('Network.enable')
        await self.cdp_session.send('Page.enable')
        await self.cdp_session.send('Runtime.enable')
        
        print("[+] Chrome launched with CDP session")

    async def inject_extraction_script(self):
        """Inject script ke page context untuk extract JWT, cookies, headers"""
        
        extraction_script = """
        (() => {
            const result = {
                jwt: null,
                cookies: {},
                localStorage: {},
                sessionStorage: {},
                customHeaders: {},
            };
            
            // 1. Extract cookies
            document.cookie.split(';').forEach(c => {
                const [k, ...v] = c.trim().split('=');
                if (k) result.cookies[k] = v.join('=');
            });
            
            // 2. Extract localStorage
            for (let i = 0; i < localStorage.length; i++) {
                const key = localStorage.key(i);
                result.localStorage[key] = localStorage.getItem(key);
            }
            
            // 3. Extract sessionStorage
            for (let i = 0; i < sessionStorage.length; i++) {
                const key = sessionStorage.key(i);
                result.sessionStorage[key] = sessionStorage.getItem(key);
            }
            
            // 4. Find JWT in localStorage/sessionStorage
            const jwtKeys = ['token', 'access_token', 'authorization', 'jwt', 'auth_token', 'TOKEN'];
            for (const key of jwtKeys) {
                if (result.localStorage[key]) {
                    result.jwt = result.localStorage[key];
                    break;
                }
                if (result.sessionStorage[key]) {
                    result.jwt = result.sessionStorage[key];
                    break;
                }
            }
            
            // 5. Also check for JWT in cookies
            if (!result.jwt && result.cookies['token']) {
                result.jwt = result.cookies['token'];
            }
            
            return result;
        })()
        """
        
        result = await self.cdp_session.send('Runtime.evaluate', {
            'expression': extraction_script,
            'returnByValue': True,
            'awaitPromise': True
        })
        
        data = result.get('result', {}).get('value', {})
        
        self.cookies = data.get('cookies', {})
        self.jwt_token = data.get('jwt')
        self.custom_headers = data.get('customHeaders', {})
        
        print(f"[+] Extracted cookies: {len(self.cookies)} items")
        print(f"[+] JWT token: {'Found' if self.jwt_token else 'Not found in storage'}")
        
        return data

    async def capture_jwt_from_network(self):
        """Capture JWT dari network requests via CDP"""
        print("[+] Setting up network request interception...")
        
        def on_request(params):
            request = params.get('request', {})
            url = request.get('url', '')
            if 'getContentChapterBookList' in url or 'getContentDetail' in url:
                headers = request.get('headers', {})
                print(f"[+] Captured request to: {url}")
                
                auth = headers.get('authorization') or headers.get('Authorization')
                if auth and auth.startswith('Bearer '):
                    self.jwt_token = auth[7:]
                    print(f"[+] Captured JWT from network: {self.jwt_token[:50]}...")
                
                # Capture all headers
                for key, value in headers.items():
                    self.captured_request_headers[key] = value
        
        self.cdp_session.on('Network.requestWillBeSent', on_request)
        
        # Trigger a reload to capture requests
        await self.page.reload(wait_until='networkidle')
        await asyncio.sleep(3)
        
        # Use captured headers
        self.custom_headers = self.captured_request_headers

    async def navigate_to_reader(self, content_id, p_id):
        """Navigate ke moonpage.top reader SPA"""
        base_url = "https://mnovel-h5-influencer.moonpage.top/content"
        url = f"{base_url}/{content_id}/{p_id}?utm_source=talent&utm_campaign=talent&contentId={content_id}&pId={p_id}"
        
        print(f"[+] Navigating to: {url}")
        await self.page.goto(url, wait_until='networkidle', timeout=30000)
        await asyncio.sleep(2)
        
        # Wait for Vue app to mount
        await self.page.wait_for_selector('#app', timeout=10000)
        print("[+] Page loaded, Vue app mounted")

    async def call_chapter_list_api(self, content_id, p_id):
        """Panggil API getContentChapterBookList dengan headers lengkap"""
        import aiohttp
        
        # Use the captured headers directly, and use the correct domain
        headers = dict(self.custom_headers)
        
        # Ensure we have the Authorization header
        if self.jwt_token and 'Authorization' not in headers:
            headers['Authorization'] = f'Bearer {self.jwt_token}'
        
        # Use the SAME domain as the captured request (CRITICAL!)
        url = f"https://mnovel-h5-influencer.moonpage.top/book-api/content/getContentChapterBookList?contentId={content_id}&pId={p_id}&pageIndex=1&pageSize=1500"
        
        print(f"[+] Calling API: {url}")
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers) as resp:
                text = await resp.text()
                print(f"[+] Response status: {resp.status}")
                print(f"[+] Response preview: {text[:500]}")
                if resp.status == 200:
                    return json.loads(text)
                else:
                    print(f"[!] Error: {text}")
                    return None

    async def fetch_chapter_content(self, cdn_url):
        """Fetch chapter content dari CDN"""
        import aiohttp
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36',
            'Accept': 'text/plain,*/*',
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.get(cdn_url, headers=headers) as resp:
                if resp.status == 200:
                    return await resp.text()
                return None

    async def scrape_novel(self, content_id, p_id):
        """Full scraping pipeline"""
        # 1. Navigate to reader
        await self.navigate_to_reader(content_id, p_id)
        
        # 2. Inject script to extract auth
        await self.inject_extraction_script()
        
        # 3. Capture JWT from network requests
        await self.capture_jwt_from_network()
        
        # 4. Call chapter list API
        api_result = await self.call_chapter_list_api(content_id, p_id)
        if not api_result or api_result.get('code') != 0:
            print("[!] API call failed")
            return None
        
        chapters = api_result['data']['records']
        print(f"[+] Found {len(chapters)} chapters")
        
        # 5. Fetch each chapter
        results = []
        for ch in chapters:
            ch_num = ch['sequenceNo']
            ch_name = ch['chapterName']
            is_free = ch['lockStatus'] == 1
            price = ch['chapterPrice']
            
            # Use free file URL for preview
            cdn_url = ch.get('bookChapterFreeFileUrl') or ch.get('bookChapterFileUrl')
            
            if cdn_url:
                content = await self.fetch_chapter_content(cdn_url)
                results.append({
                    'chapterNumber': ch_num,
                    'chapterName': ch_name,
                    'chapterId': ch['id'],
                    'isFree': is_free,
                    'price': price,
                    'cdnUrl': cdn_url,
                    'contentLength': len(content) if content else 0,
                    'content': content[:500] if content else None,
                    'fullContent': content
                })
                status = "FREE" if is_free else f"PAID (${price})"
                print(f"  Chapter {ch_num}: {ch_name} - {status} - {len(content) if content else 0} chars")
            else:
                print(f"  Chapter {ch_num}: {ch_name} - NO CDN URL")
        
        return {
            'contentId': content_id,
            'pId': p_id,
            'totalChapters': len(chapters),
            'chapters': results
        }

    async def close(self):
        """Cleanup"""
        if self.cdp_session:
            await self.cdp_session.detach()
        if self.context:
            await self.context.close()
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()
        print("[+] Cleanup complete")