# Tracking Lead Classification Discrepancies

> **Problem:** Bot says HOT. Sales team says WARM. Who's right? Let's track both.

---

## What You Need

| Source | Field | Stored Where |
|--------|-------|--------------|
| **Bot classification** | `pipedrive_label` (Hot/Warm/Cold) | PostgreSQL `context` |
| **Sales team classification** | `sales_team_label` (Hot/Warm/Cold) | PostgreSQL `context` |
| **Discrepancy flag** | `label_discrepancy` (match / bot_over / bot_under) | PostgreSQL `context` |

---

## How It Works

### 1. Add Fields to PostgreSQL

```sql
-- These go into the JSONB context field, no schema change needed
-- But for clarity, here's what we're tracking:

bot_label: "Hot"           -- what our bot assigned
sales_label: "Warm"        -- what Gaurav changed it to in Pipedrive
discrepancy: "bot_over"    -- bot over-scored (said Hot, sales says Warm/Cold)
label_changed_at: "2026-06-03T14:22:00Z"  -- when sales changed it
```

### 2. Detect Changes Automatically

Run a script every hour that checks all Pipedrive leads:

```python
# scripts/sync_pipedrive_labels.py
# Runs via cron every hour

def check_for_label_changes():
    for lead in all_pipedrive_leads:
        pipedrive_label_id = lead.get('label_ids', [])
        
        # Map Pipedrive label ID to text
        if LEAD_LABEL_HOT in pipedrive_label_id:
            sales_label = "Hot"
        elif LEAD_LABEL_WARM in pipedrive_label_id:
            sales_label = "Warm"
        elif LEAD_LABEL_COLD in pipedrive_label_id:
            sales_label = "Cold"
        else:
            sales_label = "None"
        
        # Get our bot's label from PostgreSQL
        conv = get_conversation_by_pipedrive_lead_id(lead['id'])
        bot_label = conv['context'].get('pipedrive_label', 'Unknown')
        
        # If sales changed it and it's different from bot...
        if sales_label != bot_label:
            discrepancy = classify_discrepancy(bot_label, sales_label)
            
            # Update PostgreSQL
            update_conversation_with_sales_label(
                conv['phone'],
                sales_label=sales_label,
                discrepancy=discrepancy,
                bot_label=bot_label  # keep original for comparison
            )
            
            # Log the event
            log_event(conv['id'], 'label_discrepancy', bot_label, sales_label, {
                'discrepancy_type': discrepancy,
                'lead_id': lead['id']
            })

def classify_discrepancy(bot, sales):
    order = {'Cold': 1, 'Warm': 2, 'Hot': 3}
    bot_score = order.get(bot, 0)
    sales_score = order.get(sales, 0)
    
    if bot_score > sales_score:
        return "bot_over"      # Bot said Hot, sales says Warm/Cold
    elif bot_score < sales_score:
        return "bot_under"     # Bot said Cold, sales says Warm/Hot
    else:
        return "match"
```

### 3. What Gets Logged

Every time Gaurav changes a label in Pipedrive, you capture:

| Field | Example |
|-------|---------|
| `bot_label` | "Hot" |
| `sales_label` | "Warm" |
| `discrepancy` | "bot_over" |
| `changed_at` | 2026-06-03 14:22 |
| `conversation_id` | 94 |
| `lead_id` | 5741c2d0... |

---

## What You Learn

### Pattern 1: Bot Over-Scores (Most Common)

```
Bot: Hot    Sales: Warm    →  bot_over
Bot: Hot    Sales: Cold    →  bot_over
Bot: Warm   Sales: Cold    →  bot_over
```

**What this means:** Your bot is too eager to escalate. It's calling "mid-way execution" a Hot lead when sales thinks it's Warm at best.

**Fix:** Raise the threshold for Hot. Require pricing ask OR visit ask OR commercial signals.

---

### Pattern 2: Bot Under-Scores (Rare but Important)

```
Bot: Cold   Sales: Warm    →  bot_under
Bot: Warm   Sales: Hot     →  bot_under
Bot: Cold   Sales: Hot     →  bot_under
```

**What this means:** Your bot missed a high-intent signal. The lead looked cold to the bot but sales recognized it as valuable.

**Fix:** Look at what the human saw that the bot didn't. Usually: image sends, specific product names, budget mentions.

---

### Pattern 3: Consistent Patterns by Segment

```
Residential + "just exploring" → Bot says Warm, Sales says Cold (bot_over)
Hotel + "urgent opening"       → Bot says Hot, Sales says Hot (match)
Architect + image send         → Bot says Warm, Sales says Hot (bot_under)
```

**What this means:** Your scoring works for commercial but fails for residential. Or vice versa.

**Fix:** Segment-specific scoring rules.

---

## The Dashboard View

Add a simple table to your `/admin` dashboard:

```
Label Discrepancies (Last 30 Days)

Bot Label | Sales Label | Count | % of Total | Trend
----------|-------------|-------|------------|-------
Hot       | Warm        | 12    | 15%        | ↑
Hot       | Cold        | 4     | 5%         | →
Warm      | Cold        | 8     | 10%        | ↓
Warm      | Hot         | 2     | 2%         | →
Cold      | Warm        | 1     | 1%         | →

Match Rate: 67% (54 of 80 leads)
```

**Target:** 80%+ match rate. Below that, your bot is misaligned with sales reality.

---

## Why This Matters

| Without Discrepancy Tracking | With It |
|------------------------------|---------|
| Bot keeps calling garbage "Hot" | You know exactly which signals are false positives |
| Sales team loses trust in bot | Sales sees the bot is learning from their corrections |
| You can't improve scoring | You have ground truth to train against |
| Investors ask "Is the bot accurate?" | You say "73% match rate with human sales team, improving" |

---

## Implementation Checklist

- [ ] Add `sales_label`, `bot_label`, `discrepancy` to context tracking
- [ ] Build `sync_pipedrive_labels.py` (1 hour)
- [ ] Run it every hour via cron
- [ ] Add discrepancy table to admin dashboard
- [ ] Review weekly: which bot signals cause the most over-scoring?

**Total engineering effort:** 2–3 hours.  
**Value:** Ground truth for your entire lead scoring model.
