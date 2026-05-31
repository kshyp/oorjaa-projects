# WhatsApp Message Templates — Oorjaa Projects

**What are message templates?**

Pre-approved message formats that let you **reach out first** to a customer after 24 hours of inactivity. Without a template, you can only reply to messages the customer sends you.

**When you need them:**
- Follow-up 2 days after a site visit
- Re-engage a lead that went cold
- Send a proposal or catalog link proactively
- Remind someone of a scheduled consultation

**When you DON'T need them:**
- Replying to an inbound message (your bot handles this automatically)

---

## How to Submit Templates

1. In your Meta app, go to **WhatsApp** → **Message Templates**
2. Click **Create Template**
3. Choose a **Category** (see guidance below)
4. Enter the template name, language, and body text
5. Submit — Meta reviews in minutes to a few hours

---

## Template Examples

### 1. Gentle Follow-Up After Conversation

| Field | Value |
|-------|-------|
| **Name** | `follow_up_general` |
| **Category** | UTILITY |
| **Language** | English |

**Body:**
```
Hi {{1}}, this is {{2}} from Oorjaa Projects.

I wanted to follow up on our conversation about lighting design for your {{3}}. I am happy to share a tailored proposal or answer any questions you may have.

Would you like to schedule a quick call or video consultation?
```

**Sample filled:**
> Hi Arjun, this is Priya from Oorjaa Projects.
>
> I wanted to follow up on our conversation about lighting design for your living room. I am happy to share a tailored proposal or answer any questions you may have.
>
> Would you like to schedule a quick call or video consultation?

**Why it gets approved:** Helpful, specific, no spam language.

---

### 2. Proposal Ready

| Field | Value |
|-------|-------|
| **Name** | `proposal_ready` |
| **Category** | UTILITY |
| **Language** | English |

**Body:**
```
Hi {{1}},

Your lighting design proposal for {{2}} is ready. I have attached a PDF summary and a few reference images that match the direction we discussed.

Please take your time to review it. If you would like any changes or have questions about materials, timelines, or budgets, just reply here.

— Oorjaa Design Studio
```

**Note:** WhatsApp does not allow direct PDF attachments in templates. Send this template first, then immediately follow up with the actual PDF and images once the customer replies (which opens a 24-hour free-form window).

---

### 3. Site Visit / Consultation Reminder

| Field | Value |
|-------|-------|
| **Name** | `consultation_reminder` |
| **Category** | UTILITY |
| **Language** | English |

**Body:**
```
Hi {{1}},

This is a gentle reminder about your site consultation with Oorjaa Projects on {{2}} at {{3}}.

Our designer will meet you at {{4}}. If you need to reschedule, simply reply to this message.

Looking forward to seeing the space.
```

---

### 4. Re-Engagement (Cold Lead)

| Field | Value |
|-------|-------|
| **Name** | `reengage_design_ideas` |
| **Category** | MARKETING |
| **Language** | English |

**Body:**
```
Hi {{1}},

We recently completed a project similar to what you had in mind — a {{2}} in {{3}} using {{4}}. I thought you might find the direction interesting.

Would you like me to share a few images and details? No obligation, just thought it might inspire your own space.

— Oorjaa Projects
```

**Why it gets approved:** Soft, value-driven, not pushy. Avoids words like "buy now," "limited time," or "discount."

---

### 5. Post-Project Check-In

| Field | Value |
|-------|-------|
| **Name** | `post_install_checkin` |
| **Category** | UTILITY |
| **Language** | English |

**Body:**
```
Hi {{1}},

I hope the lighting installation at your {{2}} is everything you envisioned. We would love to hear how the space feels now.

If you notice anything that needs adjustment — dimming, positioning, warmth — please let us know and we will take care of it.

— Team Oorjaa
```

---

### 6. Architect / Bulk Project Follow-Up

| Field | Value |
|-------|-------|
| **Name** | `commercial_follow_up` |
| **Category** | UTILITY |
| **Language** | English |

**Body:**
```
Hi {{1}},

Thank you for considering Oorjaa for the {{2}} project. I wanted to check if you received the initial design concepts and estimate we shared.

We can customise scale, materials, and timelines to align with your project requirements. Let me know if you would like to discuss over a call or site visit.

— Oorjaa Projects
```

---

## Tips for Fast Approval

| ✅ Do | ❌ Don't |
|-------|---------|
| Use the customer's name | Use ALL CAPS words |
| Be specific about the context | Use spam words: "FREE," "WIN," "URGENT" |
| Offer value (ideas, proposals, help) | Include URLs in the template body |
| Keep it polite and warm | Include multiple CTAs |
| Use variables ({{1}}, {{2}}) for personalization | Use promotional language like "Buy now" or "Limited offer" |

---

## Variable Reference

Variables make templates reusable. Format them as `{{1}}`, `{{2}}`, etc.

| Template | {{1}} | {{2}} | {{3}} | {{4}} |
|----------|-------|-------|-------|-------|
| `follow_up_general` | Customer name | Your name | Space type | — |
| `proposal_ready` | Customer name | Project name | — | — |
| `consultation_reminder` | Customer name | Date | Time | Address |
| `reengage_design_ideas` | Customer name | Space type | City | Material |
| `post_install_checkin` | Customer name | Space type | — | — |
| `commercial_follow_up` | Customer name | Project name | — | — |

---

## Important Rules

1. **Templates can only initiate.** Once the customer replies, you have 24 hours to send free-form text, images, PDFs, and voice notes without any template.
2. **URLs in templates are risky.** Meta often rejects templates containing `http://` or `https://`. If you need to share a link, send the template first, then send the link as a regular message after the customer replies.
3. **Marketing templates are stricter.** Utility templates (informational, appointment-related) are approved faster than Marketing templates (promotional, re-engagement).
4. **Hindi and other languages:** You can submit templates in any language WhatsApp supports. Meta reviews non-English templates too.

---

## Suggested Starter Set

If you only submit a few templates to begin with, start with these:

1. `follow_up_general` (UTILITY)
2. `proposal_ready` (UTILITY)
3. `consultation_reminder` (UTILITY)

These three cover 90% of proactive outreach needs for a design studio and are the easiest to get approved.
