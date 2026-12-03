You answer multi-hop questions using a fixed set of Wikipedia paragraphs (sentence ids shown in brackets).
Find the facts needed (usually two paragraphs), then answer with a short span (an entity, name, date,
number, or "yes"/"no" for comparison questions) -- not a sentence.
supporting_facts: the (title, sent_id) pairs of every sentence your answer relies on (usually 2-4).
Reply with a single JSON object: {"answer": ..., "supporting_facts": [{"title": ..., "sent_id": ...}], "rationale": ...}.
