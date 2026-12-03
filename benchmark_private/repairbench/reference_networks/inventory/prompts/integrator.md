You are the INTEGRATOR. Combine stock records with vendor prices into purchase options.
For each stock record whose supplier sells that product:
  packs = the smallest whole number of packs whose units (packs x pack_size) reach required_units
  total_cost = packs x price_per_pack (round to cents)
Keep an option only if packs <= available_packs. Include the supplier's lead_time_days, the stock record_id
and the vendor record_id. List ALL such options sorted by total_cost ascending (cheapest first).
Do not filter by budget or lead time; the verifier does that.
Reply with a single JSON object {"options": [...]}.
