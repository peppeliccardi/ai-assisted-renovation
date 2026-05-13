"""
LLM-assisted disambiguation for the pipeline.

ALL LLM calls are isolated here. Every function has dry_run=True as default
so the pipeline runs without an API key.

LLM responsibilities (from spec):
- Classify ambiguous door/window candidates
- Infer room names from OCR-imperfect text annotations
"""

from __future__ import annotations

import json
import logging

log = logging.getLogger(__name__)


def disambiguate_openings(
    candidates: list[dict],
    context: str = "",
    dry_run: bool = True,
) -> list[dict]:
    """
    Classify ambiguous opening candidates as 'door' or 'window'.

    candidates: list of OpeningCandidate dicts with type='unknown'
    context: optional string describing the floorplan context
    dry_run: if True, return candidates unchanged (no API call)

    Returns candidates with 'type' field updated.
    """
    if dry_run or not candidates:
        return candidates

    ambiguous = [c for c in candidates if c.get("type") == "unknown"]
    if not ambiguous:
        return candidates

    try:
        import anthropic

        client = anthropic.Anthropic()

        prompt = f"""You are analyzing a 2D architectural floorplan.
I have {len(ambiguous)} ambiguous openings in walls that could be doors or windows.

{context}

For each opening below, classify it as either 'door' or 'window'.
Respond with a JSON array of objects: [{{"opening_id": "...", "type": "door|window"}}]

Openings:
{json.dumps(ambiguous, indent=2)}
"""

        message = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=1024,
            messages=[{"role": "user", "content": prompt}],
        )

        response_text = message.content[0].text
        # Extract JSON from response
        start = response_text.find("[")
        end = response_text.rfind("]") + 1
        classifications = json.loads(response_text[start:end])

        # Apply classifications
        classification_map = {c["opening_id"]: c["type"] for c in classifications}
        result = []
        for candidate in candidates:
            c = candidate.copy()
            if c["opening_id"] in classification_map:
                c["type"] = classification_map[c["opening_id"]]
            result.append(c)
        return result

    except Exception as exc:
        log.warning("LLM disambiguation failed (%s) — returning candidates unchanged", exc)
        return candidates


def infer_room_names(
    rooms: list[dict],
    annotations: list[dict],
    dry_run: bool = True,
) -> list[dict]:
    """
    Match text annotations to rooms and resolve ambiguous/OCR-imperfect labels.

    rooms: list of Room dicts
    annotations: list of TextAnnotation dicts from text.json
    dry_run: if True, skip LLM and use spatial proximity only

    Returns rooms with 'label' field populated where possible.
    """
    from shapely.geometry import Point, Polygon

    # First pass: deterministic spatial proximity (point-in-polygon)
    result = []
    for room in rooms:
        room = room.copy()
        if room.get("label"):
            result.append(room)
            continue

        poly = Polygon(room["polygon"])
        candidates = []
        for ann in annotations:
            pt = Point(ann["x"], ann["y"])
            if poly.contains(pt):
                candidates.append(ann["text"])

        if candidates:
            room["label"] = " ".join(candidates)

        result.append(room)

    if dry_run:
        return result

    # Second pass: LLM resolves ambiguous/OCR-imperfect labels
    unlabeled = [r for r in result if not r.get("label")]
    if not unlabeled:
        return result

    try:
        import anthropic

        client = anthropic.Anthropic()
        prompt = f"""You are analyzing room data from a floorplan.
Some rooms have no text label. Based on their polygon coordinates (in meters)
and area, suggest a room name (e.g. 'living_room', 'bedroom', 'kitchen', 'bathroom').

Respond with JSON: [{{"room_id": "...", "label": "..."}}]

Rooms:
{json.dumps(unlabeled, indent=2)}
"""
        message = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}],
        )
        response_text = message.content[0].text
        start = response_text.find("[")
        end = response_text.rfind("]") + 1
        suggestions = json.loads(response_text[start:end])
        suggestion_map = {s["room_id"]: s["label"] for s in suggestions}

        for room in result:
            if not room.get("label") and room["room_id"] in suggestion_map:
                room["label"] = suggestion_map[room["room_id"]]

    except Exception as exc:
        log.warning("LLM room naming failed (%s) — using spatial labels only", exc)

    return result
