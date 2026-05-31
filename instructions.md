I need to build a WhatsApp AI concierge for Oorjaa, a high-end lighting design studio in Bangalore. 
The design document is at ~/oorjaa-concierge/docs/DESIGN.md.

Start with the core infrastructure:
1. Create the directory structure
2. Write requirements.txt and config.py
3. Implement db/schema.sql and db/connection.py
4. Implement core/whatsapp_api.py (Meta sandbox)
5. Implement core/llm_engine.py (Moonshot API)
6. Implement core/state_machine.py (Oorjaa-specific logic)
7. Write prompts/oorjaa_system.txt
8. Implement app.py with /webhook and /health routes
9. Test with my own WhatsApp number in Meta sandbox

Do NOT implement Pipedrive or media manager yet — we'll add those after core works.
Focus on: one working end-to-end flow: form → WhatsApp → AI response → state tracking.

Hold off on questions until you've read the full DESIGN.md. Let me know when you're ready to start.
