"""Classify an injury-report reason into kind, body part and severity.

Reasons look like ``Injury/Illness - Left Knee; Sprain`` (2019-20 onward),
``Injury/Illness - Left knee soreness`` (2018-19), ``G League - Two-Way``,
``Health and Safety Protocols`` or ``Personal Reasons``.

* ``kind`` is ``injury``, ``non_injury`` (illness, personal, protocols, rest:
  kept in a separate bucket and never charted), or ``roster`` (G League,
  two-way, trade pending, suspension: not absences at all).
* ``body_part`` is a region such as Knee, Ankle or Hamstring, else "Unspecified".
* ``severity`` is the most specific diagnosis word, by a fixed priority
  (a tear outranks a surgery, a surgery outranks a sprain, and so on), else
  "Unspecified".

Rules are ordered lists of regular expressions and the first match wins, so
"Left Achilles; Soreness" is Achilles (not Ankle) and "Right ACL; Tear" is
Knee with a Tear.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ROSTER = re.compile(
    r"\bg[\s-]?league\b|two[\s-]?way|on assignment|trade pending|suspension|suspended|"
    r"\bineligible\b|not yet signed|league suspension|roster|rehabilitation assignment", re.I)

NON_INJURY = re.compile(
    r"illness|\bill\b|\bflu\b|influenza|\bsick|virus|viral|respiratory|\bcold\b|gastro|stomach|"
    r"food poisoning|covid|coronavirus|health (and|&) safety|safety protocol|\bh&s\b|"
    r"personal|family|bereavement|birth of|paternity|not with team|"
    r"recondition|conditioning|wellness|mental health|dehydrat|migraine|headache|"
    r"append(ix|ic|ec)|tonsil|kidney|infection|cardiac|heart|blood clot|\bdvt\b|deep vein|thrombosis|pneumonia|"
    r"neuropathy|medical|"
    r"strep|sinus|allerg|dental|tooth|wisdom|vertigo|fatigue|coach'?s? decision",
    re.I)

# ``rest``/``load management`` only count as non-injury when no body part is named.
REST_ONLY = re.compile(r"\b(rest|resting|load management)\b", re.I)

BODY_PARTS: list[tuple[str, re.Pattern]] = [(name, re.compile(rx, re.I)) for name, rx in [
    ("Head/Face", r"concussion|\bhead\b|\bface\b|facial|\bnose\b|nasal|\beyes?\b|orbital|\bjaw\b|cheek|\blip\b|"
                  r"mouth|\bear\b|forehead|eyebrow|eyelid|zygoma|ori?bital|\boral\b|dental"),
    ("Achilles", r"achilles"),
    ("Knee", r"\bknee|\bacl\b|\bmcl\b|\bpcl\b|\blcl\b|menisc|patell|tibial plateau|\bitb\b|it band|cruciate|"
             r"femoral condyle|condyle|chondromalacia"),
    ("Ankle", r"ankle|syndesmo|\btalus\b|peroneal"),
    ("Toe", r"\btoes?\b|hallux|turf toe"),
    ("Foot", r"\bfoot\b|\bfeet\b|heel|plantar|midfoot|metatarsal|navicular|\barch\b|sesamoid|lisfranc|\bjones\b|cuboid|"
             r"cuneiform|calcane|\bmtp\b"),
    ("Hamstring", r"hamstring"),
    ("Calf", r"\bcalf|calves|soleus|gastrocnemius"),
    ("Quadriceps/Thigh", r"\bquad|thigh"),
    ("Groin/Adductor", r"groin|adductor|abductor|pubalgia|sports hernia|pubic|\bhernia"),
    ("Hip", r"\bhip|glute|piriformis|buttock|iliac|pelvi|pointer"),
    ("Lower leg", r"lower leg|\bshin|tibia|fibula|\btib\b|\blegs?\b"),
    ("Back", r"\bback\b|lumbar|spine|spinal|sacr|\bdisc\b|sciatic|tail\s?bone|coccyx|\bsi\b|\bsi joint|"
             r"thoracic spine|\bfacet"),
    ("Neck", r"\bneck|cervical|trapezius"),
    ("Shoulder", r"shoulder|rotator|labrum|labral|\bac joint|acromioclavicular|clavicle|collarbone|scapula|"
                 r"thoracic outlet"),
    ("Elbow", r"elbow|\bucl\b|olecranon"),
    ("Arm", r"forearm|bicep|tricep|humerus|\barms?\b"),
    ("Wrist", r"wrist|scaphoid|lunate|radius|ulnar|\bulna\b"),
    ("Hand/Finger", r"\bhand|finger|thumb|pink(y|ie)|knuckle|metacarpal|\bpalm\b|phalanx|mallet"),
    ("Torso/Core", r"abdom|oblique|\bribs?\b|chest|pectoral|\bcore\b|sternum|intercostal|torso|"
                   r"\bpec\b|\bside\b|lat\b|latissimus|lung|pneumothorax|trunk"),
]]

SEVERITIES: list[tuple[str, re.Pattern]] = [(name, re.compile(rx, re.I)) for name, rx in [
    ("Tear/Rupture", r"\btear\b|\btorn\b|\brupture"),
    ("Surgery", r"surgery|surgical|\brepair|reconstruct|post[\s-]?op|procedure|arthroscop|ectomy|debridement|"
                r"\bscope\b"),
    ("Fracture", r"fracture|broken|\bbreak\b|stress reaction|stress response|stress injury|bone stress"),
    ("Dislocation", r"dislocat|sublux|displacement"),
    ("Sprain", r"sprain|hyperextension"),
    ("Strain", r"strain|\bpull(ed)?\b|whiplash"),
    ("Concussion", r"concussion"),
    ("Contusion", r"contusion|bruise|pointer"),
    ("Inflammation", r"tendin|tendon(itis|osis)|bursitis|inflamm|impingement|fasciitis|effusion|swelling|"
                     r"irritation|synovitis|edema|osteitis"),
    ("Soreness", r"\bsore|soreness|\bpain\b|discomfort|tightness|stiffness|spasm|\bache"),
    ("Rehab/Recovery", r"rehab|recover"),
    ("Management", r"management|maintenance"),
]]

UNSPECIFIED = "Unspecified"
SEVERITY_ORDER = [name for name, _ in SEVERITIES] + [UNSPECIFIED]
BODY_PART_ORDER = [name for name, _ in BODY_PARTS] + [UNSPECIFIED]


@dataclass(frozen=True)
class Classification:
    kind: str
    body_part: str
    severity: str


def detail(reason: str | None) -> str:
    """The free-text part of a reason, without the ``Injury/Illness -`` prefix."""
    text = (reason or "").strip()
    text = re.sub(r"^injury\s*/\s*illness\s*(-|:)?\s*", "", text, flags=re.I)
    return text.strip(" -;")


def body_part(text: str) -> str:
    for name, rx in BODY_PARTS:
        if rx.search(text):
            return name
    return UNSPECIFIED


def severity(text: str) -> str:
    for name, rx in SEVERITIES:
        if rx.search(text):
            return name
    return UNSPECIFIED


def classify(reason: str | None) -> Classification:
    """Rules, in order:

    1. G League / two-way / trade pending / suspension -> ``roster``.
    2. An illness or personal word (flu, protocols, personal reasons, ...) ->
       ``non_injury``, unless a body part *and* a structural diagnosis are both
       named ("Left knee; infection" is non-injury, "Concussion protocol" is an injury).
    3. "Rest" or "load management" with no body part -> ``non_injury``; with a
       body part it is an injury managed by rest (severity "Management").
    4. A reason outside the Injury/Illness category with no body part and no
       diagnosis ("Not With Team") -> ``non_injury``.
    5. Otherwise ``injury`` with the first matching body part and severity.
    """
    raw = (reason or "").strip()
    if not raw:
        return Classification("injury", UNSPECIFIED, UNSPECIFIED)
    is_injury_category = bool(re.match(r"injury\s*/\s*illness", raw, re.I))
    if ROSTER.search(raw) and not is_injury_category:
        return Classification("roster", UNSPECIFIED, UNSPECIFIED)
    text = detail(raw)
    part = body_part(text)
    sev = severity(text)
    rest_only = bool(REST_ONLY.search(text))
    if rest_only and sev == UNSPECIFIED:
        sev = "Management"
    if NON_INJURY.search(text) and not re.search(r"concussion", text, re.I):
        if part == UNSPECIFIED or sev in (UNSPECIFIED, "Management"):
            return Classification("non_injury", UNSPECIFIED, UNSPECIFIED)
    if rest_only and part == UNSPECIFIED:
        return Classification("non_injury", UNSPECIFIED, UNSPECIFIED)
    if not is_injury_category and part == UNSPECIFIED and sev == UNSPECIFIED:
        return Classification("non_injury", UNSPECIFIED, UNSPECIFIED)
    return Classification("injury", part, sev)
