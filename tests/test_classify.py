import pytest

from nba_injury.classify import classify, detail


@pytest.mark.parametrize("reason,kind,part,sev", [
    ("Injury/Illness - Left Ankle; Sprain", "injury", "Ankle", "Sprain"),
    ("Injury/Illness - Left Achilles surgery", "injury", "Achilles", "Surgery"),
    ("Injury/Illness - Right Achilles; Soreness", "injury", "Achilles", "Soreness"),
    ("Injury/Illness - Left Patellar Tendon; Repair", "injury", "Knee", "Surgery"),
    ("Injury/Illness - Right ACL; Tear", "injury", "Knee", "Tear/Rupture"),
    ("Injury/Illness - Right ACL Repair / Surgery", "injury", "Knee", "Surgery"),
    ("Injury/Illness - Right Partially torn hamstring", "injury", "Hamstring", "Tear/Rupture"),
    ("Injury/Illness - Right Knee; Fat Pad Impingement", "injury", "Knee", "Inflammation"),
    ("Injury/Illness - Back; Lumbar Spine Stress Response", "injury", "Back", "Fracture"),
    ("Injury/Illness - Left Shoulder; AC Joint Sprain", "injury", "Shoulder", "Sprain"),
    ("Injury/Illness - Right Metacarpal Fracture", "injury", "Hand/Finger", "Fracture"),
    ("Injury/Illness - Right Plantar Fasciitis", "injury", "Foot", "Inflammation"),
    ("Injury/Illness - Left Lower Leg; Injury Management", "injury", "Lower leg", "Management"),
    ("Injury/Illness - Concussion Protocol", "injury", "Head/Face", "Concussion"),
    ("Injury/Illness - Left Athletic Pubalgia", "injury", "Groin/Adductor", "Unspecified"),
    ("Injury/Illness - Left Hip Flexor; Strain", "injury", "Hip", "Strain"),
    ("Injury/Illness - Right Great Toe; Sprain", "injury", "Toe", "Sprain"),
    ("Injury/Illness - Load management, groin", "injury", "Groin/Adductor", "Management"),
    ("Injury/Illness - Sore right knee", "injury", "Knee", "Soreness"),
    ("Injury/Illness - Left Calf Strain", "injury", "Calf", "Strain"),
    ("Injury/Illness - Right Abdominal Contusion", "injury", "Torso/Core", "Contusion"),
    ("Injury/Illness - Nasal Fracture", "injury", "Head/Face", "Fracture"),
    ("Injury/Illness - Left Elbow; Bursitis", "injury", "Elbow", "Inflammation"),
    ("Injury/Illness - Right Wrist; Sprain", "injury", "Wrist", "Sprain"),
    ("Injury/Illness - Left Quad; Contusion", "injury", "Quadriceps/Thigh", "Contusion"),
    ("Injury/Illness - Neck; Spasms", "injury", "Neck", "Soreness"),
    ("Injury/Illness", "injury", "Unspecified", "Unspecified"),
    ("Injury/Illness - Torn right anterior cruciate ligament", "injury", "Knee", "Tear/Rupture"),
    ("Injury/Illness - Right Iliac Wing; Fracture", "injury", "Hip", "Fracture"),
    ("Injury/Illness - Right Hip; Pointer", "injury", "Hip", "Contusion"),
    ("Injury/Illness - Left Cuneiform; Fracture", "injury", "Foot", "Fracture"),
    ("Injury/Illness - Left Ulnar Styloid; Fracture", "injury", "Wrist", "Fracture"),
    ("Injury/Illness - Right Acromioclavicular; Sprain", "injury", "Shoulder", "Sprain"),
    ("Injury/Illness - Left Superior Tib/fib; Sprain", "injury", "Lower leg", "Sprain"),
    ("Injury/Illness - Right Achilles; Rehab", "injury", "Achilles", "Rehab/Recovery"),
    ("Injury/Illness - N/a; Surgical Recovery", "injury", "Unspecified", "Surgery"),
    ("Injury/Illness - Right Foot; Stress injury", "injury", "Foot", "Fracture"),
    ("Injury/Illness - Right Knee; Scope", "injury", "Knee", "Surgery"),
    ("Injury/Illness - Right Lung; Small Pneumothorax", "injury", "Torso/Core", "Unspecified"),
    ("Injury/Illness - Appendectomy", "non_injury", "Unspecified", "Unspecified"),
    ("Injury/Illness - Right Shoulder; Deep Vein Thrombosis", "non_injury", "Unspecified", "Unspecified"),
    ("Injury/Illness - Not Available; Medical Condition", "non_injury", "Unspecified", "Unspecified"),
    ("Injury/Illness - Rehabilitation Assignment", "injury", "Unspecified", "Rehab/Recovery"),
    # non-injury bucket
    ("Injury/Illness - Illness", "non_injury", "Unspecified", "Unspecified"),
    ("Injury/Illness - Upper respiratory infection", "non_injury", "Unspecified", "Unspecified"),
    ("Injury/Illness - Non-COVID Illness", "non_injury", "Unspecified", "Unspecified"),
    ("Health and Safety Protocols", "non_injury", "Unspecified", "Unspecified"),
    ("Injury/Illness - Health and Safety Protocols", "non_injury", "Unspecified", "Unspecified"),
    ("Personal Reasons", "non_injury", "Unspecified", "Unspecified"),
    ("Not With Team", "non_injury", "Unspecified", "Unspecified"),
    ("Injury/Illness - Rest", "non_injury", "Unspecified", "Unspecified"),
    ("Injury/Illness - Return to Competition Reconditioning", "non_injury", "Unspecified", "Unspecified"),
    ("Injury/Illness - Left Knee; Infection", "non_injury", "Unspecified", "Unspecified"),
    ("Injury/Illness - DVT, right arm", "non_injury", "Unspecified", "Unspecified"),
    # roster moves
    ("G League - Two-Way", "roster", "Unspecified", "Unspecified"),
    ("G League Team", "roster", "Unspecified", "Unspecified"),
    ("G League - On Assignment", "roster", "Unspecified", "Unspecified"),
    ("Trade Pending", "roster", "Unspecified", "Unspecified"),
    ("League Suspension", "roster", "Unspecified", "Unspecified"),
])
def test_classify(reason, kind, part, sev):
    c = classify(reason)
    assert (c.kind, c.body_part, c.severity) == (kind, part, sev)


def test_detail_strips_category():
    assert detail("Injury/Illness - Left Knee; Sprain") == "Left Knee; Sprain"
    assert detail("Injury/Illness") == ""
