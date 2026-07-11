# Oorjaa WhatsApp Concierge — Product Insights from Conversation Analysis

> **Status:** Research complete — no code changes requested  
> **Date:** June 2026  
> **Scope:** 126+ conversations, 218+ inbound messages, full PostgreSQL database

---

## Executive Summary

Analyzed **126+ conversations** (per live dashboard; snapshot showed 88–94 at time of query) with 218+ inbound messages across the full PostgreSQL database. The database is actively growing in real-time as new WhatsApp leads come in. Key findings align with the team's observations and reveal additional friction points in the current bot flow.

---

## 1. Language Barrier Is Real

**Evidence:**
- "pls share me your e brochure" (Dr. Judy)
- "Right Sirji 👍" / "Kindly Share Ur Business Card" (Aajay/Gayatri)
- "Were you are located in Bangalore" (RK)
- Many users use Hinglish, abbreviated English, or very short fragments

**Impact:** The bot's elaborate, poetic English responses ("materially honest," "sculptural horizontal pendant here needs to have presence without competing with the warmth of the room") create a mismatch. Users who say "pls share catalog" get a 2-paragraph response about design philosophy.

**Recommendation:** Support Hinglish/Hindi responses. Even basic keyword matching in Hindi ("ghar," "dukan," "rate," "photo bhejo") would improve comprehension. The LLM could be prompted to respond in simpler English or code-mixed Hinglish when detected.

---

## 2. The "Interrogation" Problem

**Evidence:**
- **66% of users send only 1 inbound message** and never return
- **73% send 2 or fewer messages**
- The bot asks sequential questions: space → city → timeline → aesthetic → budget
- Users who say "Home, Kolkata" then get asked "What's your timeline?" — they haven't even seen a product yet

**Example — Nikita Tahilyani:**
> User: "Please share your catalog, have requirement for commercial project"
> Bot: "To make sure we share the most relevant catalog, could you tell me which city?"
> User: "Nagpur"
> Bot: "Lovely. Are you opening soon or still planning?"
> User: "Opening in 45 days"
> Bot: "What kind of commercial space — restaurant, office, retail?"
> User: "Office, 2000 sq ft"
> Bot: "What's the aesthetic direction?"

She asked for a catalog on turn 2. The bot made her answer 4 questions before sending one.

**Recommendation:** Flip the flow. If a user asks for a catalog or images upfront, send it immediately with a brief contextual note. Ask ONE follow-up question max. Don't gate value behind a questionnaire.

---

## 3. Users Want to Lead, Not Be Guided

**Evidence:**
- Top inbound phrase: "get more info" (80+ occurrences)
- Users often state their full need in one message: "Im looking for hanging lights like this for my new restaurant firm. Requirement 10 lights. Available?!" (Raghul)
- The bot ignores this richness and restarts with "what kind of space?"

**Impact:** Users feel unheard. They give context; the bot asks for the same context again because it's following its template, not parsing what was already said.

**Recommendation:** Make the first bot response an **acknowledgment + value delivery**, not a question. Example:
> "Restaurant, 10 hanging lights — got it. Here are 3 references from our hospitality work. Which city is this in, so I can point you to the most relevant pieces?"

Send images/catalog FIRST when intent is clear. Ask clarifying questions SECOND.

---

## 4. Business Card Requests Are Frequent

**Evidence:**
- Aajay/Gayatri (Vaaki Export Import): "Kindly Share Ur Business Card" — asked twice
- RK (market aggregator): "Will share my business card" — and implicitly wants one back

**Impact:** The bot deflects: "Our Design Concierge will reach out to you directly." This feels evasive. Business users expect immediate contactability.

**Recommendation:** Send a vCard or contact image automatically when:
- User says "business card," "contact," "your number," "call me"
- Or when a commercial lead is detected (architect, hotel, bulk)

Include: studio phone, email, address, and a contact person name.

---

## 5. Images Sent by Users Are Completely Ignored

**Evidence:**
- 20+ "(media)" inbound messages across conversations
- Bot responds with "(media)" logged as text, no processing
- Sana Khatri sent an image of her space; bot responded about "wood tones and terracotta ceiling" — but only because she had already DESCRIBED them in text earlier
- Raghul sent a reference image of hanging lights; bot ignored it and asked "what kind of space?"

**Impact:** Users expect visual communication on WhatsApp. When they send a room photo or Pinterest screenshot and the bot acts like it saw nothing, trust breaks.

**Recommendation:**
- **Short term:** Download the image via Meta's media API, store it, and include a note in the LLM context: "User sent an image (not yet analyzed)."
- **Medium term:** Use Claude's vision capability to describe the image and extract intent: "This looks like a modern dining area with warm wood ceilings. User is probably looking for..."
- **Immediate fix:** If user sends an image with no text, don't respond with a generic "what space?" — say: "Thanks for sharing this. Could you tell me a bit more about what you're looking for so I can point you to the right references?"

---

## 6. Catalog-First Users Dominate

**Evidence:**
- 11 catalog/brochure requests in intent analysis
- 5 "send me" / "share" requests
- Only 5 pricing questions (surprisingly low)
- Only 1 visit request

**Insight:** Users don't want to talk to a bot. They want to browse silently and THEN decide if they want to talk to a human. The current bot treats catalogs as a reward for completing the questionnaire.

**Recommendation:** Make catalog-sharing the DEFAULT first response, not the 4th-turn reward. If someone says "info," send 2 relevant catalogs + 1 image immediately. Then ask: "What kind of space is this for?"

---

## 7. The "Hello! Can I get more info?" Problem

**Evidence:**
- 84 out of 88 first messages are greetings
- 58 conversations have only 1 inbound message total
- The bot responds with a 2-paragraph introduction + a question

**Hypothesis:** The Instagram CTA says "DM for more info." Users expect an info dump. They get a conversation. They ghost.

**Recommendation:** A/B test a "fast lane" for "get more info" openers:
> "Here's our latest catalog + a few project references. What kind of space are you working on?"

Attach 1 catalog PDF + 1 image immediately. Reduce text response to 1 sentence.

---

## 8. Hard Handoff Gates Are Too Aggressive

**Evidence:**
- Sohini Saha (home, Kolkata, "mid way execution") → `proposal_requested` / Hot on turn 3
- Vinash (outdoor, proposal_requested) → Hot despite minimal engagement
- Many `human_handoff` leads have only 5-6 inbound messages with shallow context

**Impact:** The sales team gets 80 Pipedrive leads, many of which are barely warmed up. Label inflation (too many "Hot" leads) makes prioritization meaningless.

**Recommendation:**
- Raise the bar for "Hot." Require: explicit pricing ask OR visit ask OR 8+ messages with commercial signals
- "Mid-way execution" should not auto-escalate a residential lead to `proposal_requested`
- Consider a "warm handoff" stage where the bot says "Someone will reach out" but stays available for follow-up

---

## 9. Instagram Ad ↔ Bot Mismatch

**Evidence:**
- 5 users mention Instagram as source
- All 5 open with "Hello! Can I get more info?"
- None of them get past 2-3 messages

**Insight:** The ad creative promises instant information. The bot delivers a slow conversation. This is a product-market fit gap between the ad CTA and the bot UX.

**Recommendation:** Align the bot's first response with the ad promise. If the ad shows a specific product image, the bot should reference that product in turn 1.

---

## 10. Missing: Location-Aware Responses

**Evidence:**
- Users from Kerala, Nagpur, Chandrapur, Punjab, Udaipur, Goa, Pune
- Bot always says "based in Bangalore" regardless of user's location
- No localization of references (e.g., "we've done work in Kerala" for Dr. Judy)

**Recommendation:** When location is detected, mention relevant regional projects if available. For Kerala: "We've done coastal hospitality work in similar climates." This builds relevance.

---

## Summary: Priority Ranking

| Priority | Insight | Effort | Impact |
|----------|---------|--------|--------|
| P0 | Send catalog/image on turn 1 for "get more info" | Low | Very High |
| P0 | Stop interrogating — let users state need first | Low | Very High |
| P1 | Image intent analysis (vision model) | Medium | High |
| P1 | Business card / vCard auto-send | Low | High |
| P1 | Hinglish/Hindi language support | Medium | High |
| P2 | Fix hard handoff gates (reduce false Hot labels) | Low | Medium |
| P2 | Location-aware responses | Low | Medium |
| P2 | Instagram ad-to-bot alignment | Medium | Medium |
