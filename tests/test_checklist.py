import pytest

from enersynvra.engineering import checklist as cl


def test_reword_add_switch_off_and_reorder():
    pts = [dict(p) for p in cl.DEFAULT]
    pts[0]["label"] = "Waterproofing checked, no leaks"
    pts[5]["active"] = False
    pts.insert(0, {"label": "Safe access to the roof for the crew", "required": True, "allow_na": False, "note_on_no": True})
    out, changes = cl.clean(cl.DEFAULT, pts)
    assert out[0]["key"] == "safe_access_to_the_roof_for_th" and out[1]["key"] == "waterproofing_ok"
    assert any(c.startswith("Point added") for c in changes) and any(c.startswith("Point reworded") for c in changes)
    assert any("switched off" in c for c in changes)
    assert [p["key"] for p in cl.active(out)][-1] == "earthing_location"


def test_points_cannot_be_deleted_or_duplicated():
    with pytest.raises(cl.ChecklistError, match="switch them off"):
        cl.clean(cl.DEFAULT, cl.DEFAULT[1:])
    dup = [dict(p) for p in cl.DEFAULT] + [{"label": cl.DEFAULT[0]["label"]}]
    with pytest.raises(cl.ChecklistError, match="same wording"):
        cl.clean(cl.DEFAULT, dup)
    off = [dict(p, active=False) for p in cl.DEFAULT]
    with pytest.raises(cl.ChecklistError, match="at least one"):
        cl.clean(cl.DEFAULT, off)


def test_missing_respects_required_na_and_note_on_no():
    spec = [
        {"key": "a", "label": "A", "required": True, "allow_na": False, "note_on_no": True},
        {"key": "b", "label": "B", "required": True, "allow_na": True, "note_on_no": False},
        {"key": "c", "label": "C", "required": False, "allow_na": False, "note_on_no": False},
    ]
    assert cl.missing(spec, {}, {}) == ["A", "B"]
    assert cl.missing(spec, {"a": False, "b": "na"}, {}) == ['Note for "No": A']
    assert cl.missing(spec, {"a": False, "b": "na"}, {"a": "Seepage near the stairwell"}) == []
    assert cl.missing(spec, {"a": True, "b": True, "c": "na"}, {}) == ["C"]     # N/A not allowed on C
