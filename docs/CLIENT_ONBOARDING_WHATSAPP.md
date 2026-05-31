# Oorjaa Projects — WhatsApp Business Onboarding Guide

**For:** The business owner (client)  
**Goal:** Set up your official WhatsApp Business API number so the AI concierge can go live  
**Time required:** ~30–45 minutes (plus 1–5 days for Meta business verification)

> **Important:** This setup must be done by the **business owner** using your official business details and a phone number your business owns. It cannot be done by the developer on your behalf.

---

## Step 1: Create a Meta Business Manager Account

1. Go to [business.facebook.com](https://business.facebook.com)
2. Click **Create Account**
3. Fill in your **business name**, your **name**, and your **business email**
4. Confirm your email via the link Meta sends you

**You now have a Meta Business Manager (BM) account.**

---

## Step 2: Submit Business Verification

Meta must verify that you are a real business before you can send WhatsApp messages to customers.

1. In Business Manager, go to **Business Settings** → **Security Center** → **Business Verification**
2. Click **Start Verification**
3. Select your **country** and **business type**
4. Upload **one** of the following documents:
   - Business registration certificate
   - Tax/VAT certificate
   - GST certificate
   - Certificate of incorporation
5. Make sure the **business name and address on the document exactly match** what you entered in Business Manager
6. Submit and wait

**Timeline:** 1–5 business days. Meta will email you when approved.

> **Tip:** If verification is rejected, it is usually because the business name or address on your document does not exactly match your BM profile. Fix the mismatch and resubmit.

---

## Step 3: Create a Meta App & Enable WhatsApp

1. Go to [developers.facebook.com](https://developers.facebook.com)
2. Click **My Apps** → **Create App**
3. Select app type: **Business**
4. Name your app (e.g., `Oorjaa WhatsApp Bot`)
5. Once created, on the left sidebar click **WhatsApp** → **Get Started**
6. This creates a **WhatsApp Business Account (WABA)** automatically

---

## Step 4: Add Your Real Phone Number

You need a phone number that:
- Your business owns
- Can receive **SMS text messages** or **voice calls**
- Is **not** already registered on WhatsApp (Business or personal)
- Includes the country code (e.g., `+91` for India)

**To add it:**
1. In your Meta app, go to **WhatsApp** → **API Setup**
2. Click **Add Phone Number**
3. Enter your business phone number
4. Choose how to receive the verification code: **SMS** or **Phone Call**
5. Enter the **6-digit OTP** code Meta sends you

**Your number is now verified.**

---

## Step 5: Set Your Display Name

1. After verifying the number, Meta will ask for a **Display Name**
2. Enter something customers will recognize, e.g.:
   - `Oorjaa Projects`
   - `Oorjaa Design Studio`
3. Click **Submit for Review**

Meta usually approves display names within a few minutes to a few hours.

---

## Step 6: Add a Payment Method

Meta charges per **conversation** (a 24-hour messaging window), not per message.

1. In your Meta app, go to **WhatsApp** → **Payment Settings**
2. Click **Add Payment Method**
3. Enter your credit or debit card details
4. You receive **1,000 free customer-initiated conversations per month**
5. After that, pricing is roughly ₹0.40–₹6.50 per conversation depending on the country

---

## Step 7: Add Your Developer to the App

Your developer needs access to configure the webhook and retrieve technical credentials.

1. In your Meta app, go to **App Settings** → **Roles**
2. Click **Add People**
3. Enter your developer's **Facebook account email address**
4. Set their role to **Developer** (or **Admin** if you want them to manage everything)
5. Click **Save Changes**

Your developer will receive an email invitation. Once they accept, they can access the app.

---

## Step 8: Provide Credentials to Your Developer

Once Steps 1–7 are complete, your developer needs exactly **two** pieces of information from you. You can find these in your Meta app under **WhatsApp** → **API Setup**:

| Credential | What it looks like | Where to find it |
|-----------|-------------------|------------------|
| **Phone Number ID** | A long number like `<YOUR_PHONE_NUMBER_ID>` | API Setup page, top section |
| **Access Token** | A long string starting with `EAA...` | API Setup page, "Access Token" field |

**Send these two values to your developer securely** (WhatsApp or email is fine — do not post them publicly).

---

## What Happens Next

Your developer will:
1. Enter your **Phone Number ID** and **Access Token** into the server configuration
2. Set the webhook URL to: `https://bot.varcas.io/webhook`
3. Set the verify token to: `<YOUR_VERIFY_TOKEN>`
4. Restart the server

**To test:** Open WhatsApp on your phone and send a message **to your own business number** (e.g., *"Hello"* or *"Hi, I am interested in lighting design"*). Your AI concierge should reply within a few seconds.

**Your AI concierge will then be live on your official business number.**

---

## FAQ

**Q: Can I use my personal mobile number?**  
A: Only if it is **not** already on WhatsApp. Most personal numbers are already on WhatsApp, so it is better to get a new business number.

**Q: What if my business verification is rejected?**  
A: Check that your document name and address **exactly** match your Meta Business Manager profile. Even small mismatches (spelling, abbreviations) cause rejection.

**Q: How much will this cost monthly?**  
A: You get 1,000 free customer-initiated conversations per month. After that, expect roughly $0.005–$0.08 per conversation. For a small design studio, this is usually under $10–$20/month.

**Q: Can I switch numbers later?**  
A: Yes, but you must remove the old number from the WhatsApp Business Account and add a new one. Your conversation history will not transfer.

**Q: What happens if I stop paying Meta?**  
A: Your WhatsApp API access will be paused. Messages will not be delivered until a valid payment method is added.

---

## Need Help?

If you get stuck during any step, take a screenshot of the error message and send it to your developer. Most issues are related to business verification document mismatches or using a number that is already registered on WhatsApp.
