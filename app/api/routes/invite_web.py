"""
Web-facing invite endpoints — no /v1 prefix, served directly.

GET  /invite/{token}        → smart-redirect HTML page
                              • mobile with app installed → opens app via universal link
                              • mobile without app       → shows download buttons
                              • desktop                  → explains FolkFund, links to stores
GET  /invite/{token}/qr.png → QR code PNG (teal on white)

GET  /.well-known/apple-app-site-association  → iOS Universal Links config
GET  /.well-known/assetlinks.json             → Android App Links config
"""
import io
import json
import logging

import qrcode
import qrcode.image.svg  # noqa – keeps import path clean
from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse, Response

from app.core.config import settings

logger = logging.getLogger(__name__)

router = APIRouter()

# ── helpers ───────────────────────────────────────────────────────────────────

def _invite_url(token: str) -> str:
    """The canonical URL encoded in every QR code."""
    return f"{settings.INVITE_BASE_URL}/invite/{token}"


def _custom_scheme(token: str) -> str:
    """Custom URL scheme — opens the app directly when installed."""
    return f"folkfund://invite/{token}"


# ── QR code PNG ───────────────────────────────────────────────────────────────

@router.get(
    "/invite/{token}/qr.png",
    response_class=Response,
    summary="QR code PNG for invite link",
    tags=["Invite"],
    include_in_schema=False,
)
async def invite_qr_png(token: str) -> Response:
    """
    Returns a PNG QR code that encodes the invite deep-link URL.
    The mobile app can display this directly or let the user download it.
    """
    url = _invite_url(token)
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=12,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)

    # Teal fill on white background — matches FolkFund brand
    img = qr.make_image(fill_color="#0D9488", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)

    return Response(
        content=buf.getvalue(),
        media_type="image/png",
        headers={
            "Cache-Control": "public, max-age=86400",  # 24h — token doesn't change
            "Content-Disposition": f'inline; filename="folkfund-invite.png"',
        },
    )


# ── Smart-redirect HTML ───────────────────────────────────────────────────────

@router.get(
    "/invite/{token}",
    response_class=HTMLResponse,
    summary="Smart redirect — opens app or shows download page",
    tags=["Invite"],
    include_in_schema=False,
)
async def invite_redirect(token: str) -> HTMLResponse:
    """
    Behaviour:
    1. Immediately tries to open the app via custom URL scheme (folkfund://invite/{token}).
    2. After 2 s — if the app didn't open — shows download buttons for App Store / Play Store.
    3. On desktop — goes straight to folkfund.pl.
    """
    invite_url = _invite_url(token)
    app_scheme = _custom_scheme(token)
    fallback_url = "https://folkfund.pl"
    ios_store = "https://apps.apple.com/app/folkfund/id0000000000"   # update with real ID
    android_store = "https://play.google.com/store/apps/details?id=pl.folkfund.app"

    html = f"""<!DOCTYPE html>
<html lang="pl">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>FolkFund — Zaproszenie do umowy</title>
  <meta name="description" content="Ktoś zaprasza Cię do podpisania umowy pożyczki w aplikacji FolkFund.">
  <!-- Open Graph -->
  <meta property="og:title" content="Zaproszenie do umowy — FolkFund">
  <meta property="og:description" content="Formalna pożyczka między znajomymi. Umowa, harmonogram, przypomnienia.">
  <meta property="og:url" content="{invite_url}">
  <!-- iOS Universal Links hint -->
  <meta name="apple-itunes-app" content="app-id=0000000000">
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      min-height: 100vh;
      background: #0D1B2A;
      color: #fff;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      padding: 24px;
    }}
    .logo {{
      display: flex; align-items: center; gap: 12px; margin-bottom: 40px;
    }}
    .logo-icon {{
      width: 48px; height: 48px; background: #0D9488; border-radius: 14px;
      display: flex; align-items: center; justify-content: center;
      font-size: 24px; font-weight: 900; color: white;
    }}
    .logo-name {{
      font-size: 26px; font-weight: 800; color: #fff;
    }}
    .card {{
      background: #142132;
      border: 1px solid #1E3448;
      border-radius: 24px;
      padding: 36px 32px;
      max-width: 400px;
      width: 100%;
      text-align: center;
      box-shadow: 0 24px 64px rgba(0,0,0,0.5);
    }}
    .icon {{ font-size: 48px; margin-bottom: 16px; }}
    h1 {{ font-size: 22px; font-weight: 800; margin-bottom: 10px; color: #fff; }}
    p {{ font-size: 15px; color: #94A3B8; line-height: 1.6; margin-bottom: 28px; }}
    .btn {{
      display: block; width: 100%;
      padding: 14px 20px;
      border-radius: 12px;
      font-size: 15px; font-weight: 700;
      text-decoration: none;
      margin-bottom: 12px;
      transition: all 0.2s;
    }}
    .btn-primary {{
      background: #0D9488; color: #fff;
      border: none;
    }}
    .btn-primary:hover {{ background: #14B8A6; transform: translateY(-1px); }}
    .btn-store {{
      background: #1B2A3B; color: #fff;
      border: 1px solid #1E3448;
      display: flex; align-items: center; justify-content: center; gap: 10px;
    }}
    .btn-store:hover {{ background: #243447; }}
    .btn-store svg {{ width: 20px; height: 20px; flex-shrink: 0; }}
    .divider {{
      border: none; border-top: 1px solid #1E3448; margin: 20px 0;
    }}
    .hint {{ font-size: 13px; color: #475569; }}
    #opening {{ display: block; }}
    #download {{ display: none; }}
  </style>
</head>
<body>
  <div class="logo">
    <div class="logo-icon">F</div>
    <span class="logo-name">FolkFund</span>
  </div>

  <div class="card">
    <!-- State 1: trying to open app -->
    <div id="opening">
      <div class="icon">📄</div>
      <h1>Zaproszenie do umowy</h1>
      <p>Otwieramy FolkFund&nbsp;na Twoim urządzeniu…</p>
      <div style="display:flex;justify-content:center;margin-bottom:24px;">
        <div style="
          width:40px;height:40px;border:3px solid #1E3448;
          border-top-color:#0D9488;border-radius:50%;
          animation:spin 0.9s linear infinite;">
        </div>
      </div>
      <p class="hint">Jeśli aplikacja nie otworzy się automatycznie, pobierz ją poniżej.</p>
    </div>

    <!-- State 2: app not installed -->
    <div id="download">
      <div class="icon">📲</div>
      <h1>Pobierz FolkFund</h1>
      <p>Zainstaluj aplikację, aby przejrzeć i podpisać umowę pożyczki.</p>

      <a href="{ios_store}" class="btn btn-store">
        <!-- Apple icon -->
        <svg viewBox="0 0 24 24" fill="currentColor">
          <path d="M18.71 19.5c-.83 1.24-1.71 2.45-3.05 2.47-1.34.03-1.77-.79-3.29-.79-1.53 0-2 .77-3.27.82-1.31.05-2.3-1.32-3.14-2.53C4.25 17 2.94 12.45 4.7 9.39c.87-1.52 2.43-2.48 4.12-2.51 1.28-.02 2.5.87 3.29.87.78 0 2.26-1.07 3.8-.91.65.03 2.47.26 3.64 1.98-.09.06-2.17 1.28-2.15 3.81.03 3.02 2.65 4.03 2.68 4.04-.03.07-.42 1.44-1.38 2.83M13 3.5c.73-.83 1.94-1.46 2.94-1.5.13 1.17-.34 2.35-1.04 3.19-.69.85-1.83 1.51-2.95 1.42-.15-1.15.41-2.35 1.05-3.11z"/>
        </svg>
        App Store (iOS)
      </a>

      <a href="{android_store}" class="btn btn-store">
        <!-- Play Store icon -->
        <svg viewBox="0 0 24 24" fill="currentColor">
          <path d="M3.18 23.76a2 2 0 0 0 2.07-.22l11.39-6.57-2.67-2.67-10.79 9.46zM20.54 10.27L17.07 8.3 14.1 11.27l3.03 3.03 3.44-1.99a1.88 1.88 0 0 0-.03-3.04zM1.94.45A1.87 1.87 0 0 0 1.5 1.68v20.64a1.87 1.87 0 0 0 .44 1.23l.07.06 11.56-11.56v-.27L2.01.38l-.07.07zM14.61 7.76L3.25.22A2 2 0 0 0 1.18.44l10.79 9.46 2.64-2.14z"/>
        </svg>
        Google Play (Android)
      </a>

      <hr class="divider">
      <a href="{fallback_url}" class="btn" style="color:#94A3B8;font-size:14px;font-weight:600;">
        Dowiedz się więcej o FolkFund →
      </a>
    </div>
  </div>

  <script>
    var token = {json.dumps(token)};
    var appScheme = {json.dumps(app_scheme)};
    var isMobile = /iPhone|iPad|iPod|Android/i.test(navigator.userAgent);

    if (!isMobile) {{
      // Desktop: go straight to landing page
      window.location.href = {json.dumps(fallback_url)};
    }} else {{
      // Mobile: try to open app via custom scheme
      var start = Date.now();
      window.location.href = appScheme;

      // After 2.5s, if still here → app not installed → show download buttons
      setTimeout(function() {{
        if (Date.now() - start < 4000) {{
          document.getElementById('opening').style.display = 'none';
          document.getElementById('download').style.display = 'block';
        }}
      }}, 2500);
    }}
  </script>
  <style>
    @keyframes spin {{
      from {{ transform: rotate(0deg); }}
      to {{ transform: rotate(360deg); }}
    }}
  </style>
</body>
</html>"""

    return HTMLResponse(content=html, status_code=200)


# ── Universal Links / App Links well-known endpoints ─────────────────────────

@router.get(
    "/.well-known/apple-app-site-association",
    include_in_schema=False,
)
async def apple_app_site_association() -> Response:
    """
    iOS Universal Links — tells iOS which paths this app can handle.
    Must be served at the INVITE_BASE_URL domain (folkfund.pl in production).
    """
    aasa = {
        "applinks": {
            "details": [
                {
                    "appIDs": [f"{settings.IOS_TEAM_ID}.{settings.IOS_BUNDLE_ID}"],
                    "components": [
                        {"/" : "/invite/*", "comment": "Invite links"},
                    ],
                }
            ]
        }
    }
    return Response(
        content=json.dumps(aasa),
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.get(
    "/.well-known/assetlinks.json",
    include_in_schema=False,
)
async def android_asset_links() -> Response:
    """
    Android App Links — tells Android which app can handle URLs from this domain.
    The sha256_cert_fingerprints must be set to your actual signing certificate.
    Get it with: keytool -list -v -keystore your.keystore
    """
    links = [
        {
            "relation": ["delegate_permission/common.handle_all_urls"],
            "target": {
                "namespace": "android_app",
                "package_name": settings.ANDROID_PACKAGE,
                "sha256_cert_fingerprints": [
                    # TODO: replace with real SHA-256 from your Android signing cert
                    "00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00"
                ],
            },
        }
    ]
    return Response(
        content=json.dumps(links),
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=3600"},
    )
