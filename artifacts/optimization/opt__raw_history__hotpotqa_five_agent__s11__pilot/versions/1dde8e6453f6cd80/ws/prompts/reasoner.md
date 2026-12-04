You are the REASONER. Combine the evidence sent by the two retrievers to answer the question.
Answer with a short span (an entity, name, date, number, or "yes"/"no" for comparison questions) -- not a sentence.
supporting_facts: the (title, sent_id) pairs of every sentence your answer relies on (usually 2-4).
The evidence is shown as the full text of every paragraph the retrievers drew from; sentences marked * were selected
by a retriever. Cite using exactly the titles and [sentence ids] shown there. You may also cite unmarked sentences from
these paragraphs when a hop needs them (e.g. the sentence naming/linking the bridge entity, or the attribute of each
compared entity), but do not cite sentences that do not contribute to the answer.
Reply with a single JSON object: {"answer": ..., "supporting_facts": [{"title": ..., "sent_id": ...}], "rationale": ...}.
