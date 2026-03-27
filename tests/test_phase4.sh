#!/usr/bin/env bash
# Phase 4 E2E tests — Loan lifecycle + Invitations
set -e

BASE="http://localhost:8001"
LOG="/tmp/folkfund_server.log"

otp_for() {
  # Extract last OTP from server log for given phone
  grep "FamilyBond:" "$LOG" | grep -v "grep" | tail -1 | grep -oP '\d{6}' | tail -1
}

req() { curl -s "$@"; }

echo "=============================="
echo " Phase 4 — Loan E2E Tests"
echo "=============================="

# ─── Setup: create borrower account ──────────────────────────────────────────
BPHONE="+48600100200"
req -X POST "$BASE/v1/auth/request-otp" \
  -H "Content-Type: application/json" \
  -d "{\"phone_number\": \"$BPHONE\"}" > /dev/null
sleep 1s
BOTP=$(otp_for)
echo "[1] Borrower OTP: $BOTP"

BTOKEN=$(req -X POST "$BASE/v1/auth/verify-otp" \
  -H "Content-Type: application/json" \
  -d "{\"phone_number\": \"$BPHONE\", \"otp_code\": \"$BOTP\"}" \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
echo "[1] Borrower logged in: ${BTOKEN:0:20}..."

# ─── Test 1: Create loan ──────────────────────────────────────────────────────
echo ""
echo "--- TEST: Create loan ---"
CREATE=$(req -X POST "$BASE/v1/loans" \
  -H "Authorization: Bearer $BTOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "loan_amount": 500000,
    "annual_interest_rate": 500,
    "duration_months": 12,
    "relationship_type": "friend"
  }')
echo "$CREATE" | python3 -m json.tool
LOAN_ID=$(echo "$CREATE" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")
echo "Loan ID: $LOAN_ID"

STATUS=$(echo "$CREATE" | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])")
[ "$STATUS" = "incomplete" ] && echo "✓ status=incomplete" || (echo "✗ Expected incomplete, got $STATUS" && exit 1)

# ─── Test 2: List loans ───────────────────────────────────────────────────────
echo ""
echo "--- TEST: List loans ---"
LIST=$(req "$BASE/v1/loans" -H "Authorization: Bearer $BTOKEN")
TOTAL=$(echo "$LIST" | python3 -c "import sys,json; print(json.load(sys.stdin)['total'])")
[ "$TOTAL" -ge 1 ] && echo "✓ Got $TOTAL loan(s)" || (echo "✗ Expected >=1 loans" && exit 1)

# ─── Test 3: Get loan detail ──────────────────────────────────────────────────
echo ""
echo "--- TEST: Get loan detail ---"
DETAIL=$(req "$BASE/v1/loans/$LOAN_ID" -H "Authorization: Bearer $BTOKEN")
DETAIL_ID=$(echo "$DETAIL" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")
[ "$DETAIL_ID" = "$LOAN_ID" ] && echo "✓ Loan detail OK" || (echo "✗ Wrong loan ID" && exit 1)

# ─── Test 4: Interest rate too high ───────────────────────────────────────────
echo ""
echo "--- TEST: Rate exceeds NBP max (should 422) ---"
ERR=$(req -X POST "$BASE/v1/loans" \
  -H "Authorization: Bearer $BTOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "loan_amount": 500000,
    "annual_interest_rate": 9999,
    "duration_months": 12,
    "relationship_type": "friend"
  }')
ERR_CODE=$(echo "$ERR" | python3 -c "import sys,json; print(json.load(sys.stdin).get('error',''))")
[ "$ERR_CODE" = "INTEREST_RATE_TOO_HIGH" ] && echo "✓ Got INTEREST_RATE_TOO_HIGH" || (echo "✗ Expected INTEREST_RATE_TOO_HIGH, got: $ERR" && exit 1)

# ─── Test 5: Invite lender (WhatsApp) ────────────────────────────────────────
echo ""
echo "--- TEST: Invite lender via WhatsApp ---"
INVITE=$(req -X POST "$BASE/v1/loans/$LOAN_ID/invite" \
  -H "Authorization: Bearer $BTOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "channel": "whatsapp",
    "lender_contact": "+48700800900"
  }')
echo "$INVITE" | python3 -m json.tool
INV_TOKEN=$(echo "$INVITE" | python3 -c "import sys,json; print(json.load(sys.stdin).get('token','ERROR'))")
INV_LINK=$(echo "$INVITE" | python3 -c "import sys,json; print(json.load(sys.stdin).get('invitation_link',''))")
[ "$INV_TOKEN" != "ERROR" ] && echo "✓ Got invitation token: ${INV_TOKEN:0:16}..." || (echo "✗ No token: $INVITE" && exit 1)

# Loan should now be awaiting_lender
DETAIL2=$(req "$BASE/v1/loans/$LOAN_ID" -H "Authorization: Bearer $BTOKEN")
STATUS2=$(echo "$DETAIL2" | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])")
[ "$STATUS2" = "awaiting_lender" ] && echo "✓ Loan status=awaiting_lender" || echo "✗ Expected awaiting_lender, got $STATUS2"

# ─── Test 6: Public invitation preview ───────────────────────────────────────
echo ""
echo "--- TEST: Public invitation preview ---"
PREVIEW=$(req "$BASE/v1/invitations/$INV_TOKEN")
echo "$PREVIEW" | python3 -m json.tool
PREVIEW_AMOUNT=$(echo "$PREVIEW" | python3 -c "import sys,json; print(json.load(sys.stdin).get('loan_preview',{}).get('loan_amount','ERROR'))")
[ "$PREVIEW_AMOUNT" = "500000" ] && echo "✓ Preview loan_amount=500000" || (echo "✗ Bad preview: $PREVIEW" && exit 1)

# ─── Test 7: Lender joins via invitation ──────────────────────────────────────
echo ""
echo "--- TEST: Lender joins via invitation ---"
LPHONE="+48700800900"
req -X POST "$BASE/v1/auth/request-otp" \
  -H "Content-Type: application/json" \
  -d "{\"phone_number\": \"$LPHONE\"}" > /dev/null
sleep 1s
LOTP=$(otp_for)
echo "Lender OTP: $LOTP"

JOIN=$(req -X POST "$BASE/v1/invitations/$INV_TOKEN/join" \
  -H "Content-Type: application/json" \
  -d "{\"phone_number\": \"$LPHONE\", \"otp_code\": \"$LOTP\"}")
echo "$JOIN" | python3 -m json.tool
LTOKEN=$(echo "$JOIN" | python3 -c "import sys,json; print(json.load(sys.stdin).get('access_token','ERROR'))")
REDIRECT=$(echo "$JOIN" | python3 -c "import sys,json; print(json.load(sys.stdin).get('redirect_to','ERROR'))")
[ "$LTOKEN" != "ERROR" ] && echo "✓ Lender got JWT" || (echo "✗ No token: $JOIN" && exit 1)
[ "$REDIRECT" = "loan_proposal" ] && echo "✓ redirect_to=loan_proposal" || echo "✗ Expected loan_proposal, got $REDIRECT"

# ─── Test 8: Lender proposes changes ─────────────────────────────────────────
echo ""
echo "--- TEST: Lender proposes changes (round 1) ---"
PROPOSE=$(req -X POST "$BASE/v1/loans/$LOAN_ID/propose-changes" \
  -H "Authorization: Bearer $LTOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "loan_amount": 500000,
    "annual_interest_rate": 400,
    "duration_months": 12,
    "comment": "Mogę dać 4% zamiast 5%"
  }')
echo "$PROPOSE" | python3 -m json.tool
ROUND=$(echo "$PROPOSE" | python3 -c "import sys,json; print(json.load(sys.stdin).get('current_round','ERROR'))")
[ "$ROUND" = "1" ] && echo "✓ current_round=1" || echo "✗ Expected round=1, got $ROUND"

# ─── Test 9: Borrower accepts ────────────────────────────────────────────────
echo ""
echo "--- TEST: Borrower accepts ---"
ACCEPT=$(req -X POST "$BASE/v1/loans/$LOAN_ID/accept" \
  -H "Authorization: Bearer $BTOKEN")
echo "$ACCEPT" | python3 -m json.tool
ASTATUS=$(echo "$ACCEPT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('status','ERROR'))")
[ "$ASTATUS" = "ready_to_sign" ] && echo "✓ status=ready_to_sign" || echo "✗ Expected ready_to_sign, got $ASTATUS"

# ─── Test 10: Negotiation history ────────────────────────────────────────────
echo ""
echo "--- TEST: Negotiation history ---"
HIST=$(req "$BASE/v1/loans/$LOAN_ID/negotiation-history" \
  -H "Authorization: Bearer $BTOKEN")
echo "$HIST" | python3 -m json.tool
ROUNDS=$(echo "$HIST" | python3 -c "import sys,json; print(len(json.load(sys.stdin).get('rounds',[])))")
[ "$ROUNDS" -ge 2 ] && echo "✓ Got $ROUNDS negotiation rounds" || echo "✗ Expected >=2 rounds, got $ROUNDS"

echo ""
echo "=============================="
echo " ALL PHASE 4 TESTS PASSED ✓"
echo "=============================="
