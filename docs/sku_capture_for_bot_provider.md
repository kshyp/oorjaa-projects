# Capturing SKU Data: Bot Provider ↔ Oorjaa Sales Team

> **Context:** You are the bot provider. Oorjaa is your customer. Oorjaa's sales team closes deals. You need SKU data from their side.

---

## The Problem

SKU data lives in **Oorjaa's invoicing system**, not your bot. You don't have access to their books. But you need it to make your dataset killer.

**Options ranked by effort vs. value:**

---

## Option 1: Oorjaa Sales Team Enters SKUs in Pipedrive (Recommended)

**How it works:**
Add a **Products** multi-select custom field to Pipedrive Leads. Oorjaa's sales team (Gaurav) ticks the boxes when a deal closes.

**Example Pipedrive field:**
```
Products Sold:
☑ Hanging Pendants
☑ Wall Lights
☐ Floor Lamps
☑ Custom Commission
☐ Installation Services
```

**Pros:**
- Zero integration work
- Gaurav is already in Pipedrive every day
- You auto-sync it back to your PostgreSQL

**Cons:**
- Depends on Gaurav remembering to fill it
- Won't capture exact quantities or custom SKUs

**How to ask Oorjaa:**
> "We want to improve the bot's recommendations. Can your team tick which product categories were sold when a deal closes? Takes 5 seconds. We'll use it to train the bot to suggest better products upfront."

**Effort for you:** 10 minutes to create the field  
**Effort for Oorjaa:** 5 seconds per closed deal  
**Data quality:** Medium (good enough for recommendation training)

---

## Option 2: Shared Google Sheet (Simplest for Oorjaa)

**How it works:**
Create a Google Sheet with these columns:

| Date | Customer Name | Phone | Products Sold | Revenue | Invoice # | Bot Lead? |
|------|--------------|-------|--------------|---------|-----------|-----------|
| 2026-06-15 | Raghul Krishna | 916374748730 | 6× Yazu, 4× Burma Burma | ₹4,20,000 | INV-2847 | Yes |
| 2026-06-16 | K R Resorts | 919000157004 | 12× Outdoor Pendants | ₹18,50,000 | INV-2849 | Yes |

Oorjaa's admin fills this weekly. You import it.

**Pros:**
- Zero Pipedrive changes
- Captures exact quantities and invoice numbers
- Oorjaa probably already uses Sheets for something

**Cons:**
- Manual data entry (weekly lag)
- No auto-sync
- Risk of typos, duplicates

**How to ask Oorjaa:**
> "Can you share a weekly export of closed deals? Just customer name, products, and invoice value. Helps us train the bot to recommend better products."

**Effort for you:** 1 hour to build import script  
**Effort for Oorjaa:** 15 minutes/week  
**Data quality:** High (exact SKUs and quantities)

---

## Option 3: Invoice System Integration (Best Data, Highest Effort)

**How it works:**
Integrate with Oorjaa's invoicing tool (Tally, Zoho Books, QuickBooks, Razorpay, whatever they use).

**What you get automatically:**
- Exact SKUs with quantities
- Final invoice amounts
- Tax breakdowns
- Payment dates
- Customer GST numbers

**Pros:**
- 100% accurate, zero manual entry
- Real-time or near real-time
- Rich data for model training

**Cons:**
- Oorjaa may not want to share financial system access
- Integration work: 2–5 days
- May need API keys from their accounting software

**How to ask Oorjaa:**
> "To make the bot smarter, we'd love to connect to your invoicing system. We only need product names and deal values — no sensitive financial data. This lets us train the bot to recommend products that actually convert."

**Effort for you:** 2–5 days engineering  
**Effort for Oorjaa:** 30 minutes to share API key or export  
**Data quality:** Very High

**Practical approach:** Start with a monthly CSV export from their invoicing tool. Build the API integration later if the data proves valuable.

---

## Option 4: SKU Lookup in Your Bot Dashboard (Middle Ground)

**How it works:**
Build a simple admin page where Gaurav logs in, sees all bot-generated leads, and fills in outcome + products sold.

**What Gaurav sees:**
```
Bot Lead: Raghul Krishna (916374748730)
Bot Summary: Restaurant, 10 hanging pendants, Kolkata
-------------------------------------------
Outcome: [Won ▼] [Lost ▼] [Ghost ▼]
Revenue: [___________] INR
Products: [☑] Hanging Pendants  [☐] Wall Lights  [☑] Custom Finish
Notes: [________________________]
[Save]
```

**Pros:**
- Purpose-built for your use case
- Can auto-populate bot context (so Gaurav sees what the bot already knows)
- You control the data completely

**Cons:**
- Gauraj has to visit yet another tool
- You have to build it

**Effort for you:** 1–2 days to build a simple form  
**Effort for Oorjaa:** 1 minute per lead  
**Data quality:** High

---

## Recommendation: Hybrid Approach

### Phase 1 (This Week): Pipedrive Multi-Select
- Add "Products" multi-select to Pipedrive Leads
- Ask Gaurav to tick boxes for closed deals
- Auto-sync back to your DB

### Phase 2 (Next Month): Monthly Invoice Export
- Ask Oorjaa for a monthly CSV of invoices
- Match by phone number or name
- Enrich your DB with exact SKUs and quantities

### Phase 3 (If Valuable): API Integration
- If the data is driving real bot improvements, invest in invoicing system integration

---

## What to Tell Oorjaa

**The pitch:**
> "We're building Version 2 of the bot. To make it recommend the right products upfront, we need to know which products actually sell. We're not asking for financial data — just which product categories closed. This makes the bot smarter, which means better leads for your team."

**What's in it for Oorjaa:**
- Bot recommends products that actually convert
- Fewer irrelevant leads
- Higher close rates
- They look good to their investors/customers

**What's in it for you:**
- SKU-level training data
- Recommendation engine
- Proof that your bot drives real revenue

---

## Summary

| Option | Effort (You) | Effort (Oorjaa) | Data Quality | Best For |
|--------|-------------|-----------------|--------------|----------|
| Pipedrive multi-select | 10 min | 5 sec/deal | Medium | Starting now |
| Shared Google Sheet | 1 hour | 15 min/week | High | Exact quantities |
| Invoice system API | 2–5 days | 30 min setup | Very High | Long-term |
| Custom dashboard form | 1–2 days | 1 min/deal | High | Full control |

**Start with Pipedrive multi-select.** It's the path of least resistance. If Gaurav does it for 30 days, you'll have enough data to prove value. Then upgrade to invoice integration.
